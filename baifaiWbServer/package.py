"""Build an immutable content bundle from checked public assets and a guest build."""
import argparse
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "target"
FEATURES = TARGET / "standalone"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def package(source, out):
    report = json.loads((FEATURES / "report.json").read_bytes())
    pins = json.loads((ROOT/"native/standalone/beacon.json").read_bytes())
    image = (FEATURES/"server.bf").read_bytes()
    if (report["binary_sha256"] != sha(image) or sha(image) != pins["certified_sha256"]
            or report["source_sha256"] != sha((ROOT/"baifaiWbServer/server.bfc").read_bytes())
            or report["vm_sha256"] != sha((FEATURES/"rebuilt.bf").read_bytes())
            or report["compiler_sha256"] != sha((FEATURES/"compiler.bf").read_bytes())
            or report["program"] != pins["program"] or report["prior_certificates"] != 11
            or len(report["tests"]) != 8 or not all(row[1] is True for row in report["tests"])):
        raise ValueError("stale standalone guest build, run make wbserver")
    if source.is_symlink() or not source.is_dir() or out.exists() or source.resolve() in out.resolve().parents:
        raise ValueError("use a public directory and a separate, new bundle directory")
    files = {}
    size = 0
    for path in sorted(source.rglob("*")):
        key = path.relative_to(source).as_posix()
        if path.is_symlink() or not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*(/[a-zA-Z0-9_-][a-zA-Z0-9_.-]*)*", key):
            raise ValueError(key)
        if path.is_dir():
            continue
        if not path.is_file() or len(key) > 1024 or len(files) >= 4096:
            raise ValueError(key)
        size += path.stat().st_size
        if size > 32 * 1024 * 1024:
            raise ValueError("site exceeds the in-memory limit")
        files[key] = path.read_bytes()
    if not {"index.html", "404.html"} <= files.keys():
        raise ValueError("missing homepage or error page")
    manifest = dict(program=sha(image), files={key: sha(data) for key, data in files.items()})
    out.mkdir(parents=True)
    for key, data in files.items():
        path = out/"site"/key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    (out/"server.bf").write_bytes(image)
    (out/"manifest.json").write_text(json.dumps(manifest, sort_keys=True) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    package(args.site, args.output)
