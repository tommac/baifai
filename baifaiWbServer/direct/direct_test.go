package main

import (
	"bytes"
	"compress/gzip"
	"context"
	"crypto/tls"
	"io"
	"log"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"testing"
	"time"
)

func put(t *testing.T, file string, data []byte) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(file), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(file, data, 0600); err != nil {
		t.Fatal(err)
	}
}

// Use the actual guest, manifest verifier, frame parser and response adapter.
// CI exercises a private Unix socket. Offline runs use the same one-frame
// exchange through stdio, without binding a local listener.
func testListener(t *testing.T, public string) *listener {
	t.Helper()
	dir := t.TempDir()
	if public == "" {
		public = filepath.Join(dir, "public")
		put(t, filepath.Join(public, "index.html"), bytes.Repeat([]byte("home"), 128))
		put(t, filepath.Join(public, "404.html"), []byte("missing"))
		put(t, filepath.Join(public, "docs/index.html"), []byte("docs"))
		put(t, filepath.Join(public, "test.pdf"), []byte("abcdefgh"))
		put(t, filepath.Join(public, "agents/catalog.json"), []byte(tinyCatalog))
	}
	bundle := filepath.Join(dir, "release")
	if output, err := exec.Command("python3", "-B", "../package.py", public, bundle).CombinedOutput(); err != nil {
		t.Fatalf("guest packaging failed, run make wb-direct: %v %s", err, output)
	}
	adapter := "../../target/release/wbserver"
	var call exchange = func(ctx context.Context, frame []byte) (io.ReadCloser, error) {
		cmd := exec.CommandContext(ctx, adapter, bundle, "--stdio")
		cmd.Stdin = bytes.NewReader(frame)
		data, err := cmd.Output()
		return io.NopCloser(bytes.NewReader(data)), err
	}
	if os.Getenv("WB_SOCKET_TEST") == "1" {
		sock := filepath.Join(dir, "w.sock")
		cmd := exec.Command(adapter, bundle, sock)
		cmd.Stderr = os.Stderr
		if err := cmd.Start(); err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { cmd.Process.Kill(); cmd.Wait() })
		call = unixSocket(sock)
		for i := 0; i < 150; i++ {
			if _, err := os.Stat(sock); err == nil {
				break
			}
			time.Sleep(20 * time.Millisecond)
		}
	}
	roots := make(map[string]*os.Root)
	for _, host := range []string{site, book} {
		web := filepath.Join(dir, host)
		put(t, web+challengePrefix+"ABC_xyz-3", []byte(host))
		root, err := os.OpenRoot(web)
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { root.Close() })
		roots[host] = root
	}
	return &listener{call: call, roots: roots, quota: &limiter{rate: 10, burst: 30}, assets: make(chan struct{}, 6)}
}

func send(t *testing.T, l http.Handler, method, host, path string, secure bool, status int, headers ...string) *httptest.ResponseRecorder {
	t.Helper()
	r := httptest.NewRequest(method, path, nil)
	r.Host = host
	if secure {
		r.TLS = &tls.ConnectionState{ServerName: host}
	}
	for i := 0; i < len(headers); i += 2 {
		r.Header.Add(headers[i], headers[i+1])
	}
	w := httptest.NewRecorder()
	l.ServeHTTP(w, r)
	if w.Code != status {
		t.Fatalf("%s %s%s: got %d, want %d", method, host, path, w.Code, status)
	}
	if method == "HEAD" && w.Body.Len() != 0 {
		t.Fatal("HEAD returned body")
	}
	return w
}

func TestRouting(t *testing.T) {
	l := testListener(t, "")
	for _, host := range []string{site, "www." + site, book, "www." + book} {
		dest := host
		if domain(host) == site {
			dest = site
		}
		path := "/a%20b?x=1%2B2"
		if send(t, l, "GET", host, path, false, 301).Header().Get("Location") != "https://"+dest+path {
			t.Fatal(host)
		}
		if send(t, l, "GET", host, challengePrefix+"ABC_xyz-3", false, 200).Body.String() != domain(host) {
			t.Fatal(host)
		}
		send(t, l, "HEAD", host, challengePrefix+"ABC_xyz-3", false, 200)
	}
	send(t, l, "GET", site, challengePrefix+"../other", false, 404)
	send(t, l, "POST", site, challengePrefix+"ABC_xyz-3", false, 403)
	send(t, l, "GET", "unknown.example", "/", false, 421)
	send(t, l, "GET", "www."+site, "/", true, 301)
	send(t, l, "POST", site, "/", true, 405)
	send(t, l, "TRACE", book, "/", true, 403)
	if got := send(t, l, "GET", site, "/docs?x=1", true, 301).Header().Get("Location"); got != "/docs/?x=1" {
		t.Fatal(got)
	}
	if got := send(t, l, "GET", site, "/404.html", true, 404, "If-None-Match", "*").Body.String(); got != "missing" {
		t.Fatal(got)
	}
	r := httptest.NewRequest("GET", "/", nil)
	r.Host = book
	r.TLS = &tls.ConnectionState{ServerName: site}
	w := httptest.NewRecorder()
	l.ServeHTTP(w, r)
	if w.Code != 421 {
		t.Fatal("SNI must match HTTP authority")
	}
}

