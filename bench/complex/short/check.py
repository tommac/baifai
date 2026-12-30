"""Compile the short programs, run every documented call and compare the answer with the one Python gives.

  check.py [NAME ...]     BAIFAI, BAIFAI_COMPILER, NATIVE, NATIVE_RT and SHORT name the tools; see RESULTS-short.md

This is a test harness. The calls come from the `# >>>` lines of ../pairs/NAME.py. Only the colons of a Python dict
are changed in a call. Where Python raises an error, the short program has to return a failure.
"""
import concurrent.futures, os, re, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import pairs as p  # noqa: E402
os.environ.setdefault("BAIFAI", str(ROOT / "target/cli/baifai"))
os.environ.setdefault("SHORT", str(ROOT / "target/short/short"))
os.environ.setdefault("SHORT_LIB", str(ROOT / "toolchain/short_lib.bfc"))
for k, f in (("BAIFAI_COMPILER", "baifai/rebuilt.bf"), ("NATIVE", "dripstone/native"), ("NATIVE_RT", "dripstone/native_rt.bf")):
    os.environ.setdefault(k, str(ROOT / "target" / f))
from b import parts, tests, value  # noqa: E402
from more import MORE  # noqa: E402

# How Python writes the trees of a program: "Not" is the tuple ("not", a), "Two" is (operator, a, b).
TREES = {"boolean_logic": {"Constant": ("constant",), "Variable": ("variable",), "Not": ("not",), "Two": ()}}


def run(name, way="typed"):
    """The program's own tests, and the examples of the Python program and more calls against Python's answers."""
    source, g = p.python(name)
    calls = re.findall(r"^# >>> (.*)$", source, re.M) + MORE.get(name, [])
    short = [re.sub(r'\(\((".*?")\)\)', r"([\1])", c.replace("True", "true").replace("False", "false")) for c in calls]
    out = tests(HERE / f"{name}.b", short, way=way).split("\n")
    if re.fullmatch(r"\d+ of \d+ tests pass", out[-1]):
        out.pop()
    if len(out) < len(calls):
        return name, 0, len(calls), ["\n".join(out)[:600]]
    good, bad = 0, [l for l in out if l.startswith("line ")]
    for c, got in zip(calls, out[-len(calls):]):
        try:
            want = p.py(eval(c, g))
        except (ValueError, KeyError, IndexError, TypeError) as e:
            want = e
        fails = got.startswith("fails: ")
        if fails == isinstance(want, Exception) and (fails or value(got, TREES.get(name, {})) == want):
            good += 1
        else:
            bad.append(f"{c}\n      Python {str(want)[:200]}\n      short  {got[:200]}")
    return name, good, len(calls), bad


def own_tests():
    """The reference's program, whose calls in tests/guide_prints.txt give what stands there, and the programs in tests/, which carry their own tests."""
    page, guide = ("\n".join(re.findall(r"^```\n(.*?)^```$", (ROOT / "docs" / f).read_text(), re.M | re.S)) for f in ("SHORT.md", "SHORT_REFERENCE.md"))
    want = [l.split(" => ") for l in (HERE / "tests/guide_prints.txt").read_text().splitlines()]
    with tempfile.TemporaryDirectory() as d:
        Path(d, "guide.b").write_text(guide)
        with concurrent.futures.ThreadPoolExecutor(5) as pool:
            files = sorted((HERE / "tests").glob("*.b")) + sorted((HERE / "tests/free").glob("*.b"))
            found = list(pool.map(lambda f: tests(f, way="free" if f.parent.name == "free" else "typed"), files))
            got = tests(Path(d, "guide.b"), [c for c, _ in want], way="typed").split("\n")
    count = [re.search(r"(\d+) of (\d+) tests pass$", r) for r in found]
    left = [len(re.findall(r"^line \d+: fails: .*: with types ", r, re.M)) for r in found]   # what a program with types leaves to the run without them, which `without_types` looks at
    bad = [f"{f.name}: {r}" for f, r, m, n in zip(files, found, count, left) if not m or int(m[1]) + n != int(m[2])]
    if got != [w for _, w in want]: bad.append("the reference's program gives\n" + "\n".join(got))
    print(f"{'guide and tests/':22} {sum(int(m[2]) for m in count if m)} tests, {len(bad)} programs with failures, {sum(left)} tests left to the run without types", *bad, sep="\n    " if bad else " ")
    bad += by_parts(); two = control() + mixed() + strict_words() + heads(); bad += two
    print(f"{'p.py and mixed files':22} {len(two)} faults", *two, sep="\n    " if two else " ")
    return bad + in_order() + programs() + refused() + false_claims() + made_up(page, guide) + without_types()


