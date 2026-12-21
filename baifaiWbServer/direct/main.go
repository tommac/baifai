// Command direct binds HTTP and HTTPS for the BAIFAI guest and serves MCP.
// Configuration is local to the host.
package main

import (
	"context"
	"crypto/tls"
	"errors"
	"flag"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"sync/atomic"
	"syscall"
	"time"
)

type keyring struct {
	dir     string
	current atomic.Pointer[map[string]*tls.Certificate]
}

// Refuse a partial rotation. Each certificate must cover both public names.
func (k *keyring) load() error {
	next := map[string]*tls.Certificate{}
	for _, name := range []string{site, book} {
		path := filepath.Join(k.dir, name)
		c, err := tls.LoadX509KeyPair(filepath.Join(path, "fullchain.pem"), filepath.Join(path, "privkey.pem"))
		if err != nil {
			return fmt.Errorf("could not load %s key pair", name)
		}
		now := time.Now()
		if c.Leaf == nil || now.Before(c.Leaf.NotBefore) || !now.Before(c.Leaf.NotAfter) ||
			c.Leaf.VerifyHostname(name) != nil || c.Leaf.VerifyHostname("www."+name) != nil {
			return fmt.Errorf("invalid dates or names for %s", name)
		}
		next[name] = &c
	}
	k.current.Store(&next)
	return nil
}

func (k *keyring) config() *tls.Config {
	return &tls.Config{
		MinVersion: tls.VersionTLS12,
		GetCertificate: func(hello *tls.ClientHelloInfo) (*tls.Certificate, error) {
			cert := (*k.current.Load())[domain(strings.ToLower(hello.ServerName))]
			if cert == nil {
				return nil, invalid
			}
			return cert, nil
		},
	}
}

func server(handler http.Handler, timeout time.Duration) *http.Server {
	return &http.Server{
		Handler: handler, MaxHeaderBytes: 16 << 10, ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout: 2 * time.Minute, WriteTimeout: timeout + 10*time.Second,
		IdleTimeout: 60 * time.Second, ErrorLog: log.New(io.Discard, "", 0),
		DisableGeneralOptionsHandler: true,
	}
}

