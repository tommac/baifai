package main

import (
	"context"
	"crypto/tls"
	"encoding/json"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"reflect"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

const tinyCatalog = `[
 {"id":"/","title":"BAIFAI","url":"https://baifai.dev/","text":"A typed programming language for AI agents."},
 {"id":"/docs/#holes","title":"Typed holes","url":"https://baifai.dev/docs/#holes","text":"Inspect a typed hole."}
]`

func testAgents(t *testing.T) *listener {
	t.Helper()
	l := testListener(t, os.Getenv("WB_TEST_SITE"))
	var err error
	l.agents, err = newAgentService(l.call)
	if err != nil {
		t.Fatal(err)
	}
	return l
}

// Drive the official SDK client through the real HTTP handler and guest
// decision. The loopback-free transport just replaces the network link.
func TestMCPClient(t *testing.T) {
	l := testAgents(t)
	ln, _, _, pool := tlsFixture(t, l)
	transport := &http.Transport{DialContext: ln.dial, TLSClientConfig: &tls.Config{RootCAs: pool}, ForceAttemptHTTP2: true}
	defer transport.CloseIdleConnections()
	for _, version := range []string{"2025-11-25", "2026-07-28"} {
		t.Run(version, func(t *testing.T) {
			ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
			defer cancel()
			client := mcp.NewClient(&mcp.Implementation{Name: "site-check", Version: "1"}, nil)
			session, err := client.Connect(ctx, &mcp.StreamableClientTransport{Endpoint: publicURL + "/mcp",
				HTTPClient: &http.Client{Transport: transport}, DisableStandaloneSSE: true, MaxRetries: -1},
				&mcp.ClientSessionOptions{ProtocolVersion: version})
			if err != nil {
				t.Fatal(err)
			}
			defer session.Close()
			if got := session.InitializeResult().ProtocolVersion; got != version {
				t.Fatalf("negotiated %s, wanted %s", got, version)
			}
			if inst := session.InitializeResult().Instructions; !strings.Contains(inst, "Fetch id \"/\" for the executive overview") || !strings.Contains(inst, "/agents/#why-baifai-and-how-it-evolves") {
				t.Fatalf("unexpected MCP instructions: %q", inst)
			}
			list, err := session.ListTools(ctx, nil)
			if err != nil || len(list.Tools) != 2 {
				t.Fatal("expected search and fetch", err)
			}
			titles := map[string]string{"search": "Search BAIFAI documentation", "fetch": "Fetch a BAIFAI section"}
			for _, tool := range list.Tools {
				if want := titles[tool.Name]; want == "" || tool.Title != want || tool.Annotations.Title != want {
					t.Fatalf("%s has title %q and annotation title %q", tool.Name, tool.Title, tool.Annotations.Title)
				}
				if !tool.Annotations.ReadOnlyHint || tool.OutputSchema == nil {
					t.Fatal(tool.Name)
				}
			}
			call := func(name, key, value string, wantError bool) string {
				t.Helper()
				res, err := session.CallTool(ctx, &mcp.CallToolParams{Name: name, Arguments: map[string]string{key: value}})
				if err != nil || res.IsError != wantError || len(res.Content) != 1 {
					t.Fatal(name, err, res)
				}
				text := res.Content[0].(*mcp.TextContent).Text
				if !wantError {
					var legacy any
					if json.Unmarshal([]byte(text), &legacy) != nil || !reflect.DeepEqual(legacy, res.StructuredContent) {
						t.Fatal("structured data and text disagree")
					}
				}
				return text
			}
			var hits matches
			if err := json.Unmarshal([]byte(call("search", "query", "typed holes", false)), &hits); err != nil || len(hits.Results) == 0 {
				t.Fatal("search", err)
			}
			first := hits.Results[0]
			var doc document
			if err := json.Unmarshal([]byte(call("fetch", "id", first.ID, false)), &doc); err != nil ||
				doc.URL != publicURL+doc.ID || first.ID != doc.ID || !strings.Contains(strings.ToLower(doc.Text), "hole") {
				t.Fatal("citation mismatch", doc, err)
			}
			resources, err := session.ListResources(ctx, nil)
			if err != nil || len(resources.Resources) == 0 {
				t.Fatal("list resources", err)
			}
			for _, r := range resources.Resources {
				if r.URI != publicURL+r.Name || r.MIMEType != "text/plain" || r.Size <= 0 {
					t.Fatal("invalid public resource", r)
				}
			}
			resource, err := session.ReadResource(ctx, &mcp.ReadResourceParams{URI: doc.URL})
			if err != nil || len(resource.Contents) != 1 || resource.Contents[0].URI != doc.URL ||
				resource.Contents[0].Text != doc.Text || resource.Contents[0].MIMEType != "text/plain" {
				t.Fatal("resource disagrees with fetch", err)
			}
			for _, uri := range []string{"https://other.example/", publicURL + "/absent/", "file:///manifest.json"} {
				if _, err := session.ReadResource(ctx, &mcp.ReadResourceParams{URI: uri}); err == nil {
					t.Fatal("unexpected resource", uri)
				}
			}
			if got := call("search", "query", "zzzzunrelatedword", false); got != `{"results":[]}` {
				t.Fatal(got)
			}
			call("fetch", "id", "https://other.example/", true)
			call("fetch", "id", "../../manifest.json", true)
			call("search", "query", strings.Repeat("x", 513), true)
		})
	}
}

func TestPrivateMCP(t *testing.T) {
	handler := privateMCP(testAgents(t).agents)
	send(t, handler, "POST", site, "/mcp", false, 400)
	send(t, handler, "POST", site, "/mcp", false, 400, "X-Real-IP", "invalid")
	send(t, handler, "POST", site, "/mcp", false, 400, "X-Real-IP", "192.0.2.2", "X-Real-IP", "192.0.2.3")
	send(t, handler, strings.Repeat("M", 33), site, "/mcp", false, 400, "X-Real-IP", "192.0.2.2")
	send(t, handler, "POST", book, "/mcp", false, 404, "X-Real-IP", "192.0.2.2")
	send(t, handler, "GET", site, "/mcp", false, 405, "X-Real-IP", "2001:db8::1")

	// Exercise the proxy's HTTP/1.1 exchange over a real Unix socket in CI.
	var dial func(context.Context, string, string) (net.Conn, error)
	var ln net.Listener
	if os.Getenv("WB_SOCKET_TEST") == "1" {
		path := filepath.Join(t.TempDir(), "http.sock")
		var err error
		ln, err = net.Listen("unix", path)
		if err != nil {
			t.Fatal(err)
		}
		dial = func(ctx context.Context, _, _ string) (net.Conn, error) {
			return (&net.Dialer{}).DialContext(ctx, "unix", path)
		}
	} else {
		mem := &memoryListener{conns: make(chan net.Conn), closed: make(chan struct{})}
		ln, dial = mem, mem.dial
	}
	srv := server(handler, 15*time.Second)
	done := make(chan error, 1)
	go func() { done <- srv.Serve(ln) }()
	defer func() {
		srv.Close()
		if err := <-done; err != http.ErrServerClosed {
			t.Error(err)
		}
	}()
	tr := &http.Transport{DialContext: dial}
	defer tr.CloseIdleConnections()
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	const body = `{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}`
	req, err := http.NewRequestWithContext(ctx, "POST", "http://"+site+"/mcp", strings.NewReader(body))
	if err != nil {
		t.Fatal(err)
	}
	req.Header.Set("X-Real-IP", "192.0.2.2")
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Accept", "application/json, text/event-stream")
	req.Header.Set("Mcp-Protocol-Version", "2025-11-25")
	res, err := tr.RoundTrip(req)
	if err != nil {
		t.Fatal(err)
	}
	defer res.Body.Close()
	if got := res.Header.Get("Cache-Control"); got != "no-store, no-transform" {
		t.Fatalf("SDK overrode the response cache policy: %q", got)
	}
	var msg struct{ Result mcp.ListToolsResult }
	if err := json.NewDecoder(res.Body).Decode(&msg); err != nil || res.StatusCode != 200 || len(msg.Result.Tools) != 2 {
		t.Fatal("private MCP tools", res.Status, err)
	}
}

func TestMCPPolicy(t *testing.T) {
	l := testAgents(t)
	send(t, l, "GET", site, "/mcp", true, 405)
	send(t, l, "POST", site, "/mcp", true, 403, "Origin", "https://other.example")
	send(t, l, "POST", site, "/mcp", true, 403, "Origin", publicURL, "Origin", "null")
	send(t, l, "POST", site, "/mcp?x=1", true, 404)
	send(t, l, "POST", site, "/mcp", false, 301)
	send(t, l, "POST", "www."+site, "/mcp", true, 301)
	send(t, l, "POST", site, "/docs/", true, 405)
	l.app = http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(418) })
	send(t, l, "POST", book, "/mcp", true, 418)
	r := httptest.NewRequest("POST", "/mcp", strings.NewReader(strings.Repeat("x", rpcMax+1)))
	r.Host = site
	r.TLS = &tls.ConnectionState{ServerName: site}
	w := httptest.NewRecorder()
	l.ServeHTTP(w, r)
	if w.Code != 413 {
		t.Fatal(w.Code)
	}
	l.agents.budget = limiter{rate: 1, burst: 1}
	l.agents.budget.admit("192.0.2.1", time.Now())
	send(t, l, "POST", site, "/mcp", true, 429)
}

