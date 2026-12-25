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
from b import tests, value  # noqa: E402
from more import MORE  # noqa: E402

# How Python writes the trees of a program: "Not" is the tuple ("not", a), "Two" is (operator, a, b).
TREES = {"boolean_logic": {"Constant": ("constant",), "Variable": ("variable",), "Not": ("not",), "Two": ()}}


def run(name):
    """The program's own tests, and the examples of the Python program and more calls against Python's answers."""
    source, g = p.python(name)
    calls = re.findall(r"^# >>> (.*)$", source, re.M) + MORE.get(name, [])
    short = [re.sub(r'\(\((".*?")\)\)', r"([\1])", re.sub(r'(["\w)]):', r"\1", c).replace("True", "true").replace("False", "false")) for c in calls]
    out = tests(HERE / f"{name}.b", short).split("\n")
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
    """The guide's program, which prints what tests/guide_prints.txt holds, and the programs in tests/, which carry their own tests."""
    guide = "\n".join(re.findall(r"^```\n(!b .*?)^```$", (ROOT / "docs/SHORT.md").read_text(), re.M | re.S))
    with tempfile.TemporaryDirectory() as d:
        Path(d, "SHORT.md.b").write_text(guide)
        with concurrent.futures.ThreadPoolExecutor(5) as pool:
            files = [Path(d, "SHORT.md.b"), *sorted((HERE / "tests").glob("*.b"))]
            found = list(pool.map(tests, files))
    count = [re.search(r"(\d+) of (\d+) tests pass$", r) for r in found]
    bad = [f"{f.name}: {r}" for f, r, m in list(zip(files, found, count))[1:] if not m or m[1] != m[2]]
    if found[0].strip() != (HERE / "tests/guide_prints.txt").read_text().strip(): bad.append(f"the guide's program prints\n{found[0]}")
    print(f"{'guide and tests/':22} {sum(int(m[2]) for m in count if m)} tests, {len(bad)} programs with failures", *bad, sep="\n    " if bad else " ")
    return bad + refused() + made_up(guide)


def made_up(guide):
    """Each call that a program makes up itself, once more as a call of the program's own: it has to give the same."""
    bad = []; n = 0
    with tempfile.TemporaryDirectory() as d:
        f = Path(d, "guide.b"); f.write_text(guide)
        for p in (f, HERE / "tests/made_up.b"):
            lines = tests(p, more=True).partition("\ncalls like these:\n")[2].split("\n")
            pairs = [(l[:-len(m[0])], m[0].removeprefix(" = ").strip()) for l in lines for m in [re.search(r"( = (?!.* = )| fails: ).*$", l)] if m]
            again = tests(p, [c for c, _ in pairs]).split("\n"); again = [l for l in again if not re.search(r"^\d+ of \d+ tests pass$", l)][-len(pairs):]; n += len(pairs)
            bad += [f"{p.name}: {c} gives {b}, not {a}" for (c, a), b in zip(pairs, again) if a != b] + ([] if len(lines) == len(pairs) > 7 else [f"{p.name}: {len(pairs)} of {len(lines)} lines are calls"])
    print(f"{'made-up calls':22} {n - len(bad)} of {n} give the same again", *bad, sep="\n    " if bad else " ")
    return bad


def refused():
    """Each line of tests/refused.txt: an expression that must not compile, and a part of the error."""
    cases = [l.split(" => ") for l in (HERE / "tests/refused.txt").read_text().splitlines()]
    with tempfile.TemporaryDirectory() as d, concurrent.futures.ThreadPoolExecutor(5) as pool:
        files = [Path(d, f"{i}.b") for i in range(len(cases))]
        for f, (e, _) in zip(files, cases):
            f.write_text(f"!b refused\nshow {e}\n")
        found = list(pool.map(tests, files))
    bad = [f"{e}: {r[:200]}" for (e, want), r in zip(cases, found) if not r.startswith("line 2: ") or want not in r]
    print(f"{'refused programs':22} {len(cases) - len(bad)} of {len(cases)} give the expected error", *bad, sep="\n    " if bad else " ")
    return bad


if __name__ == "__main__":
    names = sys.argv[1:] or sorted(f.stem for f in HERE.glob("*.b"))
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        results = list(pool.map(run, names))
    for name, good, all_, bad in results:
        print(f"{name:22} {good} of {all_} answers equal Python's")
        for b in bad:
            print("   ", b)
    sys.exit(bool(any(r[3] for r in results) or not sys.argv[1:] and own_tests()))
