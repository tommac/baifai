"""Offline Beacon release test. Usage: [BEACON_RUNNER=qemu-aarch64] python3 probe.py EXE BUNDLE"""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import json
import os
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time

SITE, BOOK = "baifai.dev", "booksetter.com"
TIMEOUT = 90  # Allow cold startup under user-mode emulation.


def frame(target="/", method="GET", host=SITE, channel="site", validator="", **flags):
    fields = dict(CONTENT_LENGTH="0", SCGI="1", CHANNEL=channel, HOST=host, METHOD=method)
    if channel == "edge":
        fields.update(TLS=1, CHALLENGE=0, LIMITED=0, MCP=0)
    else:
        if channel == "asset":
            fields.update(GZIP=0, RANGE=0)
        fields.update(TARGET=target)
        if channel != "app":
            fields.update(VALIDATOR=validator)
    fields.update(flags)
    data = "".join(f"{k}\0{v}\0" for k, v in fields.items()).encode()
    return str(len(data)).encode() + b":" + data + b","


def parse(raw, status, head=False):
    header, body = raw.split(b"\r\n\r\n", 1)
    lines = header.decode("ascii").split("\r\n")
    fields = dict(line.split(": ", 1) for line in lines)
    assert len({k.lower() for k in fields}) == len(lines), lines
    assert fields["Status"].split()[0] == str(status), (status, lines)
    if status in (204, 304):
        assert "Content-Length" not in fields and not body
    else:
        length = int(fields["Content-Length"])
        assert length >= 0 and len(body) == (0 if head else length), lines
    return fields, body


def exercise(sock, bundle):
    manifest = json.loads((bundle / "manifest.json").read_bytes())
    files = manifest["files"]
    assert sha256((bundle / "server.bf").read_bytes()).hexdigest() == manifest["program"]

    def call(status, *args, raw=None, **kwargs):
        with socket.socket(socket.AF_UNIX) as conn:
            conn.settimeout(TIMEOUT)
            conn.connect(str(sock))
            conn.sendall(raw if raw is not None else frame(*args, **kwargs))
            conn.shutdown(socket.SHUT_WR)
            with conn.makefile("rb") as stream:
                reply = stream.read((32 << 20) + 16384)
        return parse(reply, status, kwargs.get("method") == "HEAD")

    def check_file(name):
        path = "/" + name
        code = 404 if name == "404.html" else 200
        tag = '"' + files[name] + '"'
        for channel in ("site", "asset"):
            get, body = call(code, path, channel=channel)
            head, _ = call(code, path, method="HEAD", channel=channel)
            assert get == head and get["ETag"] == tag and get["Content-Type"], path
            assert sha256(body).hexdigest() == files[name], path
            if channel == "asset":
                assert get["X-WB-Representation"] == "identity", path
        if path.endswith("/index.html"):
            alias = path.removesuffix("index.html")
            assert call(200, alias)[1] == body, alias

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(check_file, sorted(files)))
    print(f"Verified {len(files)} files on both static channels, GET/HEAD, hashes and aliases.")

    tag = '"' + files["index.html"] + '"'
    for value in (tag, "W/" + tag, '"old", ' + tag, "*", "x," * 31 + tag):
        assert call(304, validator=value)[0]["ETag"] == tag
    call(200, validator="x," * 32 + tag)
    call(304, method="HEAD", channel="asset", validator=tag)
    assert call(301, "/docs?q=a%20b&x=2")[0]["Location"] == "/docs/?q=a%20b&x=2"
    assert call(200, "/?v=1")[0]["ETag"] == tag
    for path in ("/.hidden", "/../index.html", "/docs//", "/missing", "/%2f"):
        assert sha256(call(404, path, validator="*")[1]).hexdigest() == files["404.html"]
    assert call(405, method="POST")[0]["Allow"] == "GET, HEAD"
    for ranged, mode in [(0, "gzip"), (1, "range")]:
        h, _ = call(200, channel="asset", GZIP=1, RANGE=ranged)
        assert h["X-WB-Representation"] == mode
    for host in (BOOK, "www." + BOOK):
        assert call(204, "-", "POST", host, "app")[0]["X-WB-Site"] == "book"
        call(403, "-", "CONNECT", host, "app")
        call(403, host=host)
    call(403, "-", host=SITE, channel="app")
    call(403, host=SITE + ".invalid")
    for host, method, flags, action in [
        (SITE, "GET", {}, "static"), (SITE, "POST", dict(MCP=1), "mcp"),
        (SITE, "GET", dict(MCP=1), "mcp-method"), (SITE, "GET", dict(TLS=0), "redirect-site"),
        (BOOK, "POST", {}, "book"), (BOOK, "GET", dict(LIMITED=1), "limited"),
        (BOOK, "GET", dict(TLS=0, CHALLENGE=1), "acme-book"), ("invalid", "GET", {}, "deny"),
    ]:
        h, _ = call(204, channel="edge", method=method, host=host, **flags)
        assert h["X-WB-Action"] == action and h["X-Content-Type-Options"] == "nosniff", h
        assert ("Content-Security-Policy" in h) == (action == "static")
        assert ("Strict-Transport-Security" in h) == bool(flags.get("TLS", 1))

    call(404, "/" + "a" * 8191)
    for bad in (b"0:", b"12289:", b"1:x.", b"2:x", b"0" + frame(), frame(CONTENT_LENGTH=1),
                frame("/" + "a" * 8192), frame(host="a" * 256), frame(method="G" * 33),
                frame("/x\r\n"), frame().replace(b"baifai", b"\xffaifai"), frame(validator="\n"), frame(channel="unknown"),
                frame(channel="app", host=BOOK), frame(channel="edge", TLS=2),
                frame("/?q=1", channel="asset"), frame(EXTRA=1), frame("/\0TARGET\0/")):
        call(400, raw=bad)
    check_file("index.html")
    print("Validated redirects, cache, representations, isolation, edge policy and malformed frames.")


