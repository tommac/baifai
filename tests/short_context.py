"""Standalone part --complete, including pins, cycles and explicit size refusals."""
import hashlib
import subprocess
import tempfile
from pathlib import Path


def check(command):
    command = Path(command).resolve()
    with tempfile.TemporaryDirectory(prefix="context-") as d:
        src = Path(d) / "src.b"
        selected = Path(d) / "selected.b"

        def call(*args, code=0, stdin=b""):
            r = subprocess.run([command, *args], cwd=d, input=stdin, capture_output=True, timeout=20,
                               env={"HOME": d, "PATH": "", "LC_ALL": "C"})
            if r.returncode != code or (r.stdout if code else r.stderr):
                raise SystemExit(f"short context {args}: {r.returncode} {r.stdout[:200]!r} {r.stderr[:200]!r}")
            return r.stderr if code else r.stdout

        def require(condition, detail):
            if not condition:
                raise SystemExit(f"short context: {detail!r}")

        def run(view, expr, expected):
            selected.write_bytes(view + b"\nshow " + expr.encode() + b"\n")
            require(call(selected) == expected.encode() + b"\n", (expr, view[:160]))

        # A dependency beyond the standard view's budget. The graph has a
        # diamond, a cycle, a joint binding and two names of the same function.
        text = ('left = right = 4\n'
                'leaf(n) = right + n\n'
                'alias = leaf\n'
                'odd(n) = alias(1) if n == 0 else even(n-1)\n'
                'even(n) = leaf(0) if n == 0 else odd(n-1)\n'
                'unused(n) = n + 7\n'
                'step(n)\n'
                '  text = "' + ('é' * 2000) + '"\n'
                '  even(n)\n'
                'entry(n) = step(n)\n'
                'caller(n) = entry(n)\n')
        src.write_text(text)
        digest = hashlib.sha256(src.read_bytes()).hexdigest()
        header = f"# baifai {digest}\n".encode()
        ordinary = call("part", src, "entry")
        require(ordinary.startswith(header) and b"# and those " in ordinary, ordinary[-100:])
        args = ("part", src, "entry", "--complete")
        view = call(*args)
        require(view.startswith(header + b"# complete names\n")
                and b"# and those " not in view and b"# used by " not in view
                and b"caller(n)" not in view and b"unused(n)" not in view
                and view.count(b"leaf(n) =") == 1 and b"left = right = 4" in view, view[-160:])
        require(view == call("part", src, "odd", "entry", "entry", "--complete"), "unstable source order")
        run(view, "entry(3)", "5")
        require(call("part", src, "entry") == ordinary, "changed concise view")
        limited = call(*args, "--limit", str(len(view) - 1), code=3)
        retry = f"--limit {len(view)} --source {digest}".encode()
        require(limited.startswith(header + b"# incomplete names omitted left right leaf alias odd even step entry\n")
                and limited.endswith(b"# retry " + retry + b"\n"), limited)
        require(call(*args, *retry.decode().split()) == view, "wrong size or repeat")
        require(b"gone" in call("part", src, "entry", "gone", "--complete", code=1), "unknown name")
        for flags in [("--limit", "-1"), ("--limit", "x"), ("--limit",), ("--source",), ("--extra",)]:
            call(*args, *flags, code=2)
        call("part", src, "--complete", code=2)
        src.write_text(text.replace("right = 4", "right = 7"))
        changed = src.read_bytes()
        require(b"stale" in call(*args, *retry.decode().split(), code=1), "stale continuation")
        require(b"stale" in call("put", src, stdin=header + b"entry(n) = step(n) + 1\n", code=1),
                "stale edit")
        require(src.read_bytes() == changed, "stale view changed source")

        src.write_text("offset = 3\nclass K:\n    def __init__(self, n):\n        self.n = n + offset\n"
                       "    def get(self):\n        return self.n\nextra(n) = n\n")
        methods = call("part", src, "K.get", "--complete")
        require(b"__init__" in methods and b"extra(n)" not in methods, methods)
        run(methods, "K(4).get()", "7")
        src.write_text("values = []\nvalues.append(9)\nget() = values[0]\nextra(n) = n\n")
        whole = call("part", src, "get", "--complete")
        require(b"# complete file\n" in whole and whole.endswith(src.read_bytes()), whole)
        run(whole, "get()", "9")

        for initializer in ("x = alias.append(2)", "if True: x = alias.append(2)",
                            "def mutate(a):\n    a.append(2)\nx = mutate(alias)"):
            src.write_text(f"values = []\nalias = values\n{initializer}\nsize() = len(values)\nextra(n) = n\n")
            effects = call("part", src, "size", "--complete")
            require(initializer.encode() in effects, effects)
            run(effects, "size()", "1")


if __name__ == "__main__":
    import sys
    check(sys.argv[1])
