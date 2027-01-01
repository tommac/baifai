"""Exercise the short form in a single executable, with no helpers in its path."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import short_arguments
import short_capture
import short_context
import short_initializers
import short_once
import short_order
import short_match
import short_typed

HERE = Path(__file__).resolve().parents[1] / "bench/complex/short/tests"


def edits(command):
    """A declaration cannot take another binding or a neighboring test with it."""
    refused = (
        ("x = y = 1\nshow y", "x", "x = 2"),
        ("x, y = 1, 2\nshow y", "x", "x = 2"),
        ("x = 1; y = 2\nshow y", "x", "x = 2"),
        ("x = 1; assert x > 0", "x", "x = 2"),
        ("x = 1; print(x)", "x", "x = 2"),
        ("x = 1\nx = x + 1", "x", "x = 2"),
        ("x = y = 1\nf() = y\ny = 2", "x", "x = 3"),
        ("class K:\n    x = y = 1", "K.x", "class K:\n    x = 2"),
        ("class K:\n    x = 1; assert x", "K.x", "class K:\n    x = 2"),
        ("x = 1", "x", "x = 2; print(99)"),
        ("x = 1", "x", "x = 2; assert False"),
        ("x = 1", "x", "raise ValueError()"),
        ("x = 1", "x", "x = 2\nassert False"),
        ("x = 1", "x", "x = 2\n? False"),
        ("x = 1", "x", "class K:\n    raise ValueError()"),
    )
    allowed = (
        ("x = y = 1\n? y == 2", "x", "x = y = 2", "x = y = 2\n? y == 2"),
        ("x, y = 1, 2\n? y == 3", "y", "x, y = 1, 3", "x, y = 1, 3\n? y == 3"),
        ("x = 1; assert x\nf(t) = t\n? f(2) == 3", "f", "f(t) = t + 1",
         "x = 1; assert x\nf(t) = t + 1\n? f(2) == 3"),
        ("class K:\n    x = 1\n    y = 2\n? K.x + K.y == 5", "K.x", "class K:\n    x = 3",
         "class K:\n    x = 3\n    y = 2\n? K.x + K.y == 5"),
        ("def f(x):\n    return x\n? f(2) == 3", "f", "def f(x):\n    assert x\n    return x + 1",
         "def f(x):\n    assert x\n    return x + 1\n? f(2) == 3"),
    )
    with tempfile.TemporaryDirectory(prefix="edits-") as td:
        p = Path(td) / "change.b"
        env = {"HOME": td, "PATH": "", "LC_ALL": "C"}
        for src, name, patch, *expected in (*refused, *allowed):
            before = (src + "\n").encode()
            p.write_bytes(before)
            view = subprocess.check_output([command, "part", p, name], cwd=td, env=env, timeout=20)
            change = view.splitlines()[0] + b"\n" + patch.encode() + b"\n"
            result = subprocess.run([command, "put", p], input=change, capture_output=True, cwd=td, env=env, timeout=20)
            after = (expected[0] + "\n").encode() if expected else before
            if result.returncode != int(not expected) or p.read_bytes() != after:
                raise SystemExit(f"edit {src!r} with {patch!r}: {result!r}, wrote {p.read_bytes()!r}")
            if expected:
                subprocess.run([command, p], cwd=td, env=env, check=True, capture_output=True, timeout=20)


def check(command, reference=None):
    command = Path(command).resolve()
    short_typed.check(command)
    short_arguments.check(command)
    short_capture.check(command)
    short_context.check(command)
    short_initializers.check(command)
    short_order.check(command)
    short_order.check_consumers(command)
    short_match.check(command)
    short_once.check(command)
    edits(command)
    if reference:
        reference = Path(reference).resolve()
    files = sorted(HERE.glob("*.b")) + sorted((HERE / "free").glob("*.b"))
    known = {}
    for row in (HERE / "free/differs.txt").read_text().splitlines():
        fields = row.split(" => ")[0].split()
        if fields:
            known[HERE / (fields[0] + ".b")] = set(fields[1:])
    if not files or not all(p.is_file() for p in known):
        raise SystemExit("short form: missing test programs")

    def one(path):
        with tempfile.TemporaryDirectory(prefix="short-") as td:
            place = Path(td)
            home = place / "home"
            home.mkdir()
            name = "é example.b"
            data = path.read_bytes()
            (place / name).write_bytes(data)

            def run(*args):
                done = subprocess.run([*args, name], cwd=td, stdin=subprocess.DEVNULL, capture_output=True,
                                      env={"HOME": str(home), "PATH": "", "LC_ALL": "C"}, timeout=120)
                return done.returncode, done.stdout, done.stderr

            result = code, out, err = run(command)
            if (place / name).read_bytes() != data or list(home.iterdir()) or set(os.listdir(td)) != {"home", name}:
                raise SystemExit(f"{path.name}: executing the examples changed files")
            if reference and result != run(reference, "first"):
                raise SystemExit(f"{path.name}: output or exit status differs from the short interpreter")
            wanted = known.get(path, set())
            lines = out.decode().splitlines()
            actual = re.findall(r"^line (\d+): ", out.decode(), re.M)
            tail = re.fullmatch(r"(\d+) of (\d+) tests pass", lines[-1]) if lines else None
            if (err or code != int(bool(wanted)) or set(actual) != wanted or not tail
                    or int(tail[2]) == 0 or int(tail[2]) - int(tail[1]) != len(wanted)):
                raise SystemExit(f"{path.name}: unexpected test report, exit {code}: {(out + err)[-320:]!r}")
            return int(tail[2])

    with ThreadPoolExecutor(3) as pool:
        count = sum(pool.map(one, files))
    print(f"Standalone short form: {len(files)} files, {count} checks, {sum(map(len, known.values()))} known differences")


if __name__ == "__main__":
    check(*sys.argv[1:])
