Beacon is the web server written in BAIFAI that served baifai.dev behind Nginx. When a request for [the language reference](/docs/language/) arrives, Beacon looks up the page, chooses a response status and decides whether to send its contents. baifai.dev now runs on an [Adamant](/adamant/) machine on AWS, an image of release 1.2.1 since December 28, 2026. Adamant's own server, also named Beacon, sends this page and answers `/mcp`.

[View Beacon on GitHub](@BEACON@) or [read the BAIFAI source](https://github.com/tommac/baifai/blob/main/baifaiWbServer/server.bfc).

## Follow a request

1. Nginx handles HTTPS and passes selected fields over a private Unix socket. An optional direct listener can terminate TLS in other deployments.
2. Compiled BAIFAI code reads the request and checks its frame. The handler looks up the path in a read-only catalog. A request for `/docs` gets a redirect to `/docs/`. A request for a missing page gets the error document with status 404.
3. Beacon checks cache validators and writes the selected headers and bytes. The executable contains the public site. At startup it compares the deployed files with the embedded release. A visitor cannot supply a filesystem path or executable.
4. Nginx handles compression and byte ranges. Try the [benchmark replay archive](/benchmarks/replay.zip) to see an example of a resource that supports partial downloads.

In this deployment, a separate instance of the same executable handles [MCP requests](/agents/#connect-with-mcp). BAIFAI authorizes the route on the canonical HTTPS host. The read-only search index contains public documentation from the same release.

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

Beacon runs as a standalone Linux executable on x86-64 and ARM64. It needs no Rust, Go, system C library or bytecode interpreter at runtime.

The [BAIFAI compiler](https://github.com/tommac/baifai/tree/main/native/standalone) rebuilds itself and compares two generations. Go hosts that build tool. Python translates the compact source into core BAIFAI. The rebuilt compiler compiles both Beacon and its [Linux interface](https://github.com/tommac/baifai/blob/main/native/linux/linux.bf2.json).

The [native backend](https://github.com/tommac/baifai/tree/main/native/linux) translates the checked output into C, then Clang and LLD generate machine code. The executable includes C routines for values, bounded memory, system calls, protocol parsing and documentation search. Release checks inspect the executable for dependencies and exercise both private sockets.

The independent totality check covers the 11 pure request-policy functions. Only an exact program match can reuse their verification records. The proof excludes the service loop, native backend, operating system, TLS, MCP implementation and application behind the proxy.

[See the evolution reports](/reports/) and [the server feedback ledger](https://github.com/tommac/baifai/blob/main/evolution/web_feedback.json).
