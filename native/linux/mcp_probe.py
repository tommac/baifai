"""Offline HTTP/1.1 probe. Usage: [BEACON_RUNNER=qemu-aarch64] python3 mcp_probe.py EXE BUNDLE"""
from http.client import HTTPResponse
from itertools import count
from pathlib import Path
import json
import os
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import time

HOST = "baifai.dev"
BASE = "https://" + HOST
VERSION = "2025-11-25"
TIMEOUT = 90
EXPECTED = {
    "X-BAIFAI-Engine": "baifaiWbServer",
    "Strict-Transport-Security": "max-age=31536000",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store, no-transform",
    "X-Robots-Tag": "noindex",
}


def exercise(sock, site):
    peers, ids = count(), count(1)

    def http(obj, expected=200, extra=None, path="/mcp", method="POST"):
        body = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        # Each simulated peer gets an independent budget. All I/O uses AF_UNIX.
        subnet, peer = divmod(next(peers), 254)
        headers = {"Host": HOST, "X-Real-IP": f"127.0.{subnet}.{peer + 1}",
                   "Connection": "close", "Content-Length": str(len(body)),
                   "Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   "MCP-Protocol-Version": VERSION}
        headers.update(extra or {})
        request = f"{method} {path} HTTP/1.1\r\n"
        request += "".join(f"{k}: {v}\r\n" for k, v in headers.items()) + "\r\n"
        with socket.socket(socket.AF_UNIX) as conn:
            conn.settimeout(TIMEOUT)
            conn.connect(str(sock))
            conn.sendall(request.encode("ascii") + body)
            with HTTPResponse(conn, method=method) as response:
                response.begin()
                data = response.read(4 << 20)
                assert response.status == expected, (method, path, expected, response.status, data[:180])
                h = response.headers
                if h.get("Content-Length") is not None:
                    assert int(h["Content-Length"]) == len(data)
        if expected != 200:
            if expected == 202:
                assert not data
            return h
        assert h.get_content_type() == "application/json"
        for key, value in EXPECTED.items():
            assert h.get_all(key) == [value], (key, h.get_all(key))
        return json.loads(data)

    def rpc(method, params=None, error=False):
        seq = next(ids)
        result = http(dict(jsonrpc="2.0", id=seq, method=method, params=params or {}))
        assert result["jsonrpc"] == "2.0" and result["id"] == seq, (method, seq)
        if error:
            assert "result" not in result and isinstance(result["error"]["code"], int), method
            return
        assert "error" not in result, (method, str(result)[:180])
        return result["result"]

    def tool(name, args, fail=False):
        result = rpc("tools/call", dict(name=name, arguments=args))
        assert result.get("isError", False) is fail, (name, str(result)[:180])
        if not fail:
            item, = result["content"]
            assert item["type"] == "text" and json.loads(item["text"]) == result["structuredContent"]
            return result["structuredContent"]

    init = rpc("initialize", {"protocolVersion": VERSION, "capabilities": {},
                              "clientInfo": {"name": "beacon-probe", "version": "1"}})
    assert init["protocolVersion"] == VERSION and init["serverInfo"]["name"] == "baifai-docs"
    assert {"tools", "resources"} <= init["capabilities"].keys()
    http(dict(jsonrpc="2.0", method="notifications/initialized"), 202)
    tools = rpc("tools/list")["tools"]
    assert sorted(t["name"] for t in tools) == ["fetch", "search"]
    for entry in tools:
        assert entry["annotations"]["readOnlyHint"] is True
        assert entry["title"] and entry["annotations"]["title"] == entry["title"]
        assert entry["inputSchema"]["type"] == "object" and entry["outputSchema"]["type"] == "object"

    catalog = json.loads((site / "agents/catalog.json").read_bytes())
    docs = {d["id"]: d for d in catalog}
    assert len(docs) == len(catalog) > 0
    for query, first in [("typed holes", "/docs/language/#first-class-typed-holes-hole"),
                         ("Beacon", "/webserver/")]:
        hits = tool("search", {"query": query})["results"]
        assert 0 < len(hits) <= 8 and hits[0]["id"] == first, (query, hits[:1])
        for hit in hits:
            assert hit == {k: docs[hit["id"]][k] for k in ("id", "title", "url")}
    assert "View Beacon on GitHub" in docs["/webserver/"]["text"]
    assert tool("search", {"query": "zzzzunrelatedword"}) == {"results": []}

    resources = rpc("resources/list")["resources"]
    assert len(resources) == len(docs) and {r["uri"] for r in resources} == {d["url"] for d in catalog}
    for resource in resources:
        key = resource["name"]
        doc = docs[key]
        assert resource["uri"] == doc["url"] == BASE + key
        assert resource["size"] == len(doc["text"].encode()) and resource["mimeType"] == "text/plain", key
        assert tool("fetch", {"id": key}) == doc, key
        item, = rpc("resources/read", {"uri": doc["url"]})["contents"]
        assert item["uri"] == doc["url"] and item["text"] == doc["text"] and item["mimeType"] == "text/plain", key
        path, _, anchor = key.partition("#")
        page = (site / path.strip("/") / "index.html").read_text(encoding="utf-8")
        assert not anchor or f'id="{anchor}"' in page, key
    print(f"MCP {VERSION} verified both tools and all {len(docs)} resource listings, fetches, reads and citations.")

    modern = "2026-07-28"
    meta = {"io.modelcontextprotocol/protocolVersion": modern,
            "io.modelcontextprotocol/clientCapabilities": {}}
    headers = {"MCP-Protocol-Version": modern, "MCP-Method": "tools/call", "MCP-Name": "fetch"}
    req = dict(jsonrpc="2.0", method="tools/call", id="q", params=dict(
        _meta=meta, name="fetch", arguments=dict(id="/webserver/")))
    reply = http(req, extra=headers)
    assert reply["id"] == "q" and reply["result"]["resultType"] == "complete"
    assert reply["result"]["structuredContent"] == docs["/webserver/"]
    for key, wrong in [("MCP-Name", "search"), ("MCP-Method", "ping"), ("MCP-Protocol-Version", VERSION)]:
        http(req, 400, {**headers, key: wrong})
    http(req, 400, {**headers, "mcp-method": "tools/call"})
    http(req, 400, {"Transfer-Encoding": "chunked"})
    http(b'{"jsonrpc":"2.0","method":"ping","method":"initialize","id":3}', 400)
    print("Modern MCP, header consistency, duplicate fields and message framing passed.")

    tool("fetch", {"id": "/not-in-the-index/"}, fail=True)
    tool("search", {"query": "x" * 513}, fail=True)
    rpc("resources/read", {"uri": BASE + "/absent/"}, error=True)
    assert http(b"", 405, method="GET")["Allow"] == "POST"
    http({}, 403, {"Origin": "https://other.example"})
    http({}, 403, {"Sec-Fetch-Site": "cross-site"})
    http({}, 404, {"Host": "booksetter.com"})
    http({}, 404, path="/mcp?x=1")
    http([{}], 400, {"MCP-Protocol-Version": "2025-03-26"})
    http(b" " * 65537, 413)
    http({}, 415, {"Content-Type": "text/plain"})
    print("Unknown resources, query bounds, method, origin, host, target, batch, size and type checks passed.")


def main(exe, bundle):
    command = shlex.split(os.environ.get("BEACON_RUNNER", "")) + [str(exe.resolve()), str(bundle.resolve())]
    with tempfile.TemporaryDirectory(prefix="mcp-") as tmp:
        sock = Path(tmp) / "http.sock"
        proc = subprocess.Popen(command + ["--mcp", str(sock)], stdin=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + TIMEOUT
            while not sock.is_socket():
                if proc.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError(f"MCP startup failed or timed out, exit {proc.returncode}")
                time.sleep(.025)
            exercise(sock, bundle / "site")
            assert proc.poll() is None, proc.returncode
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise
        assert proc.returncode in (0, -signal.SIGTERM, 128 + signal.SIGTERM), proc.returncode


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        sys.exit("Run python3 mcp_probe.py EXE BUNDLE with assertions enabled")
    main(Path(sys.argv[1]), Path(sys.argv[2]))