def made_up(*guides):
    """Each call that a program makes up itself, once more as a call of the program's own: it has to give the same.
    In a program without calls and tests (those of the two pages, those in untested/) that is a function without parameters, and every function has to be shown at work."""
    bad = []; n = 0
    with tempfile.TemporaryDirectory() as d:
        pages = [Path(d, n) for n in ("page.b", "guide.b")]
        for f, g in zip(pages, guides): f.write_text(g)
        for p in (*pages, *sorted((HERE / "untested").glob("*.b")), HERE / "tests/made_up.b"):
            text = p.read_text(); tested = p.parent.name == "tests"; out = tests(p, more=True, way="typed")
            lines = [l for l in (out.partition("\ncalls like these:\n")[2] if tested else out).split("\n") if not re.match(r"\w+\(\) ", l)]
            pairs = [(l[:-len(m[0])], m[0].removeprefix(" = ").strip()) for l in lines for m in [re.search(r"( = (?!.* = )| fails: ).*$", l)] if m]; n += len(pairs)
            if tested: again = [l for l in tests(p, [c for c, _ in pairs], way="typed").split("\n") if not re.search(r"^\d+ of \d+ tests pass$", l)][-len(pairs):]
            else:
                g = Path(d, "again.b"); g.write_text(text.rstrip("\n") + "\n" + "".join(f"again{i}() = [{c}]\n" for i, (c, _) in enumerate(pairs)))
                got = dict(re.findall(r"^again(\d+)\(\) (.*)$", tests(g, more=True, way="typed"), re.M)); again = [re.sub(r"^= \[(.*)\]$", r"\1", got.get(str(i), "nothing")) for i in range(len(pairs))]
                works = {c.split("(")[0] for c, r in pairs if not r.startswith("fails: ")}
                bad += [f"{p.name}: no working call of {w}" for w in re.findall(r"^(\w+)\((?!\))", text, re.M) if w not in works]
            bad += [f"{p.name}: {c} gives {b}, not {a}" for (c, a), b in zip(pairs, again) if a != b] + ([] if len(lines) == len(pairs) > 3 else [f"{p.name}: {len(pairs)} of {len(lines)} lines are calls"])
    print(f"{'made-up calls':22} {n - len(bad)} of {n} give the same again", *bad, sep="\n    " if bad else " ")
    return bad


def differs():
    """What may give something else when it runs without types: lines of tests, or a whole program (*)."""
    return {w[0]: set(w[1:]) for l in (HERE / "tests/free/differs.txt").read_text().splitlines() for w in [l.split(" => ")[0].split()]}


def false_claims():
    """tests/false: a test marked `false` has to fail, one marked `without types` holds only there."""
    files, bad, n = sorted((HERE / "tests/false").glob("*.b")), [], 0
    for f in files:
        marks = {i: m[1] for i, l in enumerate(f.read_text().splitlines(), 1) if (m := re.search(r"^\?.*  # (true|false|without types)$", l))}
        n += len(marks)
        for way in ("free", "typed"):
            want = {i for i, m in marks.items() if m == "false" or (way == "typed" and m != "true")}
            got = {int(i) for i in re.findall(r"^line (\d+): ", tests(f, way=way), re.M)}
            bad += [f"{f.stem} {way}: line {i} {'holds, but is false' if i in want else 'fails, but is true'}" for i in sorted(want ^ got)]
    print(f"{'false claims':22} {n} tests, each fails or holds as it is marked" if not bad else f"{'false claims':22} {len(bad)} wrong", *bad, sep="\n    " if bad else " ")
    return bad


def without_types():
    """The same tests once more, run without finding types first."""
    may = {k: v for k, v in differs().items() if v != {"*"}}
    files = sorted((HERE / "tests").glob("*.b"))
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        found = list(pool.map(lambda f: tests(f, way="free"), files))
    odd = {f.stem: set(re.findall(r"^line (\d+): ", r, re.M)) if re.search(r"^line |tests pass$", r, re.M) else {r[:200]} for f, r in zip(files, found)}
    bad = [f"{n}: line {', '.join(sorted(v ^ may.get(n, set())))}" for n, v in odd.items() if v != may.get(n, set())]
    print(f"{'without types':22} {len(files) - len(bad)} of {len(files)} programs give the same, {sum(map(len, may.values()))} known lines aside", *bad, sep="\n    " if bad else " ")
    return bad


