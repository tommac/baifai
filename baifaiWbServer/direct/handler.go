package main

import (
	"bytes"
	"compress/gzip"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"regexp"
	"strconv"
	"strings"
	"time"
)

const (
	site            = "baifai.dev"
	book            = "booksetter.com"
	challengePrefix = "/.well-known/acme-challenge/"
)

type listener struct {
	call   exchange
	agents *agentService
	app    http.Handler
	roots  map[string]*os.Root
	quota  *limiter
	assets chan struct{}
}

// Certificates, ACME roots and upstreams are capabilities, never arbitrary
// hostnames or URLs from a client or a guest.
func domain(name string) string {
	switch name {
	case site, "www." + site:
		return site
	case book, "www." + book:
		return book
	}
	return ""
}

func authority(raw string) string {
	if h, p, err := net.SplitHostPort(raw); err == nil {
		n, err := strconv.ParseUint(p, 10, 16)
		if err != nil || n == 0 {
			return ""
		}
		raw = h
	}
	return strings.ToLower(raw)
}

func (l *listener) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	host := authority(r.Host)
	family := domain(host)
	secure := r.TLS != nil
	if family == "" || secure && !strings.EqualFold(host, r.TLS.ServerName) {
		w.WriteHeader(http.StatusMisdirectedRequest)
		return
	}
	if family == book {
		out := &appResponse{ResponseWriter: w}
		w = out
		defer func() {
			log.Printf("booksetter peer=%q method=%q path=%q protocol=%q status=%d bytes=%d",
				r.RemoteAddr, r.Method, r.URL.EscapedPath(), r.Proto, out.status, out.size)
		}()
	}
	if r.URL.IsAbs() || !strings.HasPrefix(r.RequestURI, "/") ||
		len(r.Method) > 32 || strings.ContainsAny(r.RequestURI, " \\#\r\n") || r.Header.Get("Upgrade") != "" {
		w.WriteHeader(400)
		return
	}
	if len(r.RequestURI) > 8192 {
		w.WriteHeader(414)
		return
	}
	path, query, hasQuery := strings.Cut(r.RequestURI, "?")
	if secure && host == site && path == "/mcp" {
		if l.agents == nil {
			w.WriteHeader(503)
			return
		}
		l.agents.ServeHTTP(w, r)
		return
	}
	challenge := strings.HasPrefix(path, challengePrefix)
	limited := false
	if secure && family == book {
		peer, _, err := net.SplitHostPort(r.RemoteAddr)
		if err != nil {
			w.WriteHeader(400)
			return
		}
		limited = !l.quota.admit(peer, time.Now())
	}
	decision, err := l.call.decide(r.Context(), host, r.Method, secure, challenge, limited, false)
	if err != nil {
		w.WriteHeader(502)
		return
	}
	decision.apply(w.Header())
	if out, ok := w.(*appResponse); ok {
		out.policy = decision
	}
	action := decision.action
	switch {
	case action == "redirect-site" && family == site && (!secure || host != site):
		w.Header().Set("Location", "https://"+site+r.RequestURI)
		w.WriteHeader(301)
	case action == "redirect-book" && family == book && !secure:
		w.Header().Set("Location", "https://"+host+r.RequestURI)
		w.WriteHeader(301)
	case action == "acme-site" && family == site && !secure, action == "acme-book" && family == book && !secure:
		serveToken(w, r, l.roots[family], path)
	case action == "static" && secure && host == site:
		if hasQuery {
			query = "?" + query
		}
		l.static(w, r, path, query)
	case action == "book" && secure && family == book && !limited:
		r.Host = host
		l.app.ServeHTTP(w, r)
	case action == "limited":
		w.Header().Set("Retry-After", "1")
		w.WriteHeader(429)
	case action == "deny":
		w.WriteHeader(403)
	default:
		w.WriteHeader(502)
	}
}

var tokenName = regexp.MustCompile("^[A-Za-z0-9_-]{1,256}$")

func serveToken(w http.ResponseWriter, r *http.Request, root *os.Root, path string) {
	token, ok := strings.CutPrefix(path, challengePrefix)
	if root == nil || !ok || !tokenName.MatchString(token) || (r.Method != "GET" && r.Method != "HEAD") {
		w.WriteHeader(404)
		return
	}
	name := strings.TrimPrefix(path, "/")
	info, err := root.Lstat(name)
	if err != nil || !info.Mode().IsRegular() || info.Size() > 4096 {
		w.WriteHeader(404)
		return
	}
	f, err := root.Open(name)
	if err != nil {
		w.WriteHeader(404)
		return
	}
	defer f.Close()
	w.Header().Set("Content-Type", "text/plain")
	w.Header().Set("Content-Length", strconv.FormatInt(info.Size(), 10))
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(http.StatusOK)
	if r.Method == "GET" {
		io.CopyN(w, f, info.Size())
	}
}

