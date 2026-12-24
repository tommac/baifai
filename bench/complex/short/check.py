"""Compile the short programs, run every documented call and compare the answer with the one Python gives.

  check.py [NAME ...]     BAIFAI, BAIFAI_COMPILER and SHORT name the three programs; see RESULTS-short.md

This is a test harness. The calls come from the `# >>>` lines of ../pairs/NAME.py. Only the colons of a Python dict
are changed in a call. Where Python raises an error, the short program has to return a failure.
"""
import concurrent.futures, json, os, re, subprocess, sys, tempfile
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
from b import tests  # noqa: E402
from more import MORE  # noqa: E402

BAIFAI = os.environ.get("BAIFAI", str(ROOT / "target/release/baifai"))
SHORT = os.environ.get("SHORT", str(ROOT / "target/short/short"))


def cells(x, kinds):
    """The tree that a list of cells stands for, written as Python's tuples: ("variable", "A")."""
    v = x[0].get("val")
    parts = v["tuple"] if isinstance(v, dict) else [v]
    name, fields = kinds[x[0]["tag"]]
    out, at = [], 1
    for f, part in zip(fields, parts):
        if f in "ab":
            out.append(cells(x[at:at + part], kinds))
            at += part
        else:
            out.append(value(part))
    return tuple(out if name == "Two" else [name.lower(), *out])


def value(x):
    if isinstance(x, list) and KINDS and x and isinstance(x[0], dict) and "tag" in x[0]:
        return cells(x, KINDS)
    if isinstance(x, list):
        return tuple(map(value, x))
    if not isinstance(x, dict):
        return x
    if "tuple" in x:
        return tuple(map(value, x["tuple"]))
    if "map" in x:
        d = {value(k): value(v) for k, v in x["map"]}
        return tuple(d) if set(d.values()) <= {None} else d  # an empty set and an empty map look the same
    return None if x["tag"] == 0 else value(x["val"])


KINDS = []  # the variants of a program's tree type, whose parts called a and b are trees


def run(name):
    source, g = p.python(name)
    calls = re.findall(r"^# >>> (.*)$", source, re.M) + MORE.get(name, [])
    text = (HERE / f"{name}.b").read_text()
    if name == "boolean_logic":
        KINDS[:] = [(v.split()[0], v.split()[1:]) for v in re.search(r"^one \w+ = (.*)$", text, re.M)[1].split("|")]
    with tempfile.TemporaryDirectory() as d:
        b, bfc, bf = (f"{d}/{name}.{e}" for e in ("b", "bfc", "bf"))
        shows = [re.sub(r'\(\((".*?")\)\)', r"([\1])", re.sub(r'(["\w)]):', r"\1", c).replace("True", "true").replace("False", "false")) for c in calls]
        Path(b).write_text(text + "\n" + "\n".join("show " + c for c in shows) + "\n")
        for cmd in ([SHORT, str(ROOT / "toolchain/short_lib.bfc"), b, bfc], [BAIFAI, "assemble", bfc, bf]):
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode or "error[" in r.stdout + r.stderr:
                return name, 0, len(calls), [(r.stdout + r.stderr).replace(d + "/", "")[:600]], 0
        cmd = [BAIFAI, "run", bf, "--allow-io", "--json", "--no-cache", "--max-steps", "2000000000", "--max-depth", "20000"]
        r = subprocess.run(["/bin/sh", "-c", 'ulimit -s 65520; exec "$@"', "sh", *cmd], capture_output=True, text=True)
        if not r.stdout.startswith("{"):
            return name, 0, len(calls), [r.stderr[:300]], 0
        tests = {t["name"]: t for t in json.loads(r.stdout)["tests"]}
    own = len(re.findall(r"^(?:\?|show) ", text, re.M))
    good, bad, steps = 0, [], sum(t["steps"] for t in tests.values())
    for i in range(own):
        t = tests[f"test_{i}"]
        if t["status"] != "passed":
            bad.append(f"own test {i + 1}: {t.get('diagnostic')}")
    for i, c in enumerate(calls):
        t = tests[f"test_{own + i}"]
        try:
            want = p.py(eval(c, g))
        except (ValueError, KeyError, IndexError, TypeError) as e:
            want = e
        got = json.loads(t["output"]) if t.get("output") else {"tag": 0, "val": str(t.get("diagnostic"))[:300]}
        if got["tag"] == (0 if isinstance(want, Exception) else 1) and (isinstance(want, Exception) or value(got["val"]) == want):
            good += 1
        else:
            bad.append(f"{c}\n      Python {str(want)[:200]}\n      short  {str(got['val'] if got['tag'] == 0 else value(got['val']))[:200]}")
    return name, good, len(calls), bad, steps


def own_tests():
    """The guide's program and the programs in tests/, which carry their own tests."""
    guide = "\n".join(re.findall(r"^```\n(!b .*?)^```$", (ROOT / "docs/SHORT.md").read_text(), re.M | re.S))
    with tempfile.TemporaryDirectory() as d:
        Path(d, "SHORT.md.b").write_text(guide)
        with concurrent.futures.ThreadPoolExecutor(5) as pool:
            files = [Path(d, "SHORT.md.b"), *sorted((HERE / "tests").glob("*.b"))]
            found = list(pool.map(tests, files))
    bad = [f"{f.name}: {r if isinstance(r, str) else [t for t in r if not t[2]]}" for f, r in zip(files, found) if isinstance(r, str) or not all(t[2] for t in r)]
    print(f"{'guide and tests/':22} {sum(len(r) for r in found if not isinstance(r, str))} tests, {len(bad)} programs with failures", *bad, sep="\n    " if bad else " ")
    return bad


if __name__ == "__main__":
    names = sys.argv[1:] or sorted(f.stem for f in HERE.glob("*.b"))
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        results = list(pool.map(run, names))
    for name, good, all_, bad, steps in results:
        print(f"{name:22} {good} of {all_} answers equal Python's  ({steps:,} steps)")
        for b in bad:
            print("   ", b)
    sys.exit(bool(any(r[3] for r in results) or not sys.argv[1:] and own_tests()))
