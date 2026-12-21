// The listener has no fallback file tree or default upstream. Each request
// needs a fresh decision from the guest attached to this release.
package main

import (
	"bufio"
	"context"
	"errors"
	"io"
	"net"
	"net/http"
	"net/textproto"
	"strconv"
	"strings"
	"time"
)

type exchange func(context.Context, []byte) (io.ReadCloser, error)

func unixSocket(path string) exchange {
	return func(ctx context.Context, frame []byte) (io.ReadCloser, error) {
		dial := net.Dialer{Timeout: 2 * time.Second}
		c, err := dial.DialContext(ctx, "unix", path)
		if err != nil {
			return nil, err
		}
		if err = c.SetDeadline(time.Now().Add(5 * time.Second)); err == nil {
			_, err = c.Write(frame)
		}
		if err != nil {
			c.Close()
			return nil, err
		}
		return c, nil
	}
}

func flagValue(v bool) string {
	if v {
		return "1"
	}
	return "0"
}

var invalid = errors.New("invalid guest exchange")

type reply struct {
	status int
	header http.Header
	length int64
	body   []byte
}

// SCGI has exactly one response per connection. Restrict the metadata to
// known fields, require explicit body sizes, and never forward arbitrary headers.
func (call exchange) request(ctx context.Context, channel, host, method string, fields ...string) (reply, error) {
	parts := []string{"CONTENT_LENGTH", "0", "SCGI", "1", "CHANNEL", channel, "HOST", host, "METHOD", method}
	parts = append(parts, fields...)
	for _, s := range parts {
		if strings.ContainsAny(s, "\x00\r\n") {
			return reply{}, invalid
		}
	}
	payload := strings.Join(parts, "\x00") + "\x00"
	if len(payload) > 12<<10 {
		return reply{}, invalid
	}
	frame := []byte(strconv.Itoa(len(payload)) + ":" + payload + ",")
	input, err := call(ctx, frame)
	if err != nil {
		return reply{}, err
	}
	defer input.Close()
	// The same reader must retain any body bytes buffered with the headers.
	bounded := &io.LimitedReader{R: input, N: 12 << 10}
	src := bufio.NewReader(bounded)
	header, err := textproto.NewReader(src).ReadMIMEHeader()
	if err != nil || len(header.Values("Status")) != 1 || len(header.Values("Content-Length")) > 1 ||
		header.Get("Transfer-Encoding") != "" {
		return reply{}, invalid
	}
	code, _, _ := strings.Cut(header.Get("Status"), " ")
	status, err := strconv.Atoi(code)
	if err != nil {
		return reply{}, invalid
	}
	out := reply{status: status, header: http.Header(header)}
	if status == 204 || status == 304 {
		if header.Get("Content-Length") != "" {
			return reply{}, invalid
		}
		return out, nil
	}
	out.length, err = strconv.ParseInt(header.Get("Content-Length"), 10, 64)
	if err != nil || out.length < 0 || out.length > 32<<20 || channel != "asset" && out.length != 0 {
		return reply{}, invalid
	}
	if method != "HEAD" && out.length > 0 {
		bounded.N = out.length
		out.body = make([]byte, out.length)
		if _, err := io.ReadFull(src, out.body); err != nil {
			return reply{}, invalid
		}
	}
	return out, nil
}

type policy struct {
	action  string
	headers http.Header
}

func (p policy) apply(to http.Header) {
	for key, values := range p.headers {
		to.Set(key, values[0])
	}
}

func (call exchange) decide(ctx context.Context, host, method string, secure, challenge, limited, agent bool) (policy, error) {
	decision, err := call.request(ctx, "edge", host, method,
		"TLS", flagValue(secure), "CHALLENGE", flagValue(challenge), "LIMITED", flagValue(limited), "MCP", flagValue(agent))
	h := decision.header
	if err != nil || decision.status != 204 || len(h.Values("X-WB-Action")) != 1 {
		return policy{}, invalid
	}
	out := policy{action: h.Get("X-WB-Action"), headers: make(http.Header)}
	// Copy only declared fields. A static CSP must never reach the app.
	for name, required := range map[string]bool{
		"X-Content-Type-Options": true, "Strict-Transport-Security": secure,
		"Referrer-Policy": out.action == "static", "Content-Security-Policy": out.action == "static",
	} {
		v := h.Values(name)
		if !required && len(v) == 0 {
			continue
		}
		if !required || len(v) != 1 || v[0] == "" {
			return policy{}, invalid
		}
		out.headers.Set(name, v[0])
	}
	out.headers.Set("X-BAIFAI-Engine", "baifaiWbServer")
	return out, nil
}