func TestRepresentation(t *testing.T) {
	l := testListener(t, "")
	plain := send(t, l, "GET", site, "/", true, 200, "Accept-Encoding", "gzip;q=0, *")
	tag := plain.Header().Get("ETag")
	if tag == "" || plain.Body.Len() != 512 || plain.Header().Get("Content-Security-Policy") == "" {
		t.Fatal("missing static policy")
	}
	for _, v := range []string{"*", "W/" + tag, tag, `"old", ` + tag} {
		if send(t, l, "GET", site, "/", true, 304, "If-None-Match", v).Body.Len() != 0 {
			t.Fatal("304 returned bytes")
		}
	}
	z := send(t, l, "GET", site, "/", true, 200, "Accept-Encoding", "br, gzip")
	gz, err := gzip.NewReader(z.Body)
	if err != nil {
		t.Fatal(err)
	}
	body, err := io.ReadAll(gz)
	gz.Close()
	if err != nil || !bytes.Equal(plain.Body.Bytes(), body) {
		t.Fatal("gzip mismatch")
	}
	cached := send(t, l, "HEAD", site, "/", true, 304, "Accept-Encoding", "gzip", "If-None-Match", "W/"+tag)
	if cached.Header().Get("ETag") != "W/"+tag {
		t.Error("wrong ETag on compressed 304")
	}
	if got := send(t, l, "GET", site, "/test.pdf", true, 206, "Range", "bytes=1-3", "Accept-Encoding", "gzip"); got.Body.String() != "bcd" || got.Header().Get("Content-Range") != "bytes 1-3/8" {
		t.Fatal("bad partial response")
	}
	send(t, l, "GET", site, "/test.pdf", true, 416, "Range", "bytes=8-")
	send(t, l, "GET", site, "/test.pdf", true, 200, "Range", "bytes=1-3", "If-Range", `"old"`)
	send(t, l, "GET", site, "/test.pdf", true, 200, "Range", "bytes=0-1,4-6")
	if send(t, l, "HEAD", site, "/test.pdf", true, 200).Header().Get("Content-Length") != "8" {
		t.Fatal("HEAD size")
	}
}

type roundTrip func(*http.Request) (*http.Response, error)

func (f roundTrip) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }

func TestBooksetter(t *testing.T) {
	var logs bytes.Buffer
	previous := log.Writer()
	log.SetOutput(&logs)
	defer log.SetOutput(previous)
	l := testListener(t, "")
	call := l.call
	l.call = func(ctx context.Context, p []byte) (io.ReadCloser, error) {
		if bytes.Contains(p, []byte("private")) || bytes.Contains(p, []byte("TARGET")) {
			t.Fatal("application data entered guest")
		}
		return call(ctx, p)
	}
	data := strings.Repeat("private", 28000)
	path := "/private/file?signature=private%2B&a=1;b=2&q=100%"
	hits := 0
	var method string
	rt := roundTrip(func(r *http.Request) (*http.Response, error) {
		hits++
		b, err := io.ReadAll(r.Body)
		if err != nil || string(b) != data || r.URL.RequestURI() != path || r.Method != method ||
			r.Host != book || r.URL.Host != "127.0.0.1:8080" || r.URL.Scheme != "http" ||
			r.Header.Get("Cookie") != "private" || r.Header.Get("Authorization") != "private" ||
			r.Header.Get("X-Forwarded-For") != "192.0.2.1" || r.Header.Get("Forwarded") != "" ||
			r.Header.Get("X-Forwarded-Host") != book || r.Header.Get("X-Forwarded-Proto") != "https" {
			t.Error("unexpected forwarded request")
		}
		return &http.Response{Header: http.Header{"Set-Cookie": {"session=private"}}, StatusCode: 201, Body: io.NopCloser(strings.NewReader("ok"))}, nil
	})
	l.app = application(rt, int64(len(data)), time.Minute)
	for _, verb := range []string{"POST", "PUT", "PATCH", "DELETE", "OPTIONS"} {
		method = verb
		r := httptest.NewRequest(method, path, strings.NewReader(data))
		r.Host = book
		r.TLS = &tls.ConnectionState{ServerName: book}
		if method == "PATCH" {
			r.ContentLength = -1
		}
		for _, name := range []string{"Cookie", "Authorization", "Forwarded", "X-Forwarded-For", "X-Forwarded-Host"} {
			r.Header.Set(name, "private")
		}
		w := httptest.NewRecorder()
		l.ServeHTTP(w, r)
		if w.Code != 201 || w.Body.String() != "ok" || w.Header().Get("Set-Cookie") != "session=private" || w.Header().Get("Strict-Transport-Security") == "" || w.Header().Get("Content-Security-Policy") != "" {
			t.Fatal(verb, w.Code)
		}
	}
	// HTTP/2 can carry a space that an HTTP/1.1 request line cannot. It must
	// never be copied into the backend's request line.
	spaced := httptest.NewRequest("POST", "/private", strings.NewReader("x"))
	spaced.Host, spaced.TLS = book, &tls.ConnectionState{ServerName: book}
	spaced.RequestURI, spaced.URL.RawQuery = "/private?a=b c", "a=b c"
	rejected := httptest.NewRecorder()
	l.ServeHTTP(rejected, spaced)
	if rejected.Code != 400 {
		t.Fatal("space in request target", rejected.Code)
	}
	for _, size := range []int64{-1, int64(len(data) + 1)} {
		r := httptest.NewRequest("POST", path, strings.NewReader(data+"x"))
		r.ContentLength = size
		w := httptest.NewRecorder()
		l.app.ServeHTTP(w, r)
		if w.Code != 413 {
			t.Fatal(w.Code)
		}
	}
	l.quota = &limiter{rate: 1, burst: 1}
	l.quota.admit("192.0.2.1", time.Now())
	send(t, l, "GET", book, "/", true, 429)
	if !strings.Contains(logs.String(), "/private/file") || strings.Contains(logs.String(), "signature") {
		t.Fatal("queryless log")
	}
	if hits != 5 {
		t.Fatal(hits)
	}
}

