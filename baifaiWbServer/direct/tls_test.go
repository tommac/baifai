package main

import (
	"context"
	"crypto/ed25519"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"encoding/pem"
	"io"
	"math/big"
	"net"
	"net/http"
	"path/filepath"
	"sync"
	"testing"
	"time"
)

// Exercise the actual HTTP server, TLS stack and certificate selection over
// in-memory connections. No test certificate or private key is checked in.
func issue(t *testing.T, dir, name string, serial int64, pool *x509.CertPool) {
	t.Helper()
	public, key, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	template := &x509.Certificate{
		SerialNumber: big.NewInt(serial), DNSNames: []string{name, "www." + name},
		NotBefore: time.Now().Add(-time.Minute), NotAfter: time.Now().Add(time.Hour),
		ExtKeyUsage: []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth},
	}
	der, err := x509.CreateCertificate(rand.Reader, template, template, public, key)
	if err != nil {
		t.Fatal(err)
	}
	cert, err := x509.ParseCertificate(der)
	if err != nil {
		t.Fatal(err)
	}
	pool.AddCert(cert)
	encoded, err := x509.MarshalPKCS8PrivateKey(key)
	if err != nil {
		t.Fatal(err)
	}
	put(t, filepath.Join(dir, name, "fullchain.pem"), pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: der}))
	put(t, filepath.Join(dir, name, "privkey.pem"), pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: encoded}))
}

type memoryListener struct {
	conns  chan net.Conn
	closed chan struct{}
	once   sync.Once
}

type memoryConn struct{ net.Conn }

func (c memoryConn) RemoteAddr() net.Addr {
	return &net.TCPAddr{IP: net.IPv4(192, 0, 2, 1), Port: 51234}
}
func (c memoryConn) LocalAddr() net.Addr { return &net.TCPAddr{IP: net.IPv4(127, 0, 0, 1), Port: 443} }

func (l *memoryListener) Accept() (net.Conn, error) {
	select {
	case c := <-l.conns:
		return memoryConn{c}, nil
	case <-l.closed:
		return nil, net.ErrClosed
	}
}
func (l *memoryListener) Close() error   { l.once.Do(func() { close(l.closed) }); return nil }
func (l *memoryListener) Addr() net.Addr { return &net.TCPAddr{IP: net.IPv4(127, 0, 0, 1), Port: 443} }
func (l *memoryListener) dial(ctx context.Context, _, _ string) (net.Conn, error) {
	a, b := net.Pipe()
	select {
	case l.conns <- b:
		return a, nil
	case <-ctx.Done():
		a.Close()
		b.Close()
		return nil, ctx.Err()
	}
}

func tlsFixture(t *testing.T, guest *listener) (*memoryListener, *http.Server, *keyring, *x509.CertPool) {
	t.Helper()
	keys := &keyring{dir: t.TempDir()}
	pool := x509.NewCertPool()
	issue(t, keys.dir, site, 1, pool)
	issue(t, keys.dir, book, 2, pool)
	if err := keys.load(); err != nil {
		t.Fatal(err)
	}
	ln := &memoryListener{conns: make(chan net.Conn), closed: make(chan struct{})}
	srv := server(guest, 10*time.Second)
	srv.TLSConfig = keys.config()
	done := make(chan error, 1)
	go func() { done <- srv.ServeTLS(ln, "", "") }()
	t.Cleanup(func() {
		srv.Close()
		if err := <-done; err != http.ErrServerClosed {
			t.Error(err)
		}
	})
	return ln, srv, keys, pool
}

func TestHTTPS(t *testing.T) {
	ln, srv, keys, pool := tlsFixture(t, testListener(t, ""))
	check := func(host string, serial int64, want int, version uint16) {
		t.Helper()
		tr := &http.Transport{
			DialContext: ln.dial, DisableCompression: true, ForceAttemptHTTP2: version == tls.VersionTLS13,
			TLSClientConfig: &tls.Config{RootCAs: pool, MaxVersion: version},
		}
		defer tr.CloseIdleConnections()
		ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		req, err := http.NewRequestWithContext(ctx, "GET", "https://"+host+"/docs/", nil)
		if err != nil {
			t.Fatal(err)
		}
		res, err := tr.RoundTrip(req)
		if err != nil {
			t.Fatal(err)
		}
		defer res.Body.Close()
		b, err := io.ReadAll(res.Body)
		if err != nil || res.StatusCode != want || res.TLS.Version != version || (version == tls.VersionTLS13 && res.ProtoMajor != 2) ||
			res.TLS.PeerCertificates[0].SerialNumber.Int64() != serial ||
			res.Header.Get("Strict-Transport-Security") == "" ||
			want == 200 && string(b) != "docs" {
			t.Fatal(host, res.Status, err)
		}
	}
	check(site, 1, 200, tls.VersionTLS12)
	check("www."+site, 1, 301, tls.VersionTLS13)
	// A bad key in either family must leave both prior certificates intact.
	issue(t, keys.dir, site, 3, pool)
	put(t, filepath.Join(keys.dir, book, "privkey.pem"), []byte("broken"))
	if keys.load() == nil {
		t.Fatal("accepted incomplete key rotation")
	}
	check(site, 1, 200, tls.VersionTLS13)
	issue(t, keys.dir, book, 4, pool)
	if err := keys.load(); err != nil {
		t.Fatal(err)
	}
	check(site, 3, 200, tls.VersionTLS13)
	for _, host := range []string{book, "www." + book} {
		cert, err := srv.TLSConfig.GetCertificate(&tls.ClientHelloInfo{ServerName: host})
		if err != nil || cert.Leaf.SerialNumber.Int64() != 4 {
			t.Fatal("Booksetter certificate selection")
		}
	}
	if _, err := srv.TLSConfig.GetCertificate(&tls.ClientHelloInfo{ServerName: "unknown.example"}); err == nil {
		t.Fatal("unexpected SNI")
	}
}