PARTS = """LIMIT = 30  # most
A B = 1 2

# in Python's spelling
def _clamp(x):
    return max(-LIMIT, min(LIMIT, x))

@cached
f(x) = "{_clamp(x)}" + str(A)
class K
  g() = f(it.n)
one = [1
  2]
show f(3)
"""


KLASS = """RATE = 3
class Base
  kind() = "base"
@total_ordering
class Acc(Base)
  "an account"
  n = 0
  __init__(self name)
    self.name = name
    self.sum = 0

  @property
  half(self) = self.sum // 2
  @half.setter
  half(self v)
    self.sum = v * 2
  # adds
  add(self x)
    self.sum += self.fee(x)
    self
  fee(self x) = x - RATE
use(a) = a.add(10).sum
"""


def mixed():
    """A file of Python gets a function in the short form: the old lines mean what they meant. What would mean something else is refused, and the file stays as it is."""
    source = 'import re\nPAT = re.compile(\n    r"(?P<a>[a-z]+)"\n    r"|(?P<n>[0-9]+)"\n)\nT = "{x}"\ndef kinds(s, x):\n    return [m.lastgroup for m in PAT.finditer(s)] + [f"{x}", "{x}", T]\n'
    with tempfile.TemporaryDirectory() as d:
        f = Path(d, "k.b"); f.write_text(source); go = lambda new, *args: subprocess.run([sys.executable, str(HERE / "b.py"), str(f), *args], input=new, capture_output=True, text=True).stdout
        a = go('twice(s x)\n  "{x}: {kinds(s x)[0]}"\n', "twice(\"ab1\" 2)", 'kinds("ab1" 2)'); old = f.read_text(); f.write_text(source); b = go('C = ("a" "b")\n', "C")
        return [t for t, ok in ((a, a == 'added twice\n"2: a"\n["a" "n" "2" "{x}" "{x}"]\n'), (b, b.startswith("nothing is changed: beside the other functions `C = (\"a\" \"b\")`") and f.read_text() == source)) if not ok]


def control():
    """p.py, which does for Python what `b` does: a method shown, one replaced, a function added as an argument, statements and calls."""
    source = "class K:\n    def __init__(self, a):\n        self.a = a\n    def f(self, x):\n        return self.g(x) + 2\n    def g(self, x):\n        return x * self.a\ndef run(a):\n    return K(a).f(3)\n"
    with tempfile.TemporaryDirectory() as d:
        f = Path(d, "k.py"); f.write_text(source); go = lambda new, *args: subprocess.run([sys.executable, str(HERE / "p.py"), str(f), *args], input=new, capture_output=True, text=True).stdout
        a, b = go("", "K.f"), go("class K:\n    def g(self, x):\n        return x * self.a * 10\nprint(run(1))\n", "run(2)", "x = K(3); print(x.g(1))", "def z(a):\n    return a")
    return [t for t, ok in ((a, a.startswith("class K:\n    def f(self, x):") and "def g" in a and "used by run" in a), (b, b.startswith("replaced K.g (-1 +1), added z, K keeps 2 more\n"))) if not ok]


def strict_words():
    """The names that short.bfc keeps from the functions of a program are those of the compiler's operators."""
    of = lambda f, name: set(re.findall(r'"([a-z]\w*)"', re.search(rf"^fn {name}\(S\)->B:.*?\(_ false\)", (ROOT / "toolchain" / f).read_text(), re.M | re.S)[0]))
    odd = sorted(of("compact.bfc", "is_operator") ^ of("short.bfc", "strict_word"))
    return ["only in one of the lists is_operator (compact.bfc) and strict_word (short.bfc): " + " ".join(odd)] if odd else []


