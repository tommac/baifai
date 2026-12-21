package main

import (
	"fmt"
	"os"
	"strings"
	"testing"
)

func originPayload(fields ...string) string {
	return "CONTENT_LENGTH\x000\x00SCGI\x001\x00CHANNEL\x00" + strings.Join(fields, "\x00") + "\x00"
}

func TestOriginExactSCGI(t *testing.T) {
	for _, bad := range []string{"0:,", "-1:x,", "02:xx,", "1:x.", "12289:", "2:x,", ":,"} {
		if _, err := originFrame(strings.NewReader(bad)); err == nil {
			t.Errorf("accepted frame %q", bad)
		}
	}
	payload := strings.Repeat("a", originFrameMax)
	if got, err := originFrame(strings.NewReader(fmt.Sprintf("%d:%s,", len(payload), payload))); err != nil || got != payload {
		t.Fatal("maximum frame")
	}
	site := originPayload("site", "HOST", "baifai.dev", "METHOD", "GET", "TARGET", "/a?x=1", "VALIDATOR", "")
	app := originPayload("app", "HOST", "booksetter.com", "METHOD", "POST", "TARGET", "-")
	edge := originPayload("edge", "HOST", "baifai.dev", "METHOD", "GET", "TLS", "1", "CHALLENGE", "0", "LIMITED", "1", "MCP", "0")
	asset := originPayload("asset", "HOST", "baifai.dev", "METHOD", "GET", "GZIP", "1", "RANGE", "0", "TARGET", "/a", "VALIDATOR", "\t\"x\"")
	for _, good := range []string{site, app, edge, asset} {
		if _, err := originParse(good); err != nil {
			t.Errorf("invalid schema %q", good)
		}
	}
	for _, bad := range []string{
		site + "HOST\x00duplicate\x00", site[:len(site)-1],
		strings.Replace(site, "HOST", "METHOD", 1),
		strings.Replace(site, "GET", "GET\r\n", 1),
		strings.Replace(site, "/a", "/"+strings.Repeat("x", 8192), 1),
		strings.Replace(site, "\x000", "\x001", 1),
		strings.Replace(app, "-", "/secret", 1),
		strings.Replace(edge, "TLS\x001", "TLS\x00true", 1),
		strings.Replace(asset, "/a", "/a?x", 1),
		strings.Replace(asset, "RANGE", "GZIP", 1),
		strings.Replace(asset, "\t", "\n", 1),
	} {
		if _, err := originParse(bad); err == nil {
			t.Error("unexpected SCGI fields accepted")
		}
	}
}