def main(exe, bundle):
    command = shlex.split(os.environ.get("BEACON_RUNNER", "")) + [str(exe.resolve()), str(bundle.resolve())]
    driver = command[:-1]
    subprocess.run(driver + ["--self-test"], timeout=TIMEOUT, check=True)
    only = subprocess.run(driver + ["--embedded", "--stdio"], input=frame(), stdout=subprocess.PIPE,
                          timeout=TIMEOUT, check=True)
    assert parse(only.stdout, 200)[1] == (bundle / "site/index.html").read_bytes()
    result = subprocess.run(command + ["--stdio"], input=frame(), stdout=subprocess.PIPE,
                            timeout=TIMEOUT, check=True)
    assert parse(result.stdout, 200)[1] == (bundle / "site/index.html").read_bytes()
    with tempfile.TemporaryDirectory(prefix="wb-") as tmp:
        sock = Path(tmp) / "s"
        copy = Path(tmp) / "bundle"
        shutil.copytree(bundle, copy)
        def rejected():
            rc = subprocess.run(driver + [str(copy), str(sock)], timeout=TIMEOUT).returncode
            assert rc == 1 and not sock.exists(), rc
        for name in ["manifest.json", "server.bf", "site/index.html"]:
            path = copy / name
            original = path.read_bytes()
            path.write_bytes(bytes([original[0] ^ 1]) + original[1:])
            rejected()
            path.write_bytes(original)
        (copy / "site").rename(copy / "actual")
        (copy / "site").symlink_to("actual", target_is_directory=True)
        rejected()
        print("Self-test, embedded-only serving, altered releases and symlink rejection passed.")
        proc = subprocess.Popen(command + [str(sock)], stdin=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + TIMEOUT
            while not sock.is_socket():
                if proc.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError(f"Beacon startup failed or timed out, exit {proc.returncode}")
                time.sleep(.025)
            exercise(sock, bundle)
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
    print("Beacon stdio and Unix socket process checks passed.")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        sys.exit("Run python3 probe.py EXE BUNDLE with assertions enabled")
    main(Path(sys.argv[1]), Path(sys.argv[2]))
