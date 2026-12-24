#!/usr/bin/env python3
"""Compile every stored development answer as `!brief` and compare it with what the Python answers agree on.

  regrade.py [ARM,...]    e.g. python,lang   (no model calls)

The expected value is the most common result of the stored Python answers, so a model's own mistakes show
up as "wrong" in both arms alike. `rejected` means the compiler refused the program.
"""
import collections, concurrent.futures as cf, copy, json, os, pathlib, subprocess, sys, tempfile
sys.dont_write_bytecode = True
from run import BAIFAI, HERE, ROOT, lit, strip, tolist
from corpus import FN, T
FILES = sorted((HERE / "runs" / "guidetest").glob("*.json"))


def parts(f):
    m, arm, key = f.stem.split("-")[:3]; return m, arm, key, strip(json.loads(f.read_text())["answer"])


def python(key, code):
    ns = {}; out = []
    try: exec(code, ns)
    except Exception: return None
    for a in T[key][1]:
        try: out.append(json.dumps(tolist(ns[FN.get(key, key)](*copy.deepcopy(a)))))
        except Exception as e: out.append("raises " + type(e).__name__)
    return out


def brief(job):
    key, code, want = job; fn = FN.get(key, key)
    src = "!brief m\n" + code + "\n" + "\n".join(f"test t{i}:{fn}({','.join(map(lit, a))})=={lit(json.loads(w))}" for i, (a, w) in enumerate(zip(T[key][1], want))) + "\n"
    with tempfile.TemporaryDirectory() as d:
        p, o = pathlib.Path(d) / "a.bfc", pathlib.Path(d) / "a.bf"; p.write_text(src)
        env = {**os.environ, "BAIFAI_COMPILER": str(ROOT / "target/baifai/rebuilt.bf")}
        r = subprocess.run([BAIFAI, "--json", "--ai-brief", "assemble", str(p), str(o)], capture_output=True, text=True, env=env)
        if r.returncode:
            try: return "rejected: " + json.loads(r.stdout)["diagnostics"][0]["message"][:150]
            except Exception: return "rejected: " + (r.stdout + r.stderr)[:150]
        try: r = subprocess.run([BAIFAI, "--json", "--ai-brief", "run", str(o), "--no-cache", "--max-steps", "20000000", "--max-depth", "4000"], capture_output=True, text=True, env=env, timeout=30)
        except subprocess.TimeoutExpired: return "timeout"
        bad = [t["name"] for t in json.loads(r.stdout).get("tests", []) if t["status"] != "passed"]
        return "wrong: " + ",".join(bad) if bad else ""


if __name__ == "__main__":
    rows = [(f, *parts(f)) for f in FILES]; votes = collections.defaultdict(collections.Counter)
    for f, m, arm, key, code in rows:
        if arm.startswith("py"):
            r = python(key, code)
            for i, v in enumerate(r or []): votes[key, i][v] += 1
    want = {k: [votes[k, i].most_common(1)[0][0] for i in range(len(T[k][1]))] for k in {r[3] for r in rows}}
    pick = sys.argv[1].split(",") if len(sys.argv) > 1 else sorted({r[2] for r in rows})
    rows = [r for r in rows if r[2] in pick]
    with cf.ThreadPoolExecutor(6) as ex: res = list(ex.map(brief, [(k, c, want[k]) for _, _, _, k, c in rows]))
    score = collections.defaultdict(collections.Counter)
    for (f, m, arm, key, code), e in zip(rows, res):
        py = python(key, code); same = py == want[key]
        score[m, arm]["n"] += 1; score[m, arm]["brief ok"] += not e; score[m, arm]["python ok"] += same
        if e and (same or e.startswith("rejected")): print(f"{f.stem:36} {'' if same else '(not valid Python) '}{e}")
    for k in sorted(score): print(*k, dict(score[k]))
