#!/usr/bin/env python3
"""HTTP/1.1 + RFC 6455 WebSocket transport for `baifai app-serve`.

Serves an application's page and a health check, and relays WebSocket frames between
connected peers. `baifai serve` checks the `.bf` module and runs its tests at startup.
"""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import socket
import struct
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, unquote


class VmBridge:
    def __init__(self, baifai_bin: str, bf_path: str):
        self.lock = threading.Lock()
        self.req_id = 0
        self.proc = subprocess.Popen(
            [baifai_bin, "serve"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        loaded = self._rpc("load", {"path": bf_path})
        self.program_id = loaded["program_id"]
        self.total_proven = bool(loaded.get("total_proven", False))
        self.total_claimed = bool(loaded.get("total_claimed", False))
        ran = self._rpc("run", {})
        if not ran.get("success", False):
            raise RuntimeError(f"BAIFAI self-test failed at boot: {ran}")
        self.tests_passed = len(ran.get("tests", []))

    def _rpc(self, method: str, params: dict) -> dict:
        with self.lock:
            self.req_id += 1
            req = json.dumps({"id": self.req_id, "method": method, "params": params}, separators=(",", ":")) + "\n"
            self.proc.stdin.write(req)
            self.proc.stdin.flush()
            line = self.proc.stdout.readline()
        if not line:
            rc = self.proc.poll()
            raise RuntimeError(f"baifai serve closed pipe (rc={rc})")
        resp = json.loads(line)
        if not resp.get("ok"):
            raise RuntimeError(f"baifai serve {method} failed: {resp.get('error')}")
        return resp["result"]

    def call_bf(self, alias: str, args: list) -> object:
        res = self._rpc("call_export", {"alias": alias, "args": args})
        return res["value"]


class AppServer:
    def __init__(self, vm: VmBridge, html_path: str):
        self.vm = vm
        self.page = Path(html_path).read_bytes()
        self.page_path = "/" + Path(html_path).name
        self.lock = threading.RLock()
        self.ws_peers: dict[str, tuple[socket.socket, threading.Lock]] = {}


def recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError("connection closed")
        buf.extend(chunk)
    return bytes(buf)


def ws_read_frame(sock: socket.socket) -> tuple[int, bytes]:
    hdr = recv_exact(sock, 2)
    op = hdr[0] & 0x0F
    masked = (hdr[1] & 0x80) != 0
    ln = hdr[1] & 0x7F
    if ln == 126:
        ln = struct.unpack(">H", recv_exact(sock, 2))[0]
    elif ln == 127:
        ln = struct.unpack(">Q", recv_exact(sock, 8))[0]
    if ln > (1 << 20):
        raise ValueError("ws frame > 1MiB")
    mask = recv_exact(sock, 4) if masked else b""
    pay = bytearray(recv_exact(sock, ln))
    if masked:
        for i in range(ln):
            pay[i] ^= mask[i & 3]
    return op, bytes(pay)


def ws_write_frame(sock: socket.socket, op: int, payload: bytes) -> None:
    hdr = bytearray([0x80 | (op & 0x0F)])
    n = len(payload)
    if n < 126:
        hdr.append(n)
    elif n <= 65535:
        hdr.append(126)
        hdr.extend(struct.pack(">H", n))
    else:
        hdr.append(127)
        hdr.extend(struct.pack(">Q", n))
    sock.sendall(bytes(hdr) + payload)


def write_http(sock: socket.socket, code: int, ctype: str, raw: bytes) -> None:
    status = "200 OK" if code == 200 else "400 Bad Request"
    hdr = (
        f"HTTP/1.1 {status}\r\n"
        f"Content-Type: {ctype}\r\n"
        f"Content-Length: {len(raw)}\r\n"
        "Connection: close\r\n\r\n"
    ).encode("utf-8")
    sock.sendall(hdr + raw)


def write_json(sock: socket.socket, code: int, obj: object) -> None:
    write_http(sock, code, "application/json; charset=utf-8", json.dumps(obj).encode("utf-8"))


def handle_client(app: AppServer, conn: socket.socket) -> None:
    try:
        buf = bytearray()
        while b"\r\n\r\n" not in buf and len(buf) < 65536:
            ch = conn.recv(4096)
            if not ch:
                return
            buf.extend(ch)
        sep = buf.find(b"\r\n\r\n")
        if sep < 0:
            return
        head_text = bytes(buf[:sep]).decode("iso-8859-1", "replace")
        leftover = bytes(buf[sep + 4 :])
        lines = head_text.split("\r\n")
        parts = lines[0].split()
        if len(parts) < 2:
            return
        method = parts[0]
        path, _, qstr = parts[1].partition("?")
        qs = {k: unquote(v[0]) for k, v in parse_qs(qstr, keep_blank_values=True).items() if v}
        headers = {}
        for ln in lines[1:]:
            if ":" in ln:
                hk, hv = ln.split(":", 1)
                headers[hk.strip().lower()] = hv.strip()

        if path == "/ws":
            ws_key = headers.get("sec-websocket-key")
            if not ws_key:
                return
            pid = qs.get("player_id", "anon")
            accept = base64.b64encode(
                hashlib.sha1((ws_key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
            ).decode("ascii")
            conn.sendall(
                (
                    "HTTP/1.1 101 Switching Protocols\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                ).encode("ascii")
            )
            wlock = threading.Lock()
            with app.lock:
                app.ws_peers[pid] = (conn, wlock)
            try:
                while True:
                    op, payload = ws_read_frame(conn)
                    if op == 0x8:
                        break
                    if op in (0x1, 0x2):
                        with app.lock:
                            peers = list(app.ws_peers.items())
                        for oid, (psock, plock) in peers:
                            if oid != pid:
                                with plock:
                                    try:
                                        ws_write_frame(psock, op, payload)
                                    except Exception:
                                        pass
            finally:
                with app.lock:
                    app.ws_peers.pop(pid, None)
            return

        if method == "GET" and path in ("/", "/index.html", app.page_path):
            write_http(conn, 200, "text/html; charset=utf-8", app.page)
            return
        if path == "/api/health":
            write_json(
                conn,
                200,
                {
                    "ok": True,
                    "runtime": "baifai-register-vm-2.1",
                    "baifai_program_id": app.vm.program_id,
                    "total_proven": app.vm.total_proven,
                    "total_claimed": app.vm.total_claimed,
                },
            )
            return
        write_json(conn, 400, {"error": "unknown endpoint"})
    except Exception:
        pass
    finally:
        try:
            conn.close()
        except Exception:
            pass


def main() -> None:
    if len(sys.argv) != 5:
        sys.exit("usage: app_serve_transport.py <baifai_bin> <module.bf> <html_path> <host:port>")
    baifai_bin, bf_path, html_path, addr = sys.argv[1:5]
    vm = VmBridge(baifai_bin, bf_path)
    host, _, port_s = addr.rpartition(":")
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((host or "127.0.0.1", int(port_s)))
    srv.listen(64)
    print(
        f"BAIFAI 2.1 VM App Server online at http://{addr} "
        f"(program {vm.program_id[:12]}, {vm.tests_passed} VM test suites passed)",
        flush=True,
    )
    app = AppServer(vm, html_path)
    while True:
        conn, _ = srv.accept()
        threading.Thread(target=handle_client, args=(app, conn), daemon=True).start()


if __name__ == "__main__":
    main()
