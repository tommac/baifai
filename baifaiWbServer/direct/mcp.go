package main

import (
	"bytes"
	"context"
	"errors"
	"io"
	"log/slog"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

const rpcMax = 64 << 10

type searchInput struct {
	Query string `json:"query" jsonschema:"Words or a phrase to find in the BAIFAI documentation"`
}
type fetchInput struct {
	ID string `json:"id" jsonschema:"Exact section ID returned by search"`
}

const mcpInstructions = "BAIFAI (By AI, For AI) is a typed, content-addressed, proof-carrying programming language and self-hosting compiler built for AI agents. Fetch id \"/\" for the executive overview, \"/agents/#why-baifai-and-how-it-evolves\" for why BAIFAI cuts agent token costs and how both the language and its Tier-1 BAIFAI meta-policies self-evolve under paired benchmarks, or call search and fetch any section ID and cite its returned https://baifai.dev/ URL."

func documentation(ctx context.Context, call exchange) (*mcp.Server, error) {
	c, err := readCatalog(ctx, call)
	if err != nil {
		return nil, err
	}
	server := mcp.NewServer(&mcp.Implementation{
		Name: "baifai-docs", Title: "BAIFAI documentation", Version: "1.0.0", WebsiteURL: publicURL + "/agents/",
	}, &mcp.ServerOptions{
		Instructions: mcpInstructions,
		Logger:       slog.New(slog.DiscardHandler),
	})
	closed := false
	readOnly := func(title string) *mcp.ToolAnnotations {
		return &mcp.ToolAnnotations{Title: title, ReadOnlyHint: true, IdempotentHint: true, OpenWorldHint: &closed, DestructiveHint: &closed}
	}
	mcp.AddTool(server, &mcp.Tool{Name: "search", Title: "Search BAIFAI documentation", Description: "Search public BAIFAI language, CLI, examples, benchmarks and Prover documentation. Returns up to eight section IDs, titles and citation URLs.", Annotations: readOnly("Search BAIFAI documentation")},
		func(_ context.Context, _ *mcp.CallToolRequest, in searchInput) (*mcp.CallToolResult, matches, error) {
			found, err := c.search(in.Query)
			return nil, found, err
		})
	mcp.AddTool(server, &mcp.Tool{Name: "fetch", Title: "Fetch a BAIFAI section", Description: "Fetch the complete public BAIFAI section matching one search result ID, including its canonical URL.", Annotations: readOnly("Fetch a BAIFAI section")},
		func(_ context.Context, _ *mcp.CallToolRequest, in fetchInput) (*mcp.CallToolResult, document, error) {
			e, ok := c.byID[in.ID]
			if !ok {
				return nil, document{}, errors.New("unknown BAIFAI section ID")
			}
			return nil, e.doc, nil
		})
	// Publish only exact, already-verified URLs. Reading a resource never
	// resolves its URI over the network or opens a local file.
	for _, entry := range c.byID {
		doc := entry.doc
		server.AddResource(&mcp.Resource{URI: doc.URL, Name: doc.ID, Title: doc.Title,
			MIMEType: "text/plain", Size: int64(len(doc.Text))},
			func(_ context.Context, req *mcp.ReadResourceRequest) (*mcp.ReadResourceResult, error) {
				if req.Params.URI != doc.URL {
					return nil, mcp.ResourceNotFoundError(req.Params.URI)
				}
				return &mcp.ReadResourceResult{Contents: []*mcp.ResourceContents{
					{URI: doc.URL, MIMEType: "text/plain", Text: doc.Text},
				}}, nil
			})
	}
	return server, nil
}

// A local client starts the transport and its colocated verifier. Only the
// initial fixed public catalog request runs a child, before reading any RPCs.
func runStdio(bundle string) error {
	exe, err := os.Executable()
	if err != nil {
		return err
	}
	verifier := filepath.Join(filepath.Dir(exe), "wbserver")
	call := func(ctx context.Context, frame []byte) (io.ReadCloser, error) {
		ctx, cancel := context.WithTimeout(ctx, 10*time.Second)
		defer cancel()
		cmd := exec.CommandContext(ctx, verifier, bundle, "--stdio")
		cmd.Stdin = bytes.NewReader(frame)
		data, err := cmd.Output()
		return io.NopCloser(bytes.NewReader(data)), err
	}
	ctx := context.Background()
	server, err := documentation(ctx, call)
	if err != nil {
		return err
	}
	return server.Run(ctx, &mcp.StdioTransport{MaxLineLength: rpcMax})
}

type agentService struct {
	call   exchange
	rpc    http.Handler
	budget limiter
	slots  chan struct{}
}

func newAgentService(call exchange) (*agentService, error) {
	s, err := documentation(context.Background(), call)
	if err != nil {
		return nil, err
	}
	handler := mcp.NewStreamableHTTPHandler(func(*http.Request) *mcp.Server { return s },
		&mcp.StreamableHTTPOptions{Stateless: true, JSONResponse: true, MaxRequestBodyBytes: rpcMax,
			Logger: slog.New(slog.DiscardHandler), PropagateRequestCancellation: true})
	return &agentService{call: call, rpc: handler, budget: limiter{rate: 10, burst: 30}, slots: make(chan struct{}, 16)}, nil
}

// Invoked only for the direct TLS virtual host or via the private, dedicated
// Unix socket behind that host's HTTPS location. No Booksetter traffic here.
func (s *agentService) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if authority(r.Host) != site || r.RequestURI != "/mcp" {
		w.WriteHeader(404)
		return
	}
	if len(r.Method) > 32 {
		w.WriteHeader(http.StatusBadRequest)
		return
	}
	if origins := r.Header.Values("Origin"); len(origins) > 0 && (len(origins) != 1 || origins[0] != publicURL) {
		w.WriteHeader(403)
		return
	}
	if strings.EqualFold(r.Header.Get("Sec-Fetch-Site"), "cross-site") {
		w.WriteHeader(403)
		return
	}
	peer, _, err := net.SplitHostPort(r.RemoteAddr)
	if err != nil || net.ParseIP(peer) == nil {
		w.WriteHeader(400)
		return
	}
	select {
	case s.slots <- struct{}{}:
		defer func() { <-s.slots }()
	default:
		w.WriteHeader(503)
		return
	}
	limited := !s.budget.admit(peer, time.Now())
	policy, err := s.call.decide(r.Context(), site, r.Method, true, false, limited, true)
	if err != nil {
		w.WriteHeader(502)
		return
	}
	policy.apply(w.Header())
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Robots-Tag", "noindex")
	switch policy.action {
	case "mcp-method":
		w.Header().Set("Allow", "POST")
		w.WriteHeader(405)
		return
	case "limited":
		w.Header().Set("Retry-After", "1")
		w.WriteHeader(429)
		return
	case "mcp":
		if r.Method != "POST" || limited {
			w.WriteHeader(403)
			return
		}
	default:
		w.WriteHeader(502)
		return
	}
	if r.ContentLength > rpcMax {
		w.WriteHeader(413)
		return
	}
	_ = http.NewResponseController(w).SetReadDeadline(time.Now().Add(10 * time.Second))
	_ = http.NewResponseController(w).SetWriteDeadline(time.Now().Add(15 * time.Second))
	// Bound the entire body even if the peer did not send a length. Older
	// protocol revisions allow batches, which bypass a per-request budget.
	body, err := io.ReadAll(http.MaxBytesReader(w, r.Body, rpcMax))
	if err != nil {
		var over *http.MaxBytesError
		if errors.As(err, &over) {
			w.WriteHeader(http.StatusRequestEntityTooLarge)
		} else {
			w.WriteHeader(http.StatusBadRequest)
		}
		return
	}
	if !bytes.HasPrefix(bytes.TrimSpace(body), []byte("{")) {
		w.WriteHeader(http.StatusBadRequest)
		return
	}
	// Only protocol headers belong in an unauthenticated search request.
	clean := r.Clone(r.Context())
	clean.Body = io.NopCloser(bytes.NewReader(body))
	clean.ContentLength = int64(len(body))
	clean.TransferEncoding, clean.Trailer = nil, nil
	clean.Header = make(http.Header)
	for k, v := range r.Header {
		if k == "Accept" || k == "Content-Type" || strings.HasPrefix(k, "Mcp-") {
			clean.Header[k] = v
		}
	}
	if local, ok := r.Context().Value(http.LocalAddrContextKey).(*net.TCPAddr); ok && local.IP.IsLoopback() {
		// The public Host and SNI were checked before the SDK's local binding check.
		clean.Host = local.String()
	}
	s.rpc.ServeHTTP(agentResponse{w}, clean)
}

// The SDK sets its own cache directives after dispatch. Enforce the final
// policy at the HTTP boundary, including implicit status and flush writes.
type agentResponse struct{ http.ResponseWriter }

func (w agentResponse) Unwrap() http.ResponseWriter { return w.ResponseWriter }
func (w agentResponse) protect() {
	w.Header().Set("Cache-Control", "no-store, no-transform")
}
func (w agentResponse) WriteHeader(status int) {
	w.protect()
	w.ResponseWriter.WriteHeader(status)
}
func (w agentResponse) Write(p []byte) (int, error) {
	w.protect()
	return w.ResponseWriter.Write(p)
}
func (w agentResponse) FlushError() error {
	w.protect()
	return http.NewResponseController(w.ResponseWriter).Flush()
}
