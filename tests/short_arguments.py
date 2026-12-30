"""One parameter gets one value. Repeated names in other scopes are independent."""
import json
from pathlib import Path
import subprocess
import tempfile


def check(command):
    exe = Path(command).resolve()
    with tempfile.TemporaryDirectory(prefix="keywords-") as td:
        src = Path(td) / "fn.b"
        out = Path(td) / "fn.bf"

        def call(source, typed, code):
            src.write_text(source + "\n")
            argv = ["compile", src, out, "--json"] if typed else [src]
            res = subprocess.run([exe, *argv], cwd=td, capture_output=True, timeout=30,
                                 env={"LC_ALL": "C", "HOME": td, "PATH": ""})
            if res.returncode != code or res.stderr or out.exists() != (typed and not code):
                raise AssertionError((source, res))
            if not typed:
                return res.stdout.decode()
            report = json.loads(res.stdout)
            if report["success"] != (code == 0) or bool(report["artifact_sha256"]) != (code == 0):
                raise AssertionError((source, report))
            if code:
                return report["diagnostics"][0]["message"]
            out.unlink()
            return report["output"]

        def refuse(program, message, modes=(False, True)):
            for typed in modes:
                actual = call(program, typed, 1)
                if message not in actual:
                    raise AssertionError((typed, program, actual, message))

        # The old compiler and interpreter both accepted the last duplicate.
        # Keep the old answer as a passing assertion so a failed test cannot mask that bug.
        refuse("f(x) = x\n? f(x=2 x=1) == 1", "duplicate named argument 'x'")
        refuse("def f(x):\n    return x\n? f(x=2, x=1) == 1", "duplicate named argument 'x'")
        refuse("f(match match)\n  return match\n? f(2 1) == 1", "duplicate parameter 'match'")
        refuse("f(a a=2) = a\n? f(1) == 2", "duplicate parameter 'a'")
        refuse("rec A x y\n? A(x=0 y=1 x=3).x == 3", "duplicate named argument 'x'")
        refuse("? sorted([1 3] reverse=true reverse=false) == [1 3]", "duplicate named argument 'reverse'")
        refuse("f(a b=2) = 10*a + b\n? f(1 a=3) == 12", "multiple values for argument 'a'")
        refuse("f(x y) = x + y\n? f(y=1) == 1", "takes 2 values", (True,))
        refuse("f(x) = x\n? f(z=1) == 1", "has no parameter 'z'", (True,))
        for params in ("a, *, a=2", "a, /, a=2", "a, *a", "a, **a"):
            refuse(f"def f({params}):\n    return a\n? f(1) == 2", "duplicate parameter 'a'", (False,))

        # Reversed keywords assign in parameter order, but each pop runs once in
        # source order. The omitted default and nested call are unrelated bindings.
        valid = """f(a b=2) = 10*a + b
g(xs) = f(b=xs.pop() a=xs.pop())
same(same) = same
? g([1 2]) == 12
? f(b=3 a=7) == 73
? f(7 b=3) == 73
? f(a=f(a=1) b=4) == 124
? same(42) == 42"""
        for typed in (False, True):
            actual = call(valid, typed, 0)
            if "5 of 5 tests pass" not in actual:
                raise AssertionError((typed, actual))
        # A positional-only parameter does not consume a keyword of the same spelling.
        call('def f(a, /, **kw):\n    return a + kw["a"]\n? f(1, a=3) == 4', False, 0)

        # CPython 3.13 traces captured independently. Explicit keyword groups
        # finish before merging, a failed merge stops the next group, and the
        # mapping getter is not called for a key that already has a value.
        unpack = """
from functools import partial
trace = []
def mark(n):
    trace.append(n)
    return n
def target(**values):
    trace.append(99)
    return sum(values.values())
def probe(n):
    try:
        if n == 1:
            return target(x=mark(1), **{"x": mark(2)}, z=mark(3))
        if n == 2:
            return target(**{"x": mark(1)}, x=mark(2), y=mark(3))
        if n == 3:
            return target(**{"x": mark(1)}, **{"x": mark(2)}, **{"y": mark(3)})
        if n == 4:
            return target(**{"": mark(1)}, **{"": mark(2)})
        if n == 5:
            return target(**{"x": mark(1)}, y=mark(2), **{"z": mark(3)})
        if n == 6:
            return target(x=mark(1), **{"x": mark(2), "y": mark(3)})
        if n == 7:
            return target(**{"x": mark(1)}, x=mark(2), **{"y": mark(3)})
    except TypeError:
        return -1
for i in range(1, 8):
    trace.clear()
    print(probe(i), trace)
p = partial(target, x=1)
print(p(x=6))
trace = []
class Input:
    def keys(self):
        return ["a", "x", "b"]
    def __getitem__(self, key):
        trace.append(key)
        return 9
def f(**kw):
    trace.append("ran")
try:
    f(x=1, **Input())
except TypeError:
    pass
print(trace)
trace.clear()
class Repeat(Input):
    def keys(self):
        return ["a", "a"]
try:
    f(**Repeat())
except TypeError:
    pass
print(trace)
print({**{"x": 1}, **{"x": 2}}["x"])
"""
        expected = """-1 [1, 2]
-1 [1, 2, 3]
-1 [1, 2]
-1 [1, 2]
6 [1, 2, 3, 99]
-1 [1, 2, 3]
-1 [1, 2]
6
['a']
['a']
2
"""
        actual = call(unpack, False, 0)
        if actual != expected:
            raise AssertionError((actual, expected))
