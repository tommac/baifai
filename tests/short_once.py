"""A value is worked out once and in Python's order, `is` asks for identity, and a wrong pattern is said to be wrong.

Each program stands with a right and a wrong assertion. The wrong one has to fail in every mode, whatever the
types can do. The right one has to pass, or, where that is written here, the types may refuse the program.
"""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import tempfile

TAKE = "def take(xs):\n    xs.append(len(xs))\n    return len(xs)\n"
STEP = "def add(x, acc=[]):\n    acc.append(x)\n    return acc\n"
PATTERN = """import re
def say(p):
    try:
        re.USE
        return "ok"
    except re.error as e:
        return type(e).__name__ + ": " + str(e)
"""
# label, program, call, right, wrong, what the message says if types refuse the program ("": they must not)
CASES = [
    # The middle of a chain is asked once, and what stands behind it only if it is needed.
    ("middle", "def f():\n    xs = [9, 3]\n    ok = 0 < xs.pop() < 5\n    return (ok, xs)", "f()", "== (True, [9])", "== (False, [])", ""),
    ("middle in if", "def f():\n    xs = [9, 3, 4]\n    if 0 < xs.pop() < 5 < 7:\n        return xs\n    return []", "f()", "== [9, 3]", "== [9]", ""),
    ("middle in while", "def f():\n    xs = [9, 3, 4]\n    n = 0\n    while 0 < xs.pop() < 5:\n        n += 1\n    return (n, xs)",
     "f()", "== (2, [])", "== (1, [])", ""),
    ("stops early", "def f():\n    xs = [9, 3, 4]\n    ok = 7 < xs.pop() < xs.pop()\n    return (ok, xs)", "f()", "== (False, [9, 3])", "== (False, [9])", ""),
    ("two middles", "def f():\n    xs = [9, 3, 4]\n    ok = 1 < xs.pop() < xs.pop() < 5\n    return (ok, xs)", "f()", "== (False, [9])", "== (False, [])", ""),
    ("middle by a function", TAKE + "def f():\n    xs = [1]\n    ok = 1 < take(xs) < 5\n    return (ok, xs)", "f()", "== (True, [1, 1])", "== (True, [1, 1, 2])", ""),
    ("function further down", "def f():\n    xs = [1]\n    ok = 1 < take(xs) < 5\n    return (ok, xs)\n" + TAKE, "f()", "== (True, [1, 1])", "== (True, [1, 1, 2])", ""),
    ("middle in a lambda", "def f():\n    xs = [9, 3]\n    g = lambda: 0 < xs.pop() < 5\n    a = g()\n    return (a, xs)", "f()", "== (True, [9])", "== (False, [])", ""),
    # Every comparison can stand in a chain.
    ("> is", "def f(a, b):\n    return a > b is None", "f(5, 3)", "== False", "== True", ""),
    ("not in ==", "def f(a):\n    return a not in [2] == [2]", "f(1)", "== True", "== False", ""),
    ("in not in", "def f(a):\n    return a in [1] not in [[2]]", "f(1)", "== True", "== False", ""),
    ("< not in", "def f(a, b):\n    return a < b not in [7]", "f(1, 2)", "== True", "== False", ""),
    ("is not <", "def f(a, b):\n    return a is not b < 5", "f(3, 4)", "== True", "== False", ""),
    # The value of `or` and `and` is that of a side, also if the second one takes something out.
    ("or", "def f(a):\n    xs = [1, 2]\n    y = a or xs.pop()\n    return (y, xs)", "f(5)", "== (5, [1, 2])", "== (1, [1, 2])", ""),
    ("or text", "def f(a):\n    xs = ['b']\n    return a or xs.pop()", "f('c')", "== 'c'", "== True", ""),
    ("and", "def f(a):\n    xs = [1, 2]\n    y = a and xs.pop()\n    return (y, xs)", "f(5)", "== (2, [1])", "== (1, [1])", ""),
    # What stands in front fails first.
    ("division first", "def f(z):\n    xs = []\n    return 1 // z + xs.pop()", "f(0)", 'fails "division by zero"', 'fails "the last of nothing"', ""),
    ("place first", "def f(ys):\n    xs = []\n    return ys[3] + xs.pop()", "f([1])", 'fails "no place 3"', 'fails "the last of nothing"', ""),
    ("argument first", "def g(a, b):\n    return a + b\ndef f(z):\n    xs = []\n    return g(a=1 // z, b=xs.pop())", "f(0)", 'fails "division by zero"',
     'fails "the last of nothing"', ""),
    ("changed place first", "def f(z):\n    a = [1]\n    xs = []\n    a[z] += xs.pop()\n    return a", "f(5)", 'fails "no place 5"', 'fails "the last of nothing"', ""),
    ("place by what is taken", "def f(xs):\n    r = [0, 0]\n    r[xs.pop()] += xs.pop()\n    return (r, xs)", "f([7, 5, 1])", "== ([0, 5], [7])", "== ([0, 1], [7])", ""),
    ("arguments by name", "def g(a, b):\n    return (a, b)\ndef f():\n    xs = [1, 2]\n    return g(b=xs.pop(), a=len(xs))", "f()", "== (1, 2)", "== (2, 2)", ""),
    # `is` asks whether two values are one and the same.
    ("1 is True", "def f(a):\n    return a is True", "f(1)", "== False", "== True", "`is` asks"),
    ("0 is not False", "def f(a):\n    return a is not False", "f(0)", "== True", "== False", "`is` asks"),
    ("1 is b", "def f(a, b):\n    return a is b", "f(1, True)", "== False", "== True", "`is` asks"),
    ("== 1 is True", "def f(a):\n    return a == 1 is True", "f(1)", "== False", "== True", "`is` asks"),
    ("equal lists", "def f():\n    a = [1]\n    b = [1]\n    return a is b", "f()", "== False", "== True", "`is` asks"),
    ("one list", "def f():\n    a = [1]\n    b = a\n    return a is not b", "f()", "== False", "== True", "`is` asks"),
    ("equal maps", "def f():\n    return {} is {}", "f()", "== False", "== True", "`is` asks"),
    ("list and parameter", "def f(a, b):\n    return a is b", "f([1], [1])", "== False", "== True", "`is` asks"),
    ("is True", "def f(a, b):\n    return (a < b) is True", "f(1, 2)", "== True", "== False", ""),
    ("is None", "def f(a=None):\n    return a is None", "f([1])", "== False", "== True", ""),
    # A default value is made once, where the function is defined.
    ("shared default", STEP + "def f():\n    add(1)\n    return add(2)", "f()", "== [1, 2]", "== [2]", "default value"),
    ("returned default", "def g(ys=[1]):\n    return ys\ndef f():\n    a = g()\n    a.append(2)\n    return g()", "f()", "== [1, 2]", "== [1]", "default value"),
    ("default under a second name", "def f(x, acc=[]):\n    b = acc\n    b.append(x)\n    return len(acc)\na = f(1)", "f(1)", "== 2", "== 1", "default value"),
    ("default in a tuple", "def f(x, acc=[]):\n    t = (acc, x)\n    t[0].append(x)\n    return len(acc)\na = f(1)", "f(1)", "== 2", "== 1", "default value"),
    ("default by or", "def f(x, acc=[1]):\n    b = acc or [7]\n    b.append(x)\n    return len(acc)\na = f(1)", "f(1)", "== 3", "== 2", "default value"),
    ("default handed on", "def f(x, acc=[]):\n    return g(x, acc)\ndef g(x, m):\n    return h(m, x)\ndef h(m, x):\n    m.append(x)\n    return len(m)\na = f(1)",
     "f(1)", "== 2", "== 1", "default value"),
    ("default of a function inside", "def f(x, acc=[]):\n    def g():\n        acc.append(x)\n        return len(acc)\n    return g()\na = f(1)", "f(1)", "== 2", "== 1", "default value"),
    ("default changed in part", "def f(x, acc=[1, 2]):\n    acc[1:] = acc + [x]\n    return len(acc)\na = f(1)", "f(1)", "== 6", "== 4", "default value"),
    ("default under a method's name", "def append(m, x):\n    return len(m)\ndef f(x, acc=[]):\n    acc.append(x)\n    return append(acc, x)\na = f(1)", "f(1)", "== 2", "== 1", "default value"),
    # Who only reads a list or map can't tell whether it is shared.
    ("default that is read", "def f(x, ok=[1, 2], m={}, t=()):\n    n = len(t)\n    for a in ok:\n        n += a\n    return m.get(x, n) if x in ok else -n", "(f(1), f(3))", "== (3, -3)", "== (3, 3)", ""),
    ("default handed to readers", "def f(n, seen=[1]):\n    if n < 1 or n > 9:\n        return g(seen)\n    return f(n - 1, seen)\ndef g(s):\n    return len(s)", "f(3)", "== 1", "== 0", ""),
    ("default of then", "N = 1\ndef f(x=N):\n    return x\nN = 2", "f()", "== 1", "== 2", "default value"),
    ("default of a name inside", "def f(n):\n    def g(x=n):\n        return x\n    n = n + 1\n    return g()", "f(1)", "== 1", "== 2", "default value"),
    ("lambda with a default", "def f(n):\n    g = lambda x=n: x\n    n = n + 1\n    return g()", "f(1)", "== 1", "== 2", "unexpected ':'"),
    ("fixed default", "N = 4\ndef f(x=N, y=(N, -1), z='a'):\n    return (x, y, z)", "f()", "== (4, (4, -1), 'a')", "== (4, (4, 1), 'a')", ""),
    ("function as default", "def neg(x):\n    return -x\ndef f(xs, key=neg):\n    return sorted(xs, key=key)", "f([1, 2])", "== [2, 1]", "== [1, 2]", ""),
    ("made inside", "def f(x, acc=None):\n    if acc is None:\n        acc = []\n    acc.append(x)\n    return acc", "f(2)", "== [2]", "== [1, 2]", ""),
    # A backslash in front of a letter beyond a to z stands for that letter.
    ("escaped letter", "import re\ndef f(s):\n    return bool(re.fullmatch('[\\\\é]\\\\éa', s))", "f('ééa')", "== True", "== False", ""),
]
# A wrong pattern, and what CPython 3.14 says about it; "" for a right one.
WRONG = [
    ("(", "missing ), unterminated subpattern at position 0"), ("a(b(c)", "missing ), unterminated subpattern at position 1"), ("((", "missing ), unterminated subpattern at position 1"),
    (")", "unbalanced parenthesis at position 0"), ("a)b", "unbalanced parenthesis at position 1"), ("*", "nothing to repeat at position 0"), ("(+a)", "nothing to repeat at position 1"),
    ("a|*", "nothing to repeat at position 2"), ("^*", "nothing to repeat at position 1"), ("a**", "multiple repeat at position 2"), ("a{2}{3}", "multiple repeat at position 4"),
    ("[a", "unterminated character set at position 0"), ("x[]", "unterminated character set at position 1"), ("[z-a]", "bad character range z-a at position 1"),
    ("a{2,1}", "min repeat greater than max repeat at position 2"), ("\\y", "bad escape \\y at position 0"), ("[\\y]", "bad escape \\y at position 1"), ("a\\", "bad escape (end of pattern) at position 1"),
    ("(a)\\2", "invalid group reference 2 at position 4"), ("(?y)", "unknown extension ?y at position 1"), ("(?P<1>a)", "bad character in group name '1' at position 4"),
    ("(?P<n>a)(?P<n>b)", "redefinition of group name 'n' as group 2; was group 1 at position 12"), ("a\n(", "missing ), unterminated subpattern at position 2 (line 2, column 1)"),
    ("a+", ""), ("a{2", ""), ("a{,2}", ""), ("[]a]", ""), ("(?:a|b)*?", ""), ("(?P<n>a)b", ""), ("x{2}?", ""), ("{", ""), ("a{1,2}", ""), ("^$", ""), ("[^]]", ""),
]


