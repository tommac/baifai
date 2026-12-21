// The private origin runs a verified BAIFAI program against an immutable
// release. Only the startup code opens files. Each connection carries one
// bodyless SCGI request, with an exact schema for its channel.
package main

import (
	"bufio"
	"bytes"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"os"
	"regexp"
	"sort"
	"strings"
	"time"
)

const (
	originFrameMax = 12 << 10
	originSiteMax  = 32 << 20
	originTimeout  = 3 * time.Second
)

var (
	errOrigin  = errors.New("invalid origin data")
	originName = regexp.MustCompile(`^[A-Za-z0-9_-][A-Za-z0-9_.-]*(/[A-Za-z0-9_-][A-Za-z0-9_.-]*)*$`)
	originMIME = regexp.MustCompile(`^[A-Za-z0-9.+-]+/[A-Za-z0-9.+-]+$`)
)

type originAsset struct {
	mime, tag string
	body      []byte
}

type originServer struct {
	eval    func(string, ...any) (any, error)
	paths   map[string]int64
	catalog catalogRef
	assets  []originAsset
}

func originHash(data []byte) string { return fmt.Sprintf("%x", sha256.Sum256(data)) }

func originSafe(name string) bool { return len(name) <= 1024 && originName.MatchString(name) }

// Reject symlinks at every level, including site/. Root also confines opens
// to the release directory if something changes during startup.
func originRead(root *os.Root, name string, limit int) ([]byte, error) {
	for i := range name {
		if name[i] == '/' {
			d, err := root.Lstat(name[:i])
			if err != nil || !d.IsDir() {
				return nil, errOrigin
			}
		}
	}
	info, err := root.Lstat(name)
	if err != nil || !info.Mode().IsRegular() || info.Size() > int64(limit) {
		return nil, errOrigin
	}
	f, err := root.Open(name)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	now, err := f.Stat()
	if err != nil || !os.SameFile(info, now) || now.Size() != info.Size() {
		return nil, errOrigin
	}
	data := make([]byte, info.Size())
	if _, err := io.ReadFull(f, data); err != nil {
		return nil, err
	}
	var extra [1]byte
	if n, err := f.Read(extra[:]); n != 0 || err != io.EOF {
		return nil, errOrigin
	}
	return data, nil
}

// Decode the manifest token by token so duplicate paths or program digests
// cannot silently replace earlier values.
func originManifest(data []byte) (string, map[string]string, error) {
	d := json.NewDecoder(bytes.NewReader(data))
	take := func(want json.Delim) bool { t, err := d.Token(); return err == nil && t == want }
	var program string
	var files map[string]string
	if !take('{') {
		return "", nil, errOrigin
	}
	for d.More() {
		key, err := d.Token()
		if err != nil {
			return "", nil, errOrigin
		}
		switch key {
		case "program":
			if program != "" || d.Decode(&program) != nil || len(program) != 64 {
				return "", nil, errOrigin
			}
		case "files":
			if files != nil || !take('{') {
				return "", nil, errOrigin
			}
			files = make(map[string]string)
			for d.More() {
				k, err := d.Token()
				name, ok := k.(string)
				var hash string
				if err != nil || !ok || !originSafe(name) || files[name] != "" || len(files) == 4096 ||
					d.Decode(&hash) != nil || len(hash) != 64 {
					return "", nil, errOrigin
				}
				files[name] = hash
			}
			if !take('}') {
				return "", nil, errOrigin
			}
		default:
			return "", nil, errOrigin
		}
	}
	if !take('}') || program == "" || files["index.html"] == "" || files["404.html"] == "" {
		return "", nil, errOrigin
	}
	if _, err := d.Token(); err != io.EOF {
		return "", nil, errOrigin
	}
	return program, files, nil
}

func loadOrigin(dir string) (*originServer, string, error) {
	root, err := os.OpenRoot(dir)
	if err != nil {
		return nil, "", err
	}
	defer root.Close()
	data, err := originRead(root, "manifest.json", 5<<20)
	if err != nil {
		return nil, "", err
	}
	sum, files, err := originManifest(data)
	if err != nil {
		return nil, "", err
	}
	image, err := originRead(root, "server.bf", 1<<20)
	if err != nil || originHash(image) != sum {
		return nil, "", errOrigin
	}
	p, err := loadProgram(image)
	if err != nil {
		return nil, "", err
	}
	s := &originServer{eval: p.Eval, paths: make(map[string]int64)}
	if err := s.loadAssets(root, files); err != nil {
		return nil, "", err
	}
	return s, p.ID(), nil
}

