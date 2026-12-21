Beacon is the web server written in BAIFAI that powers baifai.dev. When you open [the language reference](/docs/language/), Beacon looks up the page, chooses a response status and decides whether to send its contents. The same program served this page.

[View Beacon on GitHub](@BEACON@) or [read the BAIFAI source](https://github.com/tommac/baifai/blob/main/baifaiWbServer/server.bfc).

## Follow a request

1. Nginx handles HTTPS on baifai.dev and passes selected fields over a private Unix socket. An optional direct listener can terminate TLS in other deployments.
2. The BAIFAI virtual machine runs the guest handler with a read-only catalog. A request for `/docs` gets a redirect to `/docs/`. A request for a missing page gets the error document with status 404.
3. The Go adapter writes the selected bytes. It loads the files once at startup and checks their digests against the release manifest. Visitors cannot supply a filesystem path or executable.
4. BAIFAI checks cache validators. Nginx handles compression and byte ranges on this site. Try the [benchmark replay archive](/benchmarks/replay.zip) to see an example of a resource that supports partial downloads.

The guest routes [MCP requests](/agents/#connect-with-mcp) to a read-only search service on the canonical HTTPS host. The search index contains public documentation from the same release.

For a separate application on the same host, the program decides whether the request can go to a fixed application server. Login credentials, uploads and private application data stay out of the BAIFAI handler.

## Two changes to the language

A method table needs an explicit decision for every other method. The compact language now checks for duplicate keys and requires a default. Only the selected branch runs.

```text
fn allowed(S)->B:
  (case $0 ("GET" true) ("HEAD" true) (_ false))
```

The first asset can have index zero. A lookup needs to distinguish that valid result from a miss. The new `get_or` expression runs its fallback only on a miss.

```text
fn find({S I} S)->I:(get_or $0 $1 -1)
```

## What the build checks

The interpreter is written in BAIFAI. The [standalone build](https://github.com/tommac/baifai/tree/main/native/standalone) compiles it through Go to native code. Beacon needs no Rust compiler or Rust runtime. Go supplies the memory manager, built-in value operations and private socket transport.

BAIFAI rebuilds the compiler and VM twice and compares the bytes. A Python frontend translates Beacon’s compact source to core BAIFAI. The rebuilt compiler produces the server bytecode. Only the exact program that passed the independent totality check can use the saved verification records.

The strict totality check covers the guest functions. It treats each string comparison as capable of going either way. Separate tests check the responses, site isolation and rejection of altered files. The proof excludes the operating system, TLS, the adapters, the MCP implementation and the application behind the proxy.

[See the evolution reports](/reports/) and [the server feedback ledger](https://github.com/tommac/baifai/blob/main/evolution/web_feedback.json).