def check(command):
    command = Path(command).resolve()

    def run(folder, *args):
        return subprocess.run([command, *args], cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              env={"HOME": str(folder), "PATH": "", "LC_ALL": "C"}, timeout=60)

    def judge(case):
        """Whether the types took the right assertion."""
        label, program, call, right, wrong, may_refuse = case
        with tempfile.TemporaryDirectory(prefix="once-") as d:
            f, image = Path(d, "case.b"), Path(d, "case.bf")
            f.write_text(f"{program}\n? {call} {right}\n")
            plain, typed = run(d, f.name), json.loads(run(d, "check", f.name, "--json").stdout)
            if plain.returncode or plain.stderr:
                raise AssertionError((label, right, plain))
            fault = (typed.get("diagnostics") or [{}])[0]
            if not typed["success"] and not (may_refuse and fault["code"] == "E_SHORT_LOWER" and may_refuse in fault["message"]):
                raise AssertionError((label, right, typed))
            f.write_text(f"{program}\n? {call} {wrong}\n")
            plain = run(d, f.name)
            if plain.returncode != 1 or "0 of 1 tests pass" not in plain.stdout:
                raise AssertionError((label, wrong, plain))
            for args in (("check", f.name), ("compile", f.name, image.name)):
                reply = json.loads(run(d, *args, "--json").stdout)
                if reply["success"] or image.exists() or reply["diagnostics"][0]["code"] not in ("E_SHORT_TEST", "E_SHORT_LOWER"):
                    raise AssertionError((label, wrong, args, reply))
            return typed["success"]

    def patterns(use):
        """Every pattern in one program, by `re.compile` or a function that takes the pattern itself."""
        with tempfile.TemporaryDirectory(prefix="once-") as d:
            f = Path(d, "case.b")
            for add in ("", "!"):
                tests = "".join(f"? say({p!r}) == {('PatternError: ' + said if said else 'ok') + add!r}\n" for p, said in WRONG)
                f.write_text(PATTERN.replace("USE", use) + tests)
                plain = run(d, f.name)
                passed = 0 if add else len(WRONG)
                if plain.returncode != int(bool(add)) or not plain.stdout.rstrip().endswith(f"{passed} of {len(WRONG)} tests pass"):
                    raise AssertionError((use, add, plain.stdout[-3000:], plain.stderr))

    def unknown():
        """A pattern that is right but can't be used here ends the program, whatever that catches."""
        with tempfile.TemporaryDirectory(prefix="once-") as d:
            f = Path(d, "case.b")
            for p in ("(?>a)b", "a++", "(?i:a)"):
                f.write_text(PATTERN.replace("USE", "compile(p)").replace("re.error", "Exception") + f"print(say({p!r}))\n")
                plain = run(d, f.name)
                if plain.returncode != 1 or "isn't here yet" not in plain.stdout + plain.stderr:
                    raise AssertionError((p, plain))

    with ThreadPoolExecutor(4) as pool:
        jobs = [pool.submit(unknown), *(pool.submit(patterns, use) for use in ("compile(p)", "search(p, 'a')", "sub(p, '', 'a')"))]
        typed = sum(pool.map(judge, CASES))
        for job in jobs:
            job.result()
    print(f"Short form, once and in order: {len(CASES)} pairs, {typed} with types, {len(WRONG)} patterns three ways")


if __name__ == "__main__":
    import sys
    check(sys.argv[1])