def heads():
    """The first line may say which meaning of the short form a program was written for. Every command refuses another one than its own, and says so."""
    has = int(re.search(r"^fn meaning\(\)->I:(\d+)$", (ROOT / "toolchain/short.bfc").read_text(), re.M)[1]); bad, body = [], "f(x) = x + 1\n? f(1) == 2\n"
    with tempfile.TemporaryDirectory() as d:
        f = Path(d, "head.b")
        def all_ways(head):
            f.write_text(head + body); return [tests(f, way="typed"), tests(f, way="free"), parts(f, ["f"])[1]]
        for head in (f"!b{has}\n", f"!b{has} name\n", *(("", "!b\n", "!b name\n") if has == 1 else ())):
            if (got := all_ways(head)) != ["1 of 1 tests pass", "1 of 1 tests pass", "f(x) = x + 1"]: bad.append(f"{head!r}: {got}")
        for head, of in ((f"!b{has + 1}\n", has + 1), (f"!b{has + 1} name\n", has + 1), *((("", 1), ("!b\n", 1)) if has > 1 else ())):
            got = all_ways(head)
            if not all(re.match(rf"line 1: this program is written for meaning {of} of the short form.*, and this compiler has meaning {has}: ", r) for r in got): bad.append(f"{head!r}: {got}")
        f.write_text(f"!b{has}\n{body}"); said = [parts(f, new=f"!b{n}\nf(x) = x + 2\n")[1] for n in (has + 1, has)]
        if not said[0].startswith("line 1: this program is written for ") or said[1] != "replaced f (-1 +1)" or f.read_text() != f"!b{has}\n{body}".replace("x + 1", "x + 2"): bad.append(f"given back: {said}, {f.read_text()!r}")
    return bad


# a program, what is given back or the names that are asked for, what it says, and the program then
PUTS = (("x = 1\nf() = x\nx = x + 1\n", "x = 5\n", "replaced x (-2 +1)", "x = 1\nf() = x\nx = 5\n"),   # of two values the last one holds
        ("x = 1\nf() = x\nx = 2\n", "x = 3\nn = 0\nx = 4\n", "replaced x (-2 +2), added n", "x = 3\nf() = x\nn = 0\nx = 4\n"),   # two for two, in their order
        ("class E(Exception): pass\nn = 1\nE = (E, OSError)\n", "class E(ValueError): pass\n", "replaced E (-2 +1)", "class E(ValueError): pass\nn = 1\nE = (E, OSError)\n"),   # each kind has its place
        ('f(x) = b"ab" + x\ng(x) = f(x)\n', 'f(x) = b"abc" + x\n', "replaced f (-1 +1)", 'f(x) = b"abc" + x\ng(x) = f(x)\n'),
        ("c, d = 1, 2\nf() = c\n", "c, d = 1, 3\n", "replaced c (-1 +1) d (-1 +1)", "c, d = 1, 3\nf() = c\n"),
        ("class P\n  a(self) = 1\n  b(self) = 2\n", "class P\n  a(self) = 1\n", "P keeps 1 more", "class P\n  a(self) = 1\n  b(self) = 2\n"))
LOOKS = (('class P(n)\n  peek(self) = self.n\n  say(self) = "at {self.peek()}"\n', "P.peek", "class P(n)\n  peek(self) = self.n\n# used by P.say"),
         ('f(x) = x\nd = {"f": 1}\ng() = "{d.f} {{f}} {f(1)}"\nh() = "{{f}}"\n', "f", "f(x) = x\n# used by g"),
         ("(A, B) = range(2)\nf() = A\n", "A", "(A, B) = range(2)\n# used by f"), ("a = b = 3\nq = {}\nq[a] = 1\nq.x, c = 1, 2\nif a: e = 1\n", "x", "no 'x' here, only a b q c e"))


