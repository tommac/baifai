"""Exercise the real guest and adapter on a private socket with no TCP listener."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import socket
import subprocess
import tempfile
import time

from package import TARGET, package

ADAPTER = TARGET/"release/examples/wbserver"


def check(root):
    src, bundle, sock = root/"static", root/"bundle", str(root/"w.sock")
    (src/"docs").mkdir(parents=True)
    (src/"index.html").write_bytes(b"hello")
    (src/"docs/index.html").write_bytes(b"docs")
    (src/"404.html").write_bytes(b"missing")
    package(src, bundle)
    args = [ADAPTER, bundle, sock]

    def request(uri="/", method="GET", host="baifai.dev", channel="site", validator=""):
        fields = ["CONTENT_LENGTH","0","SCGI","1","CHANNEL",channel,"HOST",host,
                  "METHOD",method,"TARGET",uri]
        if channel=="site":
            fields.extend(["VALIDATOR", validator])
        fields.append("")
        data = "\0".join(fields).encode()
        with socket.socket(socket.AF_UNIX) as conn:
            conn.settimeout(4)
            conn.connect(sock)
            conn.sendall(str(len(data)).encode() + b":" + data + b",")
            headers, body = conn.makefile("rb").read().split(b"\r\n\r\n",1)
            return int(headers.split()[1]), headers, body

    proc = subprocess.Popen(args)
    try:
        for _ in range(100):
            if proc.poll() is not None:
                raise RuntimeError("adapter startup")
            if Path(sock).exists():
                break
            time.sleep(.02)
        _, headers, page = request("/?x=y")
        assert page == b"hello"
        etag = headers.split(b"ETag: ")[1].decode()
        for value in [etag, "W/"+etag, '"old", '+etag, "*"]:
            code, _, page = request(validator=value)
            assert code == 304 and not page
        assert request(validator='"stale"')[0] == 200
        assert request("/missing", validator="*")[0] == 404
        code, headers, body = request("/docs/", "HEAD")
        assert code == 200 and b"Content-Length: 4" in headers and body == b""
        code, headers, _ = request("/docs?q=1")
        assert code == 301 and b"Location: /docs/?q=1" in headers
        for path in ("/404.html", "/hidden", "/.private", "/path/../", "/%2f", "/docs//"):
            code, _, body = request(path)
            assert code == 404 and body == b"missing", path
        assert request("/", "POST")[0] == 405
        assert request("/", host="booksetter.com")[0] == 403
        assert request("/", host="baifai.dev.example")[0] == 403
        assert request("-", "POST", "booksetter.com", "app")[0] == 204
        assert request("-", "CONNECT", "booksetter.com", "app")[0] == 403
        assert request("/", "GET", "booksetter.com", "app")[0] == 400
        assert request("/docs?x=1\r\n")[0] == 400
        with ThreadPoolExecutor(max_workers=8) as pool:
            assert all(r[2] == b"docs" for r in pool.map(request, ["/docs/"]*128))
    finally:
        proc.terminate()
        proc.wait(timeout=5)
    Path(sock).unlink(missing_ok=True)
    for file in (bundle/"site/index.html", bundle/"server.bf"):
        data = file.read_bytes()
        file.write_bytes(data + b"x")
        result = subprocess.run(args, capture_output=True, timeout=4)
        assert result.returncode != 0 and not Path(sock).exists()
        file.write_bytes(data)
    print("Guest routing, SCGI, HEAD, redirects, isolation, concurrency and tamper checks passed.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="wb-") as tmp:
        check(Path(tmp))