func acceptsGzip(h http.Header) bool {
	wild := false
	for _, coding := range strings.Split(strings.Join(h.Values("Accept-Encoding"), ","), ",") {
		name, params, has := strings.Cut(coding, ";")
		ok := true
		if has {
			key, val, found := strings.Cut(strings.TrimSpace(params), "=")
			q, err := strconv.ParseFloat(strings.TrimSpace(val), 64)
			ok = found && strings.EqualFold(key, "q") && err == nil && q > 0 && q <= 1
		}
		switch strings.ToLower(strings.TrimSpace(name)) {
		case "gzip":
			return ok
		case "*":
			wild = ok
		}
	}
	return wild
}

func (l *listener) static(w http.ResponseWriter, r *http.Request, path, query string) {
	_ = http.NewResponseController(w).SetWriteDeadline(time.Now().Add(30 * time.Second))
	select {
	case l.assets <- struct{}{}:
		defer func() { <-l.assets }()
	case <-r.Context().Done():
		return
	case <-time.After(3 * time.Second):
		w.WriteHeader(503)
		return
	}
	h := w.Header()
	h.Set("Vary", "Accept-Encoding")
	validator := strings.Join(r.Header.Values("If-None-Match"), ",")
	if len(validator) > 3072 {
		w.WriteHeader(431)
		return
	}
	// Request one range only. Ignore multi-range requests as a whole.
	part := r.Header.Get("Range")
	ranged := r.Method == "GET" && len(r.Header.Values("Range")) == 1 &&
		strings.HasPrefix(part, "bytes=") && !strings.Contains(part, ",")
	gzipOK := acceptsGzip(r.Header)
	res, err := l.call.request(r.Context(), "asset", site, r.Method,
		"GZIP", flagValue(gzipOK), "RANGE", flagValue(ranged), "TARGET", path, "VALIDATOR", validator)
	if err != nil {
		w.WriteHeader(502)
		return
	}
	tag := res.header.Get("ETag")
	switch res.status {
	case 301:
		if res.header.Get("Location") != path+"/" || strings.HasPrefix(path, "//") {
			w.WriteHeader(502)
			return
		}
		h.Set("Location", path+"/"+query)
		w.WriteHeader(301)
		return
	case 304:
		if res.header.Get("X-WB-Representation") == "gzip" {
			tag = "W/" + tag
		}
		h.Set("ETag", tag)
		w.WriteHeader(304)
		return
	case 405:
		h.Set("Allow", "GET, HEAD")
		w.WriteHeader(405)
		return
	case 200, 404:
		if tag == "" || res.header.Get("Content-Type") == "" {
			w.WriteHeader(502)
			return
		}
	default:
		w.WriteHeader(502)
		return
	}
	h.Set("ETag", tag)
	h.Set("Content-Type", res.header.Get("Content-Type"))
	if res.status == 200 {
		h.Set("Accept-Ranges", "bytes")
	}
	switch res.header.Get("X-WB-Representation") {
	case "range":
		if !ranged || res.status != 200 {
			w.WriteHeader(502)
			return
		}
		// The guest already evaluated If-None-Match. Let ServeContent apply
		// If-Range and format the byte offsets against the identity bytes.
		r = r.Clone(r.Context())
		r.Header.Del("If-None-Match")
		http.ServeContent(w, r, "", time.Time{}, bytes.NewReader(res.body))
		return
	case "gzip":
		if !gzipOK {
			w.WriteHeader(502)
			return
		}
		h.Set("Content-Encoding", "gzip")
		h.Set("ETag", "W/"+tag)
		w.WriteHeader(res.status)
		if r.Method != "HEAD" {
			z := gzip.NewWriter(w)
			_, _ = z.Write(res.body)
			z.Close()
		}
	case "identity":
		h.Set("Content-Length", strconv.FormatInt(res.length, 10))
		w.WriteHeader(res.status)
		if r.Method != "HEAD" {
			w.Write(res.body)
		}
	default:
		w.WriteHeader(502)
	}
}