func TestOriginManifestAndAssets(t *testing.T) {
	tag := originHash([]byte("hello"))
	valid := fmt.Sprintf(`{"program":"%s","files":{"index.html":"%s","404.html":"%s","docs/index.html":"%s"}}`, tag, tag, tag, tag)
	_, files, err := originManifest([]byte(valid))
	if err != nil {
		t.Fatal(err)
	}
	for _, bad := range []string{
		valid + "{}",
		strings.Replace(valid, `"404.html"`, `"index.html"`, 1),
		strings.Replace(valid, `"program"`, `"program":"`+tag+`","program"`, 1),
		strings.Replace(valid, `"files"`, `"extra":false,"files"`, 1),
	} {
		if _, _, err := originManifest([]byte(bad)); err == nil {
			t.Errorf("unsafe manifest %q", bad)
		}
	}
	for _, bad := range []string{"/absolute", "../x", ".env", "a/.b", "a//b", "a%2fb", "a\\b", "a\r\n", strings.Repeat("a", 1025)} {
		if originSafe(bad) {
			t.Errorf("unsafe path %q", bad)
		}
	}
	root, err := os.OpenRoot(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	defer root.Close()
	if err := root.MkdirAll("site/docs", 0700); err != nil {
		t.Fatal(err)
	}
	for key := range files {
		if err := root.WriteFile("site/"+key, []byte("hello"), 0600); err != nil {
			t.Fatal(err)
		}
	}
	image, err := os.ReadFile("server.bf")
	if err != nil {
		t.Fatal(err)
	}
	prog, err := loadProgram(image)
	if err != nil {
		t.Fatal(err)
	}
	check := func() (*originServer, error) {
		s := &originServer{paths: map[string]int64{}, eval: prog.Eval}
		return s, s.loadAssets(root, files)
	}
	s, err := check()
	if err != nil || s.paths["/docs/"] != s.paths["/docs/index.html"] || len(s.paths) != 5 {
		t.Fatal("failed to load aliases", err)
	}
	if _, err := originRead(root, "site/index.html", 4); err == nil {
		t.Fatal("size limit ignored")
	}
	if err := root.Symlink("docs", "site/link"); err != nil {
		t.Fatal(err)
	}
	if _, err := originRead(root, "site/link/index.html", 5); err == nil {
		t.Fatal("followed directory symlink")
	}
	if err := root.WriteFile("site/index.html", []byte("wrong"), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := check(); err == nil {
		t.Fatal("accepted modified file")
	}
	if string(s.assets[s.paths["/"]].body) != "hello" {
		t.Fatal("snapshot changed")
	}
}

func TestOriginResponseBoundary(t *testing.T) {
	route := []any{int64(200), int64(0), true}
	policy := []any{"mcp", "max-age=31536000", "nosniff", "", ""}
	calls := 0
	s := &originServer{assets: []originAsset{{"text/html", `"foo"`, []byte("body")}}, eval: func(name string, args ...any) (any, error) {
		switch name {
		case "route":
			return route, nil
		case "policy":
			return policy, nil
		case "representation":
			return "identity", nil
		case "conditional":
			calls++
			if args[1] == args[2] {
				return int64(304), nil
			}
			return args[0], nil
		}
		return nil, errOrigin
	}}
	payload := originPayload("site", "HOST", "baifai.dev", "METHOD", "GET", "TARGET", "/", "VALIDATOR", "")
	var out strings.Builder
	if err := s.exchange(strings.NewReader(fmt.Sprintf("%d:%s,", len(payload), payload)), &out); err != nil || !strings.HasSuffix(out.String(), "\r\n\r\nbody") {
		t.Fatal("exchange", err)
	}
	r := originRequest{channel: "asset", host: "baifai.dev", method: "GET", target: "/", validator: strings.Repeat("miss,", 32) + `"foo"`}
	headers, body, err := s.reply(r)
	if err != nil || calls != 32 || string(body) != "body" || !strings.Contains(headers, "Status: 200") {
		t.Fatal("validator limit", calls, err)
	}
	r.validator = `"foo"`
	headers, body, err = s.reply(r)
	if err != nil || len(body) != 0 || !strings.Contains(headers, "Status: 304") || strings.Contains(headers, "Content-Length:") {
		t.Fatal("304 response", err)
	}
	for _, bad := range [][]any{{int64(204), int64(-1), false}, {int64(200), int64(-1), true}, {int64(200), int64(0), false}, {200, 0, true}} {
		route = bad
		if _, _, err := s.reply(r); err == nil {
			t.Fatal("invalid guest response")
		}
	}
	route = []any{int64(301), int64(-1), false}
	r.channel, r.target = "site", "/docs?a=1"
	if h, _, err := s.reply(r); err != nil || !strings.Contains(h, "Location: /docs/?a=1\r\n") {
		t.Fatal("redirect", err)
	}
	r.target = "//example"
	if _, _, err := s.reply(r); err == nil {
		t.Fatal("nonlocal redirect")
	}
	r.channel = "edge"
	if h, _, err := s.reply(r); err != nil || !strings.Contains(h, "X-WB-Action: mcp\r\n") {
		t.Fatal("MCP", err)
	}
	policy[2] = "unsafe\r\nOther: 1"
	if _, _, err := s.reply(r); err == nil {
		t.Fatal("unexpected header accepted")
	}
}
