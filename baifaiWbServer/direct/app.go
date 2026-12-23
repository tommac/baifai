package main

import (
	"context"
	"errors"
	"io"
	"log"
	"net"
	"net/http"
	"net/http/httputil"
	"net/netip"
	"os"
	"strings"
	"sync"
	"time"
)

// Peer addresses are socket metadata. Forwarding headers are never rate keys.
// Keep the state bounded even when the peer population changes rapidly.
type bucket struct {
	credit float64
	last   time.Time
}

type limiter struct {
	mu          sync.Mutex
	peers       map[string]bucket
	rate, burst float64
	sweep       time.Time
}

func (l *limiter) admit(ip string, now time.Time) bool {
	// One IPv6 subscriber holds at least a /64. Budget that network as one
	// peer. IPv4 keeps the full address, also in its IPv6-mapped form.
	if a, err := netip.ParseAddr(ip); err == nil {
		if a = a.Unmap().WithZone(""); a.Is6() {
			p, _ := a.Prefix(64)
			a = p.Addr()
		}
		ip = a.String()
	}
	l.mu.Lock()
	defer l.mu.Unlock()
	if l.peers == nil {
		l.peers = make(map[string]bucket)
	}
	if !now.Before(l.sweep) {
		for k, v := range l.peers {
			if now.Sub(v.last).Seconds()*l.rate >= l.burst {
				delete(l.peers, k)
			}
		}
		l.sweep = now.Add(time.Second)
	}
	b, found := l.peers[ip]
	if !found {
		if len(l.peers) >= 16384 {
			return false
		}
		b.credit = l.burst
	} else {
		b.credit = min(l.burst, b.credit+now.Sub(b.last).Seconds()*l.rate)
	}
	ok := b.credit >= 1
	if ok {
		b.credit--
	}
	b.last = now
	l.peers[ip] = b
	return ok
}

func backend(timeout time.Duration) *http.Transport {
	return &http.Transport{
		DialContext:           (&net.Dialer{Timeout: 3 * time.Second}).DialContext,
		ResponseHeaderTimeout: timeout, IdleConnTimeout: 60 * time.Second,
		MaxResponseHeaderBytes: 64 << 10, MaxConnsPerHost: 64, MaxIdleConnsPerHost: 8,
		DisableCompression: true,
	}
}

// ReverseProxy can clear the response header map after a 1xx. Install the
// public headers on the final write, including locally generated errors.
type appResponse struct {
	policy policy
	http.ResponseWriter
	status int
	size   int
}

func (a *appResponse) Unwrap() http.ResponseWriter { return a.ResponseWriter }

func (a *appResponse) WriteHeader(status int) {
	if status >= 200 {
		a.status = status
		a.policy.apply(a.Header())
	}
	a.ResponseWriter.WriteHeader(status)
}

func (a *appResponse) Write(data []byte) (int, error) {
	if a.status == 0 {
		a.WriteHeader(200)
	}
	n, err := a.ResponseWriter.Write(data)
	a.size += n
	return n, err
}

func application(transport http.RoundTripper, limit int64, timeout time.Duration) http.Handler {
	proxy := &httputil.ReverseProxy{
		Transport: transport,
		// Never log a request target, cookie, query or backend error text.
		ErrorLog: log.New(io.Discard, "", 0),
		ErrorHandler: func(w http.ResponseWriter, r *http.Request, err error) {
			if errors.Is(err, context.DeadlineExceeded) {
				w.WriteHeader(504)
			} else {
				w.WriteHeader(502)
			}
		},
		Rewrite: func(p *httputil.ProxyRequest) {
			out := p.Out
			out.URL.Scheme = "http"
			out.URL.Host = "127.0.0.1:8080"
			out.Host = p.In.Host
			// The listener takes no decision from an application query. Keep
			// the original bytes, not the proxy's re-encoded parameters.
			out.URL.RawQuery = p.In.URL.RawQuery
			for k := range out.Header {
				if strings.HasPrefix(strings.ToLower(k), "x-forwarded-") {
					out.Header.Del(k)
				}
			}
			out.Header.Del("Forwarded")
			out.Header.Del("X-Real-IP")
			p.SetXForwarded()
			out.Header.Set("X-Real-IP", out.Header.Get("X-Forwarded-For"))
		},
	}
	// Buffer unknown-length uploads privately before allowing any backend
	// side effect. A rejected chunked upload must never reach the application.
	uploads := make(chan struct{}, 4)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.ContentLength > limit {
			w.WriteHeader(413)
			return
		}
		if r.ContentLength < 0 {
			select {
			case uploads <- struct{}{}:
				defer func() { <-uploads }()
			default:
				w.WriteHeader(503)
				return
			}
			f, err := os.CreateTemp("", "wb-upload-*")
			if err != nil {
				w.WriteHeader(503)
				return
			}
			defer f.Close()
			if err := os.Remove(f.Name()); err != nil {
				w.WriteHeader(503)
				return
			}
			size, err := io.Copy(f, io.LimitReader(r.Body, limit+1))
			if err != nil {
				w.WriteHeader(400)
				return
			}
			if size > limit {
				w.WriteHeader(413)
				return
			}
			r.Body = io.NopCloser(io.NewSectionReader(f, 0, size))
			r.ContentLength = size
			r.TransferEncoding = nil
			r.Trailer = nil
		}
		ctx, cancel := context.WithTimeout(r.Context(), timeout)
		defer cancel()
		proxy.ServeHTTP(w, r.WithContext(ctx))
	})
}