func TestCatalogValidation(t *testing.T) {
	for _, bad := range []string{"[]", strings.ReplaceAll(tinyCatalog, site, book), strings.ReplaceAll(tinyCatalog, "/docs/#holes", "/"), strings.ReplaceAll(tinyCatalog, "/docs/#holes", "/../")} {
		call := func(context.Context, []byte) (io.ReadCloser, error) {
			return io.NopCloser(strings.NewReader("Status: 200 OK\r\nContent-Type: application/json\r\nContent-Length: " + strconv.Itoa(len(bad)) + "\r\n\r\n" + bad)), nil
		}
		if _, err := readCatalog(context.Background(), call); err == nil {
			t.Fatal("invalid catalog accepted")
		}
	}
}

func TestSearchRanking(t *testing.T) {
	dir := os.Getenv("WB_TEST_SITE")
	if dir == "" {
		t.Skip("requires generated public site")
	}
	c, err := readCatalog(context.Background(), testListener(t, dir).call)
	if err != nil {
		t.Fatal(err)
	}
	cases := map[string]string{
		"What is BAIFAI?":                  "/",
		"How do I install BAIFAI?":         "/start/#1-build-the-cli",
		"How do I contact BAIFAI?":         "/privacy/#changes-and-questions",
		"How to build the BAIFAI compiler": "/start/#1-build-the-cli",
		"typed holes":                      "/docs/language/#first-class-typed-holes-hole",
		"how do i inspect a typed hole":    "/agents/#inspect-a-typed-hole",
		"write a postcondition":            "/docs/verification/#write-a-postcondition",
		"hello world":                      "/examples/#hello",
		"compiler pass checks":             "/docs/verification/#compiler-pass-checks",
		"MCP":                              "/agents/#connect-with-mcp",
		"Beacon":                           "/webserver/",
		"Adamant":                          "/adamant/",
		"raspberry pi":                     "/story/#baifai-os",
		"BAIFAI language reference":        "/docs/language/",
		"binary format":                    "/docs/binary/",
		"cite the paper":                   "/research/#cite-the-paper",
		"json schemas":                     "/agents/#json-schemas",
		"reading token costs":              "/benchmarks/#reading",
		"CLI protocol":                     "/docs/protocol/",
		"Skyreef":                          "/projects/#skyreef",
		"private game project":             "/projects/#private-game-project",
		"why BAIFAI and how it evolves":    "/agents/#why-baifai-and-how-it-evolves",
		"evolvable meta-infrastructure":    "/story/#self-evolving-meta-infrastructure",
	}
	if _, ok := c.byID["/prover/"]; ok {
		cases["BAIFAI Prover"] = "/prover/"
		cases["BAIFAI Reader"] = "/prover/reader/"
	}
	for q, want := range cases {
		got, err := c.search(q)
		if err != nil || len(got.Results) == 0 || got.Results[0].ID != want {
			t.Errorf("%q expected %s first, got %v %v", q, want, got, err)
		}
	}
	t.Logf("Checked first result for %d regression queries", len(cases))
}

func TestOneRequestPerBudgetSlot(t *testing.T) {
	s := testAgents(t).agents
	s.rpc = http.HandlerFunc(func(http.ResponseWriter, *http.Request) {
		t.Fatal("invalid frame reached the SDK")
	})
	for _, version := range []string{"", "2025-03-26", "2025-11-25"} {
		for _, tc := range []struct {
			body string
			want int
		}{
			{"", 400}, {"null", 400}, {"  \t[{}]", 400},
			{strings.Repeat(" ", rpcMax) + "{}", 413},
		} {
			r := httptest.NewRequest("POST", "/mcp", strings.NewReader(tc.body))
			r.Host = site
			r.ContentLength = -1
			if version != "" {
				r.Header.Set("Mcp-Protocol-Version", version)
			}
			w := httptest.NewRecorder()
			s.ServeHTTP(w, r)
			if w.Code != tc.want {
				t.Fatalf("version %q got %d, want %d", version, w.Code, tc.want)
			}
		}
	}
}