def by_parts():
    """The functions and values of a program in place of themselves leave it as it is; what is shown of a small program's parts, and what becomes of it."""
    def same(f):
        text = f.read_text(); names = parts(f, ["no such name"])[1].partition("only")[2].split()
        with tempfile.TemporaryDirectory() as d:
            to = Path(d, f.name); to.write_text(text); new = re.sub(r"^# (used by|uses|and those).*\n?", "", parts(f, dict.fromkeys(names))[1] + "\n", flags=re.M) if names else ""
            if new: parts(to, new=new)
            for k in dict.fromkeys(re.findall(r"^class +(\w+)", text, re.M)):
                own = parts(f, [f"{k}.no_such_name"])[1].partition("only")[2].split()
                if own and own[0].startswith(f"{k}."): parts(to, new=re.sub(r"^# uses\n(.*\n)*|^# used by.*\n?", "", parts(f, own)[1] + "\n", flags=re.M))
            return "" if to.read_text() == text else f"{f.stem}: changed by its own parts"
    files = sorted((HERE / "tests").glob("**/*.b"))
    with concurrent.futures.ThreadPoolExecutor(5) as pool: bad = [r for r in pool.map(same, files) if r]
    with tempfile.TemporaryDirectory() as d:
        to = Path(d, "small.b"); to.write_text(PARTS); shown = lambda *names: parts(to, names)[1]; once = parts(to, new="show f(4)\nfor i in A B\n  print(i)\nshow (1\n  2)")
        cl = Path(d, "class.b"); cl.write_text(KLASS); some = lambda *names: parts(cl, names)[1]; head = "@total_ordering\nclass Acc(Base)\n"; init = "  __init__(self name)\n    self.name = name\n    self.sum = 0\n"
        for got, want in ((some("Acc.fee"), f"{head}  fee(self x) = x - RATE\n# uses\nRATE = 3\n# used by Acc.add"), (some("use"), f"use(a) = a.add(10).sum\n# uses\nRATE = 3\n{head}{init}  add(self x)\n    self.sum += self.fee(x)\n    self\n  fee(self x) = x - RATE"),
                          (some("Acc.x"), "no 'Acc.x' here, only Acc.n Acc.__init__ Acc.half Acc.add Acc.fee"),
                          (parts(cl, new="class Acc\n  zero(self)\n    self.sum = 0\n  half(self) = 1\n  fee(self x) = x")[1], "replaced Acc.half (-5 +1) Acc.fee (-1 +1), added Acc.zero, Acc keeps 3 more"),
                          (cl.read_text(), re.sub(r"  @prop(.*\n){5}", "  zero(self)\n    self.sum = 0\n  half(self) = 1\n", KLASS).replace("x - RATE", "x")),
                          (shown("f"), '@cached\nf(x) = "{_clamp(x)}" + str(A)\n# uses\nLIMIT = 30  # most\nA B = 1 2\ndef _clamp(x):\n    return max(-LIMIT, min(LIMIT, x))\n# used by K.g'),
                          (shown("one"), "one = [1\n  2]"), (shown("x"), "no 'x' here, only LIMIT A B _clamp f K one"),
                          (once, (0, "", "show f(4)\nfor i in A B\n  print(i)\nshow (1\n  2)\n")), (to.read_text(), PARTS),
                          (parts(to, new="LIMIT = 9\nh(x) = x\n_clamp(x) = x")[1], "replaced LIMIT (-1 +1) _clamp (-2 +1), added h"),
                          (to.read_text(), re.sub(r"def.*\n.*", "h(x) = x\n_clamp(x) = x", PARTS).replace("LIMIT = 30  # most", "LIMIT = 9"))):
            if got != want: bad.append(f"{got!r}\n      instead of {want!r}")
        for text, new, said, then in PUTS:
            to.write_text(text); got = parts(to, new=new)[1], to.read_text()
            if got != (said, then): bad.append(f"{new!r}: {got}\n      instead of {(said, then)}")
        for text, name, want in LOOKS:
            to.write_text(text); got = parts(to, [name])[1]
            if got != want: bad.append(f"{name}: {got!r}\n      instead of {want!r}")
    print(f"{'parts by name':22} {len(files)} programs put together from their parts", *bad, sep="\n    " if bad else " ")
    return bad


ORDER = """show h(1)
D = []
push(x) = D.append(x)
h(x) = x + K
show push(1)
show D
print("a")
K = 5
for i in range(2)
  show i
? h(1) == 6
? h(1) == 7
? len(D) == 1
D.append(2)
? h("a") fails
show zz(1)
show h(2))
show D
"""
SHOWN = """none
[1]
a
0
1
line 12: the value is 6
fails: line 16: NameError: there is no function 'zz' here
[1 2]
{}6
3 of 4 tests pass"""
CALLS = [(["h(1)", "D.append(3)", "print(h(1), D)", "h(zz)", "s = 'x;y'; show s", "s = 4", "h(s)", "for i in [7, 8]:\n  print(i)", "h(1 2)", "h([]) 5", "D"],
    ["6", "none", "6 [1, 2, 3]", "fails: line 22: NameError: name 'zz' is not defined", '"x;y"', "9", "7", "8", "fails: line 28: TypeError: h() takes 1 positional argument but 2 were given", 'fails: line 4: TypeError: can only concatenate list (not "int") to list', "[1 2 3]"])]


