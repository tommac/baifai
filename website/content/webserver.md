Two servers share the name Beacon. The standalone Linux server once served baifai.dev behind Nginx. The December 28, 2026 deployment used [Adamant](/adamant/) 1.2.1 with its own server for pages and `/mcp`.

[View Beacon on GitHub](@BEACON@) or [read the BAIFAI source](https://github.com/tommac/baifai/blob/main/baifaiWbServer/server.bfc).

## Follow a request

1. In the earlier Linux deployment, Nginx terminated HTTPS and passed selected fields over a private Unix socket.
2. BAIFAI checked the request frame and looked up the path in a read-only catalog. `/docs` redirected to `/docs/`. Missing pages returned 404.
3. Beacon checked cache validators and chose the response headers and bytes. At startup it compared deployed files with the embedded release.
4. Nginx handled compression and byte ranges, including downloads of the [benchmark replay archive](/benchmarks/replay.zip).

A second process handled [MCP requests](/agents/#connect-with-mcp) against the same release’s public documentation. BAIFAI authorized this route on the canonical HTTPS host.

The handler routed a separate application to a fixed upstream. Credentials, uploads and private application data bypassed the BAIFAI handler.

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

The standalone Linux build targeted x86-64 and ARM64 without a runtime dependency on Rust, Go, the system C library or a bytecode interpreter.

Go hosted the [bootstrap](https://github.com/tommac/baifai/tree/main/native/standalone). Python translated the compact input. The rebuilt compiler compiled Beacon and its [Linux interface](https://github.com/tommac/baifai/blob/main/native/linux/linux.bf2.json).

The [Linux backend](https://github.com/tommac/baifai/tree/main/native/linux) emitted C for Clang and LLD. Checks inspected dependencies and exercised both sockets.

The standalone proof covers 11 pure request-policy functions in the checked program. It excludes the loop, backend, OS, TLS, MCP implementation, upstream application and Adamant’s server.

[See the evolution reports](/reports/) and [the server feedback ledger](https://github.com/tommac/baifai/blob/main/evolution/web_feedback.json).
