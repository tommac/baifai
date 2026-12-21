A request for [the language reference](/docs/language/) runs a BAIFAI program. The program looks up the page, chooses a response status and decides whether to send its contents. The same program serves this page.

[Read the BAIFAI source](https://github.com/tommac/baifai/blob/main/baifaiWbServer/server.bfc) or [build the server](https://github.com/tommac/baifai/tree/main/baifaiWbServer).

## Follow a request

1. Nginx handles HTTPS and passes a few fields to a local Unix socket.
2. The BAIFAI virtual machine runs the guest handler with a read-only catalog. A request for `/docs` gets a redirect to `/docs/`. A request for a missing page gets the error document with status 404.
3. The Rust adapter writes the selected bytes. It loads the files once at startup and checks their digests against the release manifest. Visitors cannot supply a filesystem path or executable.
4. BAIFAI checks cache validators. Nginx handles compression and byte ranges. Try the [compiler calculation PDF](/prover/calculation.pdf) to see an example of a resource that supports partial downloads.

For a separate application on the same host, the program decides whether the request can go to a fixed application server. Only the host and method enter that decision. Login credentials, uploads and private application data stay out of the BAIFAI handler.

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

BAIFAI rebuilds its compiler twice and compares the outputs. The host lowers the compact syntax. The rebuilt compiler produces the server bytecode and the host checks that both implementations agree.

The strict totality check covers the seven guest functions. It treats each string comparison as capable of going either way. Separate tests check the actual responses, site isolation and rejection of altered files. The proof does not cover the operating system, TLS, the adapter or the application behind the proxy.

[See the evolution reports](/reports/) and [the server feedback ledger](https://github.com/tommac/baifai/blob/main/evolution/web_feedback.json).
