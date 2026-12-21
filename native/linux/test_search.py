"""Offline result parity against a local MCP stdio bundle; no HTTP client."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from search import generate

HARNESS = r"""
#include <stdio.h>
#include <string.h>
typedef unsigned char u8;
typedef unsigned long usize;
static void rpc_put(const void *s, usize n) { fwrite(s, 1, n, stdout); }
static void rpc_text(const char *s) { rpc_put(s, strlen(s)); }
static int modern;
static void rpc_object_begin(void) { rpc_text(modern ? "{\"resultType\":\"complete\"," : "{"); }
static void rpc_string(const u8 *s, usize n) {
    putchar('"');
    for (usize i = 0; i < n; i++) {
        if (s[i] == '"' || s[i] == '\\') putchar('\\');
        putchar(s[i]);
    }
    putchar('"');
}
#include "index.h"
int main(int argc, char **argv) {
    if (argc != 3) return 2;
    modern = argv[1][1] == '+';
    const u8 *data = (const u8 *)argv[2];
    usize n = strlen(argv[2]);
    switch (*argv[1]) {
    case 't': mcp_tools(); return 0;
    case 'l': mcp_resources(); return 0;
    case 'r': return !mcp_read(data, n);
    case 's': return !mcp_search(data, n);
    case 'f': return !mcp_fetch(data, n);
    }
    return 2;
}
"""

QUERIES = [
    "BAIFAI", "What is BAIFAI?", "How do I install BAIFAI?", "How to build the BAIFAI compiler",
    "typed holes", "how do i inspect a typed hole", "write a postcondition", "hello world",
    "BAIFAI Prover", "verification proof scope", "compiler pass checks", "token benchmarks",
    "BAIFAI Reader", "MCP", "raspberry pi", "BAIFAI language reference", "cite the paper",
    "binary format", "json schemas", "guarded edit", "CLI protocol", "reading token costs",
    "Beacon", "zzzzunrelatedword", "the a an", "hole_holes", "Ｔyped—holes", "İn BAIFAI",
    "x" * 512, "BAIFAI " * 32, "é typed", "δοκιμή", "中文", "hello hello world",
]


def compare(bundle, work):
    docs = json.loads((bundle/"site/agents/catalog.json").read_bytes())
    for bad in ([], docs + docs, [dict(docs[0], url="https://other.example/")],
                [dict(docs[0], text="x" * 65537)], [dict(docs[0], id="/../")]):
        try:
            generate(bad)
        except ValueError:
            continue
        raise AssertionError("bad catalog accepted")
    (work/"index.h").write_text(generate(docs))
    (work/"run.c").write_text(HARNESS)
    subprocess.run(["clang", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                    "run.c", "-o", "query"], cwd=work, check=True)
    app = subprocess.Popen([bundle/"wb-direct", "-mcp-stdio", bundle],
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def rpc(method, notify=False, **params):
        request = dict(jsonrpc="2.0", method=method, params=params)
        if not notify:
            request["id"] = 1
        app.stdin.write((json.dumps(request) + "\n").encode())
        app.stdin.flush()
        if not notify:
            return json.loads(app.stdout.readline())["result"]

    def call(mode, arg="", valid=True):
        proc = subprocess.run([work/"query", mode, arg], stdout=subprocess.PIPE, timeout=5)
        assert proc.returncode == int(not valid), (mode, arg, proc.returncode)
        if valid:
            assert len(proc.stdout) < 2 << 20
            return json.loads(proc.stdout)
        assert not proc.stdout

    try:
        rpc("initialize", protocolVersion="2025-11-25", capabilities={}, clientInfo=dict(name="test", version="1"))
        rpc("notifications/initialized", notify=True)
        assert call("tools") == rpc("tools/list")
        assert call("list") == rpc("resources/list")
        for method, arg in (("t", ""), ("l", ""), ("s", "typed holes"),
                            ("f", "/"), ("r", "https://baifai.dev/")):
            assert call(method + "+", arg) == dict(resultType="complete", **call(method, arg))
        for d in docs:
            assert call("fetch", d["id"]) == rpc("tools/call", name="fetch", arguments=dict(id=d["id"])), d["id"]
            assert call("read", d["url"]) == rpc("resources/read", uri=d["url"]), d["id"]
        for q in QUERIES:
            assert call("search", q) == rpc("tools/call", name="search", arguments=dict(query=q)), q
        for q in ("", "x " * 33, "x" * 513, "!!!", b"\xff", b"\xc0\x80", b"\xed\xa0\x80",
                  b"\xf4\x90\x80\x80", b"\xe2\x82"):
            call("search", q, False)
        call("fetch", "/absent/", False)
        call("read", "https://other.example/", False)
        print(f"Matched tools, resources, {len(docs)} fetch/read pairs and {len(QUERIES)} queries")
    finally:
        app.stdin.close()
        app.wait(timeout=5)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        compare(Path(sys.argv[1]).resolve(), Path(tmp))