def in_order():
    """Statements, `show` lines and calls run one after the other, and a wrong one costs only itself."""
    bad = []
    with tempfile.TemporaryDirectory() as d:
        to = Path(d, "p.b"); text = ORDER.replace("show h(2))\n", "show h(2) = 3\n"); to.write_text(text); want = SHOWN.replace("[1 2]", "fails: line 17: left over: '='\n[1 2]")
        if (got := tests(to, way="free")) != want.format(""): bad.append(f"{got!r}\n      instead of {want!r}")
        for calls, values in CALLS:
            w = want.format("".join(v + "\n" for v in values)); got = tests(to, calls, way="free")
            if got != w: bad.append(f"{got!r}\n      instead of {w!r}")
    print(f"{'one after the other':22} {len(CALLS) + 1} programs with statements among their calls", *bad, sep="\n    " if bad else " ")
    return bad


def programs():
    """Whole programs of tests/programs.txt and, with CPython's answers, tests/classes.txt, tests/iterators.txt, tests/names.txt, tests/keys.txt, tests/typed.txt (small programs that once got a wrong answer, most of them with types) and tests/as_cpython.txt (functions and expressions that random tries found) with all that they print: `--- free` without types, `--- first` with a limit of steps, `--- typed` with types, `--- whole` as `b.py` runs them. Where that last part is missing, the types can't be found or the answers are the same."""
    cases = []
    for block in "".join((HERE / f"tests/{f}.txt").read_text() for f in ("programs", "classes", "iterators", "names", "keys", "typed", "as_cpython")).split("### ")[1:]:
        name, rest = block.split("\n", 1); text, *parts = re.split(r"^--- (free|first|typed|whole)\n", rest, flags=re.M); want = dict(zip(parts[::2], parts[1::2]))
        cases += [(name, text, way, w) for way, w in want.items()] + ([(name, text, "typed", None)] if "free" in want and "typed" not in want else [])
    def one(case):
        name, text, way, want = case
        with tempfile.TemporaryDirectory() as d:
            f = Path(d, "p.b"); f.write_text(text); got = tests(f, way="" if way == "whole" else way).rstrip("\n")
            if want is None and re.match(r"line \d+: (?!fails)", got): return ""
            if want is None:   # as without types, but for what a program with types leaves to the run without them
                want = next(w for n, _, way2, w in cases if n == name and way2 == "free"); a, b = got.split("\n"), want.rstrip("\n").split("\n")
                if len(a) == len(b): got, want = ("\n".join(x for x, y in zip(z, a) if not re.match(r"fails: .*: with types ", y)) for z in (a, b))
        return "" if got == want.rstrip("\n") else f"{name}, {way}: {got!r}\n      instead of {want!r}"
    with concurrent.futures.ThreadPoolExecutor(5) as pool: bad = [b for b in pool.map(one, cases) if b]
    print(f"{'whole programs':22} {len(cases) - len(bad)} of {len(cases)} runs print what they should", *bad, sep="\n    " if bad else " ")
    return bad


def refused():
    """Each line of tests/refused.txt: an expression that has no types, and a part of the error. ` / ` starts a new line."""
    cases = [l.split(" => ") for l in (HERE / "tests/refused.txt").read_text().splitlines()]
    with tempfile.TemporaryDirectory() as d, concurrent.futures.ThreadPoolExecutor(5) as pool:
        files = [Path(d, f"{i}.b") for i in range(len(cases))]
        for f, (e, _) in zip(files, cases):
            f.write_text(f"!b refused\nshow {e}\n".replace(" / ", "\n"))
        found = list(pool.map(lambda f: tests(f, way="typed"), files))
    bad = [f"{e}: {r[:200]}" for (e, want), r in zip(cases, found) if not re.match(r"line \d+: ", r) or want not in r]
    print(f"{'refused programs':22} {len(cases) - len(bad)} of {len(cases)} give the expected error", *bad, sep="\n    " if bad else " ")
    return bad


if __name__ == "__main__":
    names = sys.argv[1:] or sorted(f.stem for f in HERE.glob("*.b"))
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        results = list(pool.map(run, names)) + list(pool.map(lambda n: run(n, "free"), [n for n in names if n not in differs()]))
    for name, good, all_, bad in results:
        print(f"{name:22} {good} of {all_} answers equal Python's")
        for b in bad:
            print("   ", b)
    own = [] if sys.argv[1:] else own_tests()   # these run also where a benchmark program fails
    sys.exit(bool(own or any(r[3] for r in results)))
