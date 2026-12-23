#!/usr/bin/env python3
"""Client & CLI for configuring a running BAIFAI OS + Beacon AWS instance over MCP & HTTP.

Supports:
  - Public discovery (`/.well-known/baifai.json`, `/llms.txt`, `/_baifai/health`)
  - Streamable HTTP Model Context Protocol (`POST /mcp`, JSON-RPC 2.0):
      initialize, tools/list, baifai_status, baifai_list_files, baifai_get_file,
      baifai_put_file, baifai_delete_file, baifai_configure, baifai_commit, baifai_rollback
  - Raw binary asset uploads via `PUT /_baifai/site/<path>` (PNG/ICO/WOFF2/WASM/etc.)
  - Atomic whole-directory website synchronization (`sync <dir>`) with automatic
    `/index.html` and `/404.html` invariants, NVMe two-bank commit, and live HTTP verification.

Initial authentication on AWS EC2 uses either:
  1. The EC2 `instance-id` (e.g. `i-0123456789abcdef0`), bound automatically via AWS Nitro IMDSv2, or
  2. `BAIFAI_TOKEN=<secret>` supplied in EC2 User-Data at launch, or
  3. A rotated token persisted to EBS NVMe via `baifai_configure(rotate_token=...)` + `baifai_commit`.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
from pathlib import Path
import sys
import time
from urllib.parse import urlparse

MAX_RAW_PUT_BYTES = 63_500
MAX_MCP_TEXT_BYTES = 48_000
MAX_FILES = 64
MAX_ARENA_BYTES = 1_835_008

DEFAULT_404_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>404 Not Found — BAIFAI OS Beacon</title>
  <style>
    body{font-family:system-ui,-apple-system,sans-serif;background:#0b1020;color:#e8eefc;display:grid;place-items:center;min-height:90vh;margin:0}
    main{max-width:34rem;padding:2rem;border:1px solid #243258;border-radius:12px;background:#111933}
    a{color:#7dd3fc}
  </style>
</head>
<body>
  <main>
    <h1>404 — Route Not Found</h1>
    <p>Served directly by BAIFAI OS + Beacon on bare-metal ARM64.</p>
    <p><a href="/">Return to homepage</a></p>
  </main>
</body>
</html>
"""


class BaifaiClientError(RuntimeError):
    pass


