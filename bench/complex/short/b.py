#!/usr/bin/env python3
"""b FILE.b: compile a program in the short form, run its tests and print only what an agent needs. A test harness.

The programs short and baifai and the file short_lib.bfc stand next to this one, or BAIFAI, SHORT and SHORT_LIB name them."""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = {k: os.environ.get(k, str(HERE / v)) for k, v in (("BAIFAI", "baifai"), ("SHORT", "short"), ("SHORT_LIB", "short_lib.bfc"))}


def shown(x):
    """A value in the spelling of the short form."""
    if isinstance(x, str): return json.dumps(x, ensure_ascii=False)
    if isinstance(x, bool): return str(x).lower()
    if isinstance(x, list): return "[" + " ".join(map(shown, x)) + "]"
    if isinstance(x, dict):
        if "tuple" in x: return "(" + " ".join(map(shown, x["tuple"])) + ")"
        if "map" in x:
            if x["map"] and all(v is None for _, v in x["map"]): return "set([" + " ".join(shown(k) for k, _ in x["map"]) + "])"
            return "{" + " ".join(shown(k) + " " + shown(v) for k, v in x["map"]) + "}"
        return "none" if x.get("val") is None else shown(x["val"])
    return str(x)


def tests(path, extra=()):
    """What is wrong with the program, or for each test: line, kind, passed, value or failure."""
    text = Path(path).read_text(); text += "" if text.endswith("\n") else "\n"
    lines = [(i, re.match(r"(\?|show) ", l)[1]) for i, l in enumerate(text.split("\n"), 1) if re.match(r"(\?|show) ", l)]
    lines += [(0, "show") for _ in extra]
    with tempfile.TemporaryDirectory() as d:
        b, bfc, bf = (f"{d}/p.{e}" for e in ("b", "bfc", "bf"))
        Path(b).write_text(text + "".join(f"show {c}\n" for c in extra))
        for cmd in ([TOOL["SHORT"], TOOL["SHORT_LIB"], b, bfc], [TOOL["BAIFAI"], "assemble", bfc, bf]):
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode or "error[" in r.stdout + r.stderr:
                return ("" if cmd[0] == TOOL["SHORT"] else "defect in the compiler: ") + (r.stdout + r.stderr).replace(f"{d}/p.b: ", "").strip()[:500]
        if not lines: return "no tests: write lines such as `? f(1) == 2`"
        run = [TOOL["BAIFAI"], "run", bf, "--allow-io", "--json", "--no-cache", "--max-steps", "1000000000", "--max-depth", "20000"]
        r = subprocess.run(["/bin/sh", "-c", 'ulimit -s 65520; exec "$@"', "sh", *run], capture_output=True, text=True)
        if not r.stdout.startswith("{"): return "defect: " + r.stderr[:300]
        got = {t["name"]: t for t in json.loads(r.stdout)["tests"]}
    out = []
    for n, (line, kind) in enumerate(lines):
        t = got[f"test_{n}"]
        v = json.loads(t["output"]) if t.get("output") else None
        out.append((line, kind, t["status"] == "passed", v if v else {"tag": 0, "val": None if t["status"] == "passed" else str(t.get("diagnostic"))[:200]}))
    return out


def main():
    r = tests(sys.argv[1])
    if isinstance(r, str): print(r); return 1
    bad = 0
    for line, kind, ok, v in r:
        if kind == "show": print(shown(v["val"]) if v["tag"] else "fails: " + str(v["val"]))
        elif not ok:
            bad += 1; x = v["val"]
            if v["tag"]: x = x["tuple"][0] if isinstance(x, dict) and "tuple" in x and len(x["tuple"]) == 2 and isinstance(x["tuple"][1], bool) else x; print(f"line {line}: the value is {shown(x)}")
            else: print(f"line {line}: " + ("didn't fail as described" if "E_TEST_ASSERT" in str(x) else f"fails: {x}"))
    n = sum(k == "?" for _, k, _, _ in r); print(f"{n - bad} of {n} tests pass"); return bad > 0


if __name__ == "__main__": sys.exit(main())