func TestFailClosed(t *testing.T) {
	l := testListener(t, "")
	base := "Status: 204 OK\r\nStrict-Transport-Security: max-age=31536000\r\nX-Content-Type-Options: nosniff\r\nX-WB-Action: "
	for _, raw := range []string{"", base + "other\r\n\r\n", base + "book\r\n\r\n", base + "static\r\n\r\n"} {
		l.call = func(context.Context, []byte) (io.ReadCloser, error) { return io.NopCloser(strings.NewReader(raw)), nil }
		send(t, l, "GET", site, "/", true, 502)
	}
}

func TestCatalog(t *testing.T) {
	dir := os.Getenv("WB_TEST_SITE")
	if dir == "" {
		t.Skip("set WB_TEST_SITE to the absolute path of the built website")
	}
	l := testListener(t, dir)
	count := 0
	err := filepath.WalkDir(dir, func(path string, d os.DirEntry, err error) error {
		if err != nil || d.IsDir() {
			return err
		}
		rel, err := filepath.Rel(dir, path)
		if err != nil {
			return err
		}
		target := "/" + strings.TrimSuffix(filepath.ToSlash(rel), "index.html")
		status := 200
		if target == "/404.html" {
			status = 404
		}
		b, err := os.ReadFile(path)
		if err != nil {
			return err
		}
		got := send(t, l, "GET", site, target, true, status)
		head := send(t, l, "HEAD", site, target, true, status)
		if !bytes.Equal(got.Body.Bytes(), b) || head.Header().Get("Content-Length") != strconv.Itoa(len(b)) ||
			got.Header().Get("ETag") != head.Header().Get("ETag") {
			t.Fatal(target)
		}
		count++
		return nil
	})
	if err != nil || count < 2 {
		t.Fatal(err, count)
	}
	t.Logf("verified GET bytes, HEAD lengths and tags for %d files", count)
}

func TestConcurrentRequests(t *testing.T) {
	l := testListener(t, "")
	var group sync.WaitGroup
	for i := 0; i < 16; i++ {
		group.Add(1)
		go func() {
			defer group.Done()
			r := httptest.NewRequest("GET", "/docs/", nil)
			r.Host = site
			r.TLS = &tls.ConnectionState{ServerName: site}
			w := httptest.NewRecorder()
			l.ServeHTTP(w, r)
			if w.Code != 200 || w.Body.String() != "docs" {
				t.Errorf("concurrent GET: %d", w.Code)
			}
		}()
	}
	group.Wait()
}

func TestPrivateChannels(t *testing.T) {
	l := testListener(t, "")
	res, err := l.call.request(context.Background(), "site", site, "GET", "TARGET", "/docs?old=1", "VALIDATOR", "")
	if err != nil || res.status != 301 || res.header.Get("Location") != "/docs/?old=1" {
		t.Fatal("legacy site redirect")
	}
	res, err = l.call.request(context.Background(), "app", book, "POST", "TARGET", "-")
	if err != nil || res.status != 204 || res.header.Get("X-WB-Site") != "book" {
		t.Fatal("legacy app dispatch")
	}
}

func TestBudget(t *testing.T) {
	q := limiter{rate: 10, burst: 2}
	now := time.Now()
	if !q.admit("one", now) || !q.admit("one", now) || q.admit("one", now) ||
		!q.admit("two", now) || !q.admit("one", now.Add(100*time.Millisecond)) {
		t.Fatal("per-peer rate or refill")
	}
	q = limiter{rate: 10, burst: 2}
	if !q.admit("2001:db8:1:2::1", now) || !q.admit("2001:db8:1:2:ffff::2", now) || q.admit("2001:db8:1:2::3", now) ||
		!q.admit("2001:db8:1:3::1", now) || !q.admit("192.0.2.1", now) || !q.admit("::ffff:192.0.2.1", now) ||
		q.admit("192.0.2.1", now) || !q.admit("192.0.2.2", now) || len(q.peers) != 4 {
		t.Fatal("one budget per IPv6 /64 and per IPv4 address")
	}
}
