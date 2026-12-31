"""Exercise only the packaged Linux executable inside a fresh container per invocation.

python3 -B tests/offline.py target/download/baifai-Linux-x86_64.tar.gz target/cli/baifai
Run after download.py. The host builds a local scratch image from bytes, without a pull.
The guest gets only the command, public examples and normal container pseudo-filesystems.
It cannot see the checkout, Python, Rust, the host network or another run's writes.
This checks the sample, not a fresh agent's performance or a proof.
"""
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import uuid

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs/GUIDE.md"
EXPECTED = "49\n1 of 1 tests pass\n"


def need(ok, message):
    if not ok:
        raise SystemExit(f"offline.py: {message}")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def cases(guide):
    sections = re.findall(r"^## [^\n]*short form[^\n]*\n.*?(?=^## |\Z)", guide, re.I | re.M | re.S)
    need(len(sections) == 1, "expected exactly one short section")
    blocks = re.findall(r"^```b\n(.*?)^```$", sections[0], re.M | re.S)
    need(len(blocks) == 1 and blocks[0].count("== 49") == 1, "missing square example")
    square = blocks[0].encode()
    divide = b"f(x) = 1 // x\n? f(1) == 1\n"
    return sections[0], {
        "square.b": square,
        "wrong.b": square.replace(b"== 49", b"== 48"),
        "display.b": divide + b"show f(0)\n",
        "required.b": divide + b"? f(0) == 0\n",
    }


def payload(archive, command):
    expected = command.read_bytes()
    guide = GUIDE.read_bytes()
    raw = archive.read_bytes()
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as package:
        for path, content in (("baifai/bin/baifai", expected), ("baifai/GUIDE.md", guide)):
            found = [m for m in package if m.name == path]
            need(len(found) == 1 and found[0].isfile(), f"expected one regular {path}")
            need(package.extractfile(found[0]).read() == content, f"{path} differs from the build")
    need(expected.startswith(b"\x7fELF"), "expected an ELF executable")
    section, inputs = cases(guide.decode())
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as root:
        for name, content in {"baifai": expected, **inputs}.items():
            entry = tarfile.TarInfo(name)
            entry.mode = 0o555 if name == "baifai" else 0o444
            entry.size = len(content)
            root.addfile(entry, io.BytesIO(content))
    print(f"archive={digest(raw)} command={digest(expected)} guide={digest(guide)}")
    return buf.getvalue(), section, inputs


def check(run, section, inputs):
    need(run(["guide", "short"], 0) == section, "guide short differs from this source")
    need(run(["square.b"], 0) == EXPECTED, "wrong interpreted answer")

    def typed(name, good, count):
        data = json.loads(run(["check", name, "--json"], 0 if good else 1))
        need(data.get("source_sha256") == digest(inputs[name]), data)
        need(data.get("mode") == "typed" and data.get("success") is good, data)
        need(data.get("status") == ("complete" if good else "failed"), data)
        need(data.get("written") == {"status": "passed" if good else "failed", "assertions": count}, data)
        if good:
            need(data["exploration"]["status"] == "complete" and
                 re.fullmatch("[0-9a-f]{64}", data["artifact_sha256"]), data)
        else:
            need(data["artifact_sha256"] == "" and data["exploration"]["status"] == "not_run" and
                 "E_SHORT_TEST" in {d["code"] for d in data["diagnostics"]}, data)
        return data

    first = typed("square.b", True, 1)
    need(first["output"] == EXPECTED, first)
    typed("wrong.b", False, 1)
    shown = typed("display.b", True, 1)
    need("division by zero" in shown["output"] and "1 of 1 tests pass" in shown["output"], shown)
    trapped = typed("required.b", False, 2)
    need("division by zero" in trapped["output"], trapped)
    need(typed("square.b", True, 1) == first, "different receipt after restart")


def main(archive, command):
    data, section, inputs = payload(archive, command)
    image = subprocess.check_output(["docker", "import", "-"], input=data, timeout=60).decode().strip()
    need(re.fullmatch("sha256:[0-9a-f]{64}", image), "no local image id")
    try:
        def run(args, code):
            name = "baifai-offline-" + uuid.uuid4().hex
            invocation = [
                "docker", "run", "--rm", "--name", name, "--pull=never", "--network=none",
                "--read-only", "--cap-drop=ALL",
                "--security-opt=no-new-privileges", "--user=65534:65534", "--env=PATH=", "--env=HOME=/",
                "--env=LC_ALL=C", image, "/baifai", *args,
            ]
            try:
                result = subprocess.run(invocation, capture_output=True, timeout=60)
            except subprocess.TimeoutExpired:
                subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=30)
                raise
            need(result.returncode == code and not result.stderr, result)
            print(*args, f"exit={code} stdout={digest(result.stdout)}")
            return result.stdout.decode()

        check(run, section, inputs)
        print("Isolated Linux package passed the example, two refusals and a fresh restart.")
    finally:
        subprocess.run(["docker", "image", "rm", image], check=sys.exc_info()[0] is None, timeout=30)


if __name__ == "__main__":
    main(*(Path(s) for s in sys.argv[1:]))