func (s *originServer) loadAssets(root *os.Root, files map[string]string) error {
	names := make([]string, 0, len(files))
	for name := range files {
		names = append(names, name)
	}
	sort.Strings(names)
	left := originSiteMax
	for _, name := range names {
		body, err := originRead(root, "site/"+name, left)
		if err != nil || originHash(body) != files[name] {
			return errOrigin
		}
		left -= len(body)
		dot := strings.LastIndexByte(name, '.')
		if dot <= strings.LastIndexByte(name, '/') {
			return errOrigin
		}
		v, err := s.eval("mime", name[dot+1:])
		mime, ok := v.(string)
		if err != nil || !ok || len(mime) > 128 || !originMIME.MatchString(mime) {
			return errOrigin
		}
		id := int64(len(s.assets))
		s.assets = append(s.assets, originAsset{mime, `"` + files[name] + `"`, body})
		url := "/" + name
		s.paths[url] = id
		if strings.HasSuffix(url, "/index.html") {
			s.paths[strings.TrimSuffix(url, "index.html")] = id
		}
	}
	s.catalog = catalogFor(s.paths)
	headers, body, err := s.reply(originRequest{channel: "site", host: "baifai.dev", method: "HEAD", target: "/"})
	if err != nil || !strings.HasPrefix(headers, "Status: 200 ") || len(body) != 0 {
		return errOrigin
	}
	return nil
}

type originRequest struct {
	channel, host, method, target, validator   string
	tls, challenge, limited, mcp, gzip, ranged bool
}

func originFrame(input io.Reader) (string, error) {
	r := bufio.NewReader(input)
	n := 0
	for {
		b, err := r.ReadByte()
		if err != nil {
			return "", err
		}
		if b == ':' {
			break
		}
		if b < '0' || b > '9' || (b == '0' && n == 0) {
			return "", errOrigin
		}
		n = n*10 + int(b-'0')
		if n > originFrameMax {
			return "", errOrigin
		}
	}
	if n == 0 {
		return "", errOrigin
	}
	buf := make([]byte, n+1)
	if _, err := io.ReadFull(r, buf); err != nil || buf[n] != ',' {
		return "", errOrigin
	}
	return string(buf[:n]), nil
}

func originASCII(value string, minByte byte) bool {
	for i := 0; i < len(value); i++ {
		if value[i] < minByte || value[i] > 126 {
			return false
		}
	}
	return true
}

func originParse(payload string) (originRequest, error) {
	var r originRequest
	valid := true
	field := func(key string) string {
		k, rest, ok := strings.Cut(payload, "\x00")
		v, tail, end := strings.Cut(rest, "\x00")
		payload = tail
		valid = valid && ok && end && k == key
		return v
	}
	flag := func(key string) bool {
		v := field(key)
		valid = valid && (v == "0" || v == "1")
		return v == "1"
	}
	if field("CONTENT_LENGTH") != "0" || field("SCGI") != "1" {
		return r, errOrigin
	}
	r.channel, r.host, r.method = field("CHANNEL"), field("HOST"), field("METHOD")
	switch r.channel {
	case "edge":
		r.tls, r.challenge, r.limited, r.mcp = flag("TLS"), flag("CHALLENGE"), flag("LIMITED"), flag("MCP")
	case "app":
		r.target = field("TARGET")
		valid = valid && r.target == "-"
	case "site", "asset":
		if r.channel == "asset" {
			r.gzip, r.ranged = flag("GZIP"), flag("RANGE")
		}
		r.target, r.validator = field("TARGET"), field("VALIDATOR")
		valid = valid && strings.HasPrefix(r.target, "/") && (r.channel == "site" || !strings.Contains(r.target, "?"))
	default:
		return r, errOrigin
	}
	if !valid || payload != "" || r.host == "" || len(r.host) > 255 || r.method == "" || len(r.method) > 32 ||
		len(r.target) > 8192 || !originASCII(r.host, 33) || !originASCII(r.method, 33) || !originASCII(r.target, 33) ||
		!originASCII(strings.ReplaceAll(r.validator, "\t", " "), 32) {
		return r, errOrigin
	}
	return r, nil
}

func (s *originServer) edge(r originRequest) (string, error) {
	v, err := s.eval("policy", r.host, r.method, r.tls, r.challenge, r.limited, r.mcp)
	p, ok := v.([]any)
	if err != nil || !ok || len(p) != 5 {
		return "", errOrigin
	}
	switch p[0] {
	case "static", "mcp", "mcp-method", "book", "redirect-site", "redirect-book", "acme-site", "acme-book", "limited", "deny":
	default:
		return "", errOrigin
	}
	headers := fmt.Sprintf("Status: 204 No Content\r\nX-WB-Action: %s\r\n", p[0])
	for i, key := range []string{"Strict-Transport-Security", "X-Content-Type-Options", "Referrer-Policy", "Content-Security-Policy"} {
		value, ok := p[i+1].(string)
		if !ok || len(value) > 1024 || !originASCII(value, 32) {
			return "", errOrigin
		}
		if value != "" {
			headers += key + ": " + value + "\r\n"
		}
	}
	return headers + "\r\n", nil
}