func run() error {
	stdio := flag.String("mcp-stdio", "", "serve a verified release directory over MCP stdio")
	mcpSocket := flag.String("mcp-socket", "", "serve only MCP on a private Unix HTTP socket")
	plain := flag.String("http", "127.0.0.1:18780", "HTTP address")
	secure := flag.String("https", "127.0.0.1:18743", "HTTPS address")
	sock := flag.String("socket", "", "private wbserver socket")
	keys := flag.String("certs", "", "parent of the two certificate directories")
	siteTokens := flag.String("site-webroot", "", "BAIFAI HTTP-01 webroot")
	bookTokens := flag.String("book-webroot", "", "Booksetter HTTP-01 webroot")
	rate := flag.Int("rate", 10, "application requests per second per peer")
	burst := flag.Int("burst", 30, "application burst capacity")
	maxBody := flag.Int64("upload", 40<<20, "application upload limit in bytes")
	timeout := flag.Duration("timeout", 21*time.Minute, "maximum application request duration")
	check := flag.Bool("check", false, "verify keys, webroots and guest before binding")
	flag.Parse()
	if *stdio != "" {
		if flag.NArg() != 0 || *mcpSocket != "" || *sock != "" || *check {
			return invalid
		}
		return runStdio(*stdio)
	}
	if *mcpSocket != "" {
		if flag.NArg() != 0 || !filepath.IsAbs(*sock) || !filepath.IsAbs(*mcpSocket) || *check {
			return invalid
		}
		return runMCPSocket(unixSocket(*sock), *mcpSocket)
	}
	if flag.NArg() != 0 || !filepath.IsAbs(*sock) || !filepath.IsAbs(*keys) ||
		*rate < 1 || *burst < 1 || *maxBody < 1 || *maxBody > 1<<30 || *timeout < time.Second || *timeout > time.Hour {
		return invalid
	}
	ring := keyring{dir: *keys}
	if err := ring.load(); err != nil {
		return err
	}
	roots := map[string]*os.Root{}
	for name, path := range map[string]string{site: *siteTokens, book: *bookTokens} {
		if !filepath.IsAbs(path) {
			return invalid
		}
		root, err := os.OpenRoot(path)
		if err != nil {
			return err
		}
		defer root.Close()
		roots[name] = root
	}
	guest := unixSocket(*sock)
	for name, want := range map[string]string{site: "static", book: "book"} {
		got, err := guest.decide(context.Background(), name, "GET", true, false, false, false)
		if err != nil || got.action != want {
			return fmt.Errorf("guest unavailable for %s", name)
		}
	}
	agents, err := newAgentService(guest)
	if err != nil {
		return err
	}
	if *check {
		return nil
	}
	handler := &listener{call: guest, agents: agents, roots: roots, assets: make(chan struct{}, 6),
		quota: &limiter{rate: float64(*rate), burst: float64(*burst)},
		app:   application(backend(*timeout), *maxBody, *timeout)}
	a, b := server(handler, 30*time.Second), server(handler, *timeout)
	b.TLSConfig = ring.config()
	httpLn, err := net.Listen("tcp", *plain)
	if err != nil {
		return err
	}
	defer httpLn.Close()
	tlsLn, err := net.Listen("tcp", *secure)
	if err != nil {
		return err
	}
	defer tlsLn.Close()
	sig := make(chan os.Signal, 2)
	signal.Notify(sig, syscall.SIGHUP, syscall.SIGINT, syscall.SIGTERM)
	defer signal.Stop(sig)
	fail := make(chan error, 2)
	go func() { fail <- a.Serve(httpLn) }()
	go func() { fail <- b.ServeTLS(tlsLn, "", "") }()
	log.Print("BAIFAI HTTP and HTTPS listeners started")
	for {
		select {
		case err := <-fail:
			return err
		case s := <-sig:
			if s == syscall.SIGHUP {
				if err := ring.load(); err != nil {
					log.Printf("retaining existing certificates: %v", err)
				} else {
					log.Print("certificates reloaded")
				}
				continue
			}
			ctx, cancel := context.WithTimeout(context.Background(), *timeout+15*time.Second)
			defer cancel()
			stopped := make(chan error, 1)
			go func() { stopped <- a.Shutdown(ctx) }()
			if err := b.Shutdown(ctx); err != nil {
				return err
			}
			return <-stopped
		}
	}
}

func runMCPSocket(guest exchange, path string) error {
	// Type=exec can precede the guest socket bind at boot. Retry only
	// while waiting for that socket, never on a malformed catalog.
	service, err := newAgentService(guest)
	for i := 0; err != nil && i < 20; i++ {
		if !errors.Is(err, syscall.ENOENT) && !errors.Is(err, syscall.ECONNREFUSED) {
			break
		}
		time.Sleep(100 * time.Millisecond)
		service, err = newAgentService(guest)
	}
	if err != nil {
		return err
	}
	ln, err := net.Listen("unix", path)
	if err != nil {
		return err
	}
	defer ln.Close()
	if err := os.Chmod(path, 0660); err != nil {
		return err
	}
	return server(privateMCP(service), 15*time.Second).Serve(ln)
}

func privateMCP(service *agentService) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		// The restricted socket's sole caller sets this from the physical peer.
		peer := r.Header.Values("X-Real-IP")
		if len(peer) != 1 || net.ParseIP(peer[0]) == nil {
			w.WriteHeader(400)
			return
		}
		r.RemoteAddr = net.JoinHostPort(peer[0], "0")
		service.ServeHTTP(w, r)
	})
}

func main() {
	if err := run(); err != nil {
		log.Fatal(err)
	}
}
