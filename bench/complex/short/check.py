"""Compile the short programs, run every documented call and compare the answer with the one Python gives.

  check.py [NAME ...]     BAIFAI, BAIFAI_COMPILER, NATIVE, NATIVE_RT and SHORT name the tools; see RESULTS-short.md

This is a test harness. The calls come from the `# >>>` lines of ../pairs/NAME.py. Only the colons of a Python dict
are changed in a call. Where Python raises an error, the short program has to return a failure.
"""
import concurrent.futures, os, re, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import pairs as p  # noqa: E402
os.environ.setdefault("BAIFAI", str(ROOT / "target/release/baifai"))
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
    bad = [f"{f.name}: {r}" for f, r, m in zip(files, found, count) if not m or m[1] != m[2]]
    if got != [w for _, w in want]: bad.append("the reference's program gives\n" + "\n".join(got))
    print(f"{'guide and tests/':22} {sum(int(m[2]) for m in count if m)} tests, {len(bad)} programs with failures", *bad, sep="\n    " if bad else " ")
    return bad + by_parts() + refused() + made_up(page, guide) + without_types()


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


def by_parts():
    """The functions and values of a program in place of themselves leave it as it is; what is shown of a small program's parts, and what becomes of it."""
    def same(f):
        text = f.read_text(); names = parts(f, ["no such name"])[1].partition("only")[2].split()
        with tempfile.TemporaryDirectory() as d:
            to = Path(d, f.name); to.write_text(text); new = re.sub(r"^# (used by|uses|and those).*\n?", "", parts(f, dict.fromkeys(names))[1] + "\n", flags=re.M) if names else ""
            if new: parts(to, new=new)
            return "" if to.read_text() == text else f"{f.stem}: changed by its own parts"
    files = sorted((HERE / "tests").glob("**/*.b"))
    with concurrent.futures.ThreadPoolExecutor(5) as pool: bad = [r for r in pool.map(same, files) if r]
    with tempfile.TemporaryDirectory() as d:
        to = Path(d, "small.b"); to.write_text(PARTS); shown = lambda *names: parts(to, names)[1]
        for got, want in ((shown("f"), '@cached\nf(x) = "{_clamp(x)}" + str(A)\n# uses\nLIMIT = 30  # most\nA B = 1 2\ndef _clamp(x):\n    return max(-LIMIT, min(LIMIT, x))\n# used by K'),
                          (shown("one"), "one = [1\n  2]"), (shown("x"), "no 'x' here, only LIMIT A B _clamp f K one"),
                          (parts(to, new="LIMIT = 9\nh(x) = x\n_clamp(x) = x")[1], "replaced LIMIT _clamp, added h"),
                          (to.read_text(), re.sub(r"def.*\n.*", "h(x) = x\n_clamp(x) = x", PARTS).replace("LIMIT = 30  # most", "LIMIT = 9"))):
            if got != want: bad.append(f"{got!r}\n      instead of {want!r}")
    print(f"{'parts by name':22} {len(files)} programs put together from their parts", *bad, sep="\n    " if bad else " ")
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
    sys.exit(bool(any(r[3] for r in results) or not sys.argv[1:] and own_tests()))