func (s *originServer) reply(r originRequest) (string, []byte, error) {
	if r.channel == "edge" {
		headers, err := s.edge(r)
		return headers, nil, err
	}
	app := r.channel == "app"
	path, query, hasQuery := strings.Cut(r.target, "?")
	v, err := s.eval("route", app, r.host, r.method, path, s.catalog)
	fields, ok := v.([]any)
	if err != nil || !ok || len(fields) != 3 {
		return "", nil, errOrigin
	}
	status, isStatus := fields[0].(int64)
	id, isID := fields[1].(int64)
	send, isSend := fields[2].(bool)
	if !isStatus || !isID || !isSend {
		return "", nil, errOrigin
	}
	switch {
	case status == 204 && app && !send:
		return "Status: 204 No Content\r\nX-WB-Site: book\r\n\r\n", nil, nil
	case status == 403 && !send:
		return "Status: 403 Forbidden\r\nContent-Length: 0\r\n\r\n", nil, nil
	case status == 405 && !app && !send:
		return "Status: 405 Method Not Allowed\r\nAllow: GET, HEAD\r\nContent-Length: 0\r\n\r\n", nil, nil
	case status == 301 && !app && !send && originSafe(strings.TrimPrefix(path, "/")):
		location := path + "/"
		if hasQuery {
			location += "?" + query
		}
		return "Status: 301 Moved Permanently\r\nLocation: " + location + "\r\nContent-Length: 0\r\n\r\n", nil, nil
	case (status == 200 || status == 404) && !app && id >= 0 && id < int64(len(s.assets)) &&
		((r.method == "GET" && send) || (r.method == "HEAD" && !send)):
		return s.asset(r, status, s.assets[id], send)
	default:
		return "", nil, errOrigin
	}
}

func (s *originServer) asset(r originRequest, status int64, a originAsset, send bool) (string, []byte, error) {
	headers := ""
	if r.channel == "asset" {
		v, err := s.eval("representation", status, a.mime, int64(len(a.body)), r.gzip, r.ranged)
		mode, ok := v.(string)
		if err != nil || !ok || (mode != "identity" && mode != "range" && mode != "gzip") {
			return "", nil, errOrigin
		}
		headers = "X-WB-Representation: " + mode + "\r\n"
	}
	for i, item := range strings.SplitN(r.validator, ",", 33) {
		if i == 32 {
			break
		}
		if item != "" {
			v, err := s.eval("conditional", status, strings.TrimSpace(item), a.tag)
			if err != nil {
				return "", nil, err
			}
			if v == int64(304) && status == 200 {
				return headers + "Status: 304 Not Modified\r\nETag: " + a.tag + "\r\n\r\n", nil, nil
			}
			if v != status {
				return "", nil, errOrigin
			}
		}
	}
	label := "200 OK"
	if status == 404 {
		label = "404 Not Found"
	}
	headers += fmt.Sprintf("Status: %s\r\nContent-Type: %s\r\nContent-Length: %d\r\nETag: %s\r\n\r\n", label, a.mime, len(a.body), a.tag)
	if send {
		return headers, a.body, nil
	}
	return headers, nil, nil
}

func (s *originServer) exchange(input io.Reader, out io.Writer) error {
	payload, err := originFrame(input)
	r, parseErr := originParse(payload)
	if err != nil || parseErr != nil {
		_, err = io.WriteString(out, "Status: 400 Bad Request\r\nContent-Length: 0\r\n\r\n")
		return err
	}
	headers, body, err := s.reply(r)
	if err != nil {
		return err
	}
	if _, err = io.WriteString(out, headers); err != nil {
		return err
	}
	if len(body) > 0 {
		_, err = out.Write(body)
	}
	return err
}

func runOrigin(args []string) error {
	if len(args) != 2 || args[1] == "" || strings.HasPrefix(args[1], "@") {
		return errors.New("usage: wbserver RELEASE SOCKET|--stdio")
	}
	s, id, err := loadOrigin(args[0])
	if err != nil {
		return err
	}
	if args[1] == "--stdio" {
		return s.exchange(os.Stdin, os.Stdout)
	}
	ln, err := net.Listen("unix", args[1])
	if err != nil {
		return err
	}
	defer ln.Close()
	if err := os.Chmod(args[1], 0660); err != nil {
		return err
	}
	fmt.Fprintf(os.Stderr, "Ready: %d assets, guest %s\n", len(s.assets), id)
	// Bound active connections before accepting, leaving excess work in the
	// kernel backlog. No request can hold a worker beyond its I/O deadline.
	slots := make(chan struct{}, 4)
	for {
		slots <- struct{}{}
		conn, err := ln.Accept()
		if err != nil {
			return err
		}
		go func() {
			defer func() { <-slots }()
			defer conn.Close()
			if conn.SetDeadline(time.Now().Add(originTimeout)) != nil || s.exchange(conn, conn) != nil {
				fmt.Fprintln(os.Stderr, "origin request failed")
			}
		}()
	}
}