class BaifaiAwsClient:
    """Zero-dependency HTTP/1.1 + Streamable HTTP MCP client for BAIFAI OS + Beacon."""

    def __init__(self, base_url: str, token: str | None = None, timeout: float = 15.0):
        if "://" not in base_url:
            base_url = f"http://{base_url}"
        parsed = urlparse(base_url)
        if parsed.scheme != "http":
            raise BaifaiClientError(f"BAIFAI OS direct bare-metal endpoint uses http:// (got {parsed.scheme}://)")
        self.host = parsed.hostname or ""
        if not self.host:
            raise BaifaiClientError(f"Invalid BAIFAI OS URL: {base_url!r}")
        self.port = parsed.port or 80
        self.base_url = f"http://{self.host}" + (f":{self.port}" if self.port != 80 else "")
        self.token = token
        self.timeout = timeout
        self._rpc_id = 0

    def request(
        self,
        method: str,
        path: str,
        body: bytes = b"",
        headers: dict[str, str] | None = None,
        auth: bool = False,
    ) -> tuple[int, dict[str, str], bytes]:
        req_headers = {
            "Host": self.host if self.port == 80 else f"{self.host}:{self.port}",
            "Connection": "close",
            "User-Agent": "baifai-configure/2.0",
        }
        if body:
            req_headers["Content-Length"] = str(len(body))
        if auth:
            if not self.token:
                raise BaifaiClientError("Bearer token (--token or BAIFAI_TOKEN) is required for authenticated actions")
            req_headers["Authorization"] = f"Bearer {self.token}"
        if headers:
            req_headers.update(headers)

        last_err: Exception | None = None
        for attempt in range(3):
            conn = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
            try:
                conn.request(method, path, body=body if body else None, headers=req_headers)
                resp = conn.getresponse()
                raw = resp.read()
                resp_headers = {k.lower(): v for k, v in resp.getheaders()}
                return resp.status, resp_headers, raw
            except (OSError, http.client.HTTPException) as exc:
                last_err = exc
                time.sleep(0.25 * (attempt + 1))
            finally:
                conn.close()
        raise BaifaiClientError(f"HTTP {method} {self.base_url}{path} failed: {last_err}")

    def wait_ready(self, timeout_sec: float = 120.0, poll_sec: float = 2.0) -> dict:
        deadline = time.monotonic() + timeout_sec
        last_err = "not yet reachable"
        while time.monotonic() < deadline:
            try:
                status, _, body = self.request("GET", "/_baifai/health")
                if status == 200:
                    data = json.loads(body.decode("utf-8"))
                    if data.get("os") == "BAIFAI-OS":
                        return data
                last_err = f"HTTP {status}"
            except Exception as exc:
                last_err = str(exc)
            time.sleep(poll_sec)
        raise BaifaiClientError(f"Timed out after {timeout_sec:.0f}s waiting for {self.base_url}: {last_err}")

    # --- Public Discovery ---
    def discover(self) -> dict:
        st_wk, _, b_wk = self.request("GET", "/.well-known/baifai.json")
        st_hl, _, b_hl = self.request("GET", "/_baifai/health")
        st_ll, _, b_ll = self.request("GET", "/llms.txt")
        if st_wk != 200 or st_hl != 200 or st_ll != 200:
            raise BaifaiClientError(f"Discovery failed: well-known={st_wk}, health={st_hl}, llms={st_ll}")
        return {
            "base_url": self.base_url,
            "well_known": json.loads(b_wk.decode("utf-8")),
            "health": json.loads(b_hl.decode("utf-8")),
            "llms_txt": b_ll.decode("utf-8"),
        }

    # --- Streamable HTTP MCP (`POST /mcp`) ---
    def mcp_rpc(self, method: str, params: dict | None = None, auth: bool = False) -> dict:
        self._rpc_id += 1
        payload: dict[str, object] = {"jsonrpc": "2.0", "id": self._rpc_id, "method": method}
        if params is not None:
            payload["params"] = params
        raw_req = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        if len(raw_req) > MAX_RAW_PUT_BYTES:
            raise BaifaiClientError(f"MCP request exceeds 64 KiB single-request window ({len(raw_req)} bytes)")
        status, _, body = self.request(
            "POST",
            "/mcp",
            body=raw_req,
            headers={"Content-Type": "application/json"},
            auth=auth,
        )
        text = body.decode("utf-8", errors="replace")
        if status != 200:
            raise BaifaiClientError(f"MCP {method} HTTP {status}: {text}")
        rpc = json.loads(text)
        if "error" in rpc:
            raise BaifaiClientError(f"MCP {method} JSON-RPC error: {rpc['error']}")
        return rpc["result"]

    def mcp_initialize(self) -> dict:
        return self.mcp_rpc(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "baifai-configure", "version": "2.0"},
            },
            auth=False,
        )

    def mcp_list_tools(self) -> list[dict]:
        res = self.mcp_rpc("tools/list", {}, auth=False)
        return res.get("tools", [])

    def mcp_call_tool(self, name: str, arguments: dict | None = None, auth: bool = True) -> str:
        res = self.mcp_rpc(
            "tools/call",
            {"name": name, "arguments": arguments or {}},
            auth=auth,
        )
        content = res.get("content", [])
        text = content[0].get("text", "") if content else ""
        if res.get("isError"):
            raise BaifaiClientError(f"MCP tool {name} returned error: {text}")
        return text

    def status(self) -> dict:
        return json.loads(self.mcp_call_tool("baifai_status", {}, auth=bool(self.token)))

    def list_files(self) -> list[dict]:
        data = json.loads(self.mcp_call_tool("baifai_list_files", {}, auth=True))
        return data.get("catalog", [])

    def get_file(self, route: str, staged: bool = False) -> tuple[int, dict[str, str], bytes]:
        if not route.startswith("/"):
            route = "/" + route
        if staged:
            return self.request("GET", f"/_baifai/site{route}", auth=True)
        return self.request("GET", route, auth=False)

    def put_file(self, route: str, data: bytes, prefer_mcp: bool = True) -> dict:
        if not route.startswith("/"):
            route = "/" + route
        if len(data) > MAX_RAW_PUT_BYTES:
            raise BaifaiClientError(
                f"{route} is {len(data)} bytes (exceeds {MAX_RAW_PUT_BYTES}-byte per-file bare-metal buffer limit)"
            )
        # Use MCP `baifai_put_file` for clean UTF-8 text assets without NUL bytes;
        # use REST `PUT /_baifai/site/<route>` for binary or large assets.
        if prefer_mcp and b"\x00" not in data and len(data) <= MAX_MCP_TEXT_BYTES:
            try:
                text = data.decode("utf-8")
                encoded_probe = json.dumps({"path": route, "content": text}, separators=(",", ":"), ensure_ascii=False)
                if len(encoded_probe.encode("utf-8")) <= MAX_MCP_TEXT_BYTES:
                    res = json.loads(self.mcp_call_tool("baifai_put_file", {"path": route, "content": text}, auth=True))
                    res["transport"] = "mcp"
                    res["path"] = route
                    return res
            except UnicodeDecodeError:
                pass

        status, _, body = self.request(
            "PUT",
            f"/_baifai/site{route}",
            body=data,
            headers={"Content-Type": "application/octet-stream"},
            auth=True,
        )
        if status not in (200, 201):
            raise BaifaiClientError(f"PUT /_baifai/site{route} failed with HTTP {status}: {body.decode('utf-8', 'replace')}")
        res = json.loads(body.decode("utf-8"))
        res["transport"] = "rest"
        res["path"] = route
        return res

    def delete_file(self, route: str) -> dict:
        if not route.startswith("/"):
            route = "/" + route
        return json.loads(self.mcp_call_tool("baifai_delete_file", {"path": route}, auth=True))

    def configure(
        self,
        csp_strict: bool | None = None,
        cache_mode: int | None = None,
        rotate_token: str | None = None,
    ) -> dict:
        args: dict[str, object] = {}
        if csp_strict is not None:
            args["csp_strict"] = bool(csp_strict)
        if cache_mode is not None:
            if cache_mode not in (0, 1, 2, 3):
                raise BaifaiClientError("cache_mode must be 0 (no-cache), 1 (60s), 2 (3600s), or 3 (86400s)")
            args["cache_mode"] = cache_mode
        if rotate_token is not None:
            if len(rotate_token) < 8:
                raise BaifaiClientError("rotate_token must be at least 8 characters")
            args["rotate_token"] = rotate_token
        res = json.loads(self.mcp_call_tool("baifai_configure", args, auth=True))
        if rotate_token is not None:
            self.token = rotate_token
        return res

    def commit(self) -> dict:
        return json.loads(self.mcp_call_tool("baifai_commit", {}, auth=True))

    def rollback(self) -> dict:
        return json.loads(self.mcp_call_tool("baifai_rollback", {}, auth=True))

    # --- Whole-Directory Turnkey Website Sync ---
    def sync_directory(
        self,
        site_dir: Path,
        prune: bool = True,
        csp_strict: bool | None = None,
        cache_mode: int | None = None,
        verify_live: bool = True,
    ) -> dict:
        site_dir = site_dir.resolve()
        if not site_dir.is_dir():
            raise BaifaiClientError(f"Website directory does not exist: {site_dir}")

        local_files: dict[str, bytes] = {}
        for p in sorted(site_dir.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(site_dir).as_posix()
            if any(part.startswith(".") for part in rel.split("/")):
                continue
            route = "/" + rel
            raw = p.read_bytes()
            if len(raw) > MAX_RAW_PUT_BYTES:
                raise BaifaiClientError(f"{route} ({len(raw)} bytes) exceeds per-file limit ({MAX_RAW_PUT_BYTES} bytes)")
            local_files[route] = raw

        if "/index.html" not in local_files:
            raise BaifaiClientError(f"{site_dir} must include an index.html at root")
        if "/404.html" not in local_files:
            local_files["/404.html"] = DEFAULT_404_HTML.encode("utf-8")

        if len(local_files) > MAX_FILES:
            raise BaifaiClientError(f"Site has {len(local_files)} files (max {MAX_FILES})")
        total_bytes = sum(len(v) for v in local_files.values())
        if total_bytes > MAX_ARENA_BYTES:
            raise BaifaiClientError(f"Site totals {total_bytes} bytes (max {MAX_ARENA_BYTES})")

        # 1. Inspect current live catalog
        existing = {item["path"]: item for item in self.list_files()}

        # 2. Prune stale routes first (never deleting /index.html or /404.html)
        deleted: list[str] = []
        if prune:
            for old_route in sorted(existing):
                if old_route not in local_files and old_route not in ("/index.html", "/404.html"):
                    self.delete_file(old_route)
                    deleted.append(old_route)

        # 3. Upload /index.html and /404.html first, then remaining assets
        ordered_routes = ["/index.html", "/404.html"] + [
            r for r in sorted(local_files) if r not in ("/index.html", "/404.html")
        ]
        uploaded: list[dict] = []
        for route in ordered_routes:
            res = self.put_file(route, local_files[route], prefer_mcp=True)
            uploaded.append(res)

        # 4. Apply optional security/cache policy
        if csp_strict is not None or cache_mode is not None:
            self.configure(csp_strict=csp_strict, cache_mode=cache_mode)

        # 5. Atomic two-bank NVMe commit!
        committed = self.commit()

        # 6. End-to-end live HTTP verification of every deployed route + ETag 304 check
        verified_routes = 0
        if verify_live:
            for route, expected_bytes in local_files.items():
                expected_status = 404 if route == "/404.html" else 200
                st, hdrs, got = self.request("GET", route)
                if st != expected_status or got != expected_bytes:
                    raise BaifaiClientError(
                        f"Live verification mismatch on {route}: HTTP {st} (expected {expected_status}), expected {len(expected_bytes)}B, got {len(got)}B"
                    )
                verified_routes += 1
            # Verify ETag 304 conditional GET on "/"
            st_root, hdrs_root, got_root = self.request("GET", "/")
            if st_root != 200 or got_root != local_files["/index.html"]:
                raise BaifaiClientError(f"Root '/' verification failed with HTTP {st_root}")
            etag = hdrs_root.get("etag")
            if etag:
                st_304, _, body_304 = self.request("GET", "/", headers={"If-None-Match": etag})
                if st_304 != 304 or len(body_304) != 0:
                    raise BaifaiClientError(f"Conditional ETag GET failed: expected 304 empty, got {st_304}")

        return {
            "base_url": self.base_url,
            "uploaded_files": len(uploaded),
            "deleted_files": deleted,
            "total_bytes": total_bytes,
            "transports": {
                "mcp": sum(1 for u in uploaded if u.get("transport") == "mcp"),
                "rest": sum(1 for u in uploaded if u.get("transport") == "rest"),
            },
            "active_bank": committed.get("active_bank"),
            "generation": committed.get("generation"),
            "nvme_commits": committed.get("nvme_commits"),
            "verified_live_routes": verified_routes,
        }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Configure a running BAIFAI OS + Beacon AWS instance via MCP and HTTP.")
    ap.add_argument("--url", required=True, help="Instance URL or IP (e.g. http://54.1.2.3)")
    ap.add_argument("--token", default=None, help="Bearer token (initial EC2 instance-id, BAIFAI_TOKEN, or rotated token)")
    ap.add_argument("--timeout", type=float, default=15.0, help="HTTP timeout in seconds")
    ap.add_argument("--wait-ready", type=float, default=0.0, help="Wait up to N seconds for instance boot before running")

    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("discover", help="Fetch public BAIFAI OS discovery endpoints")
    sub.add_parser("tools", help="Initialize MCP and list all BAIFAI OS MCP tools")
    sub.add_parser("status", help="Inspect BAIFAI OS status via MCP baifai_status")
    sub.add_parser("list", help="List hosted Beacon website files via MCP baifai_list_files")

    p_get = sub.add_parser("get", help="Fetch a hosted route")
    p_get.add_argument("route")
    p_get.add_argument("--staged", action="store_true", help="Read from uncommitted staged bank")
    p_get.add_argument("--out", type=Path, default=None, help="Write bytes to file instead of stdout")

    p_put = sub.add_parser("put", help="Stage a file at route via MCP (text) or REST (binary)")
    p_put.add_argument("route")
    p_put.add_argument("file", type=Path)
    p_put.add_argument("--commit", action="store_true", help="Immediately commit to NVMe after staging")

    p_del = sub.add_parser("delete", help="Delete a staged file via MCP baifai_delete_file")
    p_del.add_argument("route")
    p_del.add_argument("--commit", action="store_true", help="Immediately commit to NVMe after deleting")

    p_cfg = sub.add_parser("configure", help="Update security headers, cache policy, or rotate bearer token")
    p_cfg.add_argument("--csp-strict", choices=["0", "1"], default=None)
    p_cfg.add_argument("--cache-mode", type=int, choices=[0, 1, 2, 3], default=None)
    p_cfg.add_argument("--rotate-token", default=None)
    p_cfg.add_argument("--commit", action="store_true", help="Immediately commit to NVMe")

    sub.add_parser("commit", help="Atomically commit staged site + config to EBS NVMe via MCP baifai_commit")
    sub.add_parser("rollback", help="Roll back uncommitted staged edits via MCP baifai_rollback")

    p_sync = sub.add_parser("sync", help="Deploy an entire local website folder via MCP/REST + atomic NVMe commit")
    p_sync.add_argument("dir", type=Path, help="Local website directory containing index.html")
    p_sync.add_argument("--no-prune", action="store_true", help="Keep existing remote routes not present locally")
    p_sync.add_argument("--csp-strict", choices=["0", "1"], default=None)
    p_sync.add_argument("--cache-mode", type=int, choices=[0, 1, 2, 3], default=None)

    args = ap.parse_args(argv)
    client = BaifaiAwsClient(args.url, token=args.token, timeout=args.timeout)

    if args.wait_ready > 0:
        client.wait_ready(timeout_sec=args.wait_ready)

    if args.cmd == "discover":
        out = client.discover()
    elif args.cmd == "tools":
        init_res = client.mcp_initialize()
        tools = client.mcp_list_tools()
        out = {"serverInfo": init_res.get("serverInfo"), "tools_count": len(tools), "tools": tools}
    elif args.cmd == "status":
        out = client.status()
    elif args.cmd == "list":
        out = {"catalog": client.list_files()}
    elif args.cmd == "get":
        st, hdrs, raw = client.get_file(args.route, staged=args.staged)
        if args.out:
            args.out.write_bytes(raw)
            out = {"status": st, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "saved": str(args.out)}
        else:
            sys.stdout.buffer.write(raw)
            return 0 if st == 200 else 1
    elif args.cmd == "put":
        out = client.put_file(args.route, args.file.read_bytes())
        if args.commit:
            out["committed"] = client.commit()
    elif args.cmd == "delete":
        out = client.delete_file(args.route)
        if args.commit:
            out["committed"] = client.commit()
    elif args.cmd == "configure":
        csp = None if args.csp_strict is None else (args.csp_strict == "1")
        out = client.configure(csp_strict=csp, cache_mode=args.cache_mode, rotate_token=args.rotate_token)
        if args.commit:
            out["committed"] = client.commit()
    elif args.cmd == "commit":
        out = client.commit()
    elif args.cmd == "rollback":
        out = client.rollback()
    elif args.cmd == "sync":
        csp = None if args.csp_strict is None else (args.csp_strict == "1")
        out = client.sync_directory(
            args.dir,
            prune=not args.no_prune,
            csp_strict=csp,
            cache_mode=args.cache_mode,
        )
    else:
        raise BaifaiClientError(f"Unknown subcommand {args.cmd}")

    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
