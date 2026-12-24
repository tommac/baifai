#!/usr/bin/env python3
"""Table and paired statistics of stored `run.py write` trials: writescore.py D [D ...]. No model calls."""
import collections, json, math, random, statistics as st, sys
sys.dont_write_bytecode = True
from large import parts
from run import HERE
rs = [json.loads(f.read_text()) for d in sys.argv[1:] for f in sorted((HERE / "runs" / d).glob("write-*.json"))]
for model in sorted({r["model"] for r in rs}):
    by = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in rs:
        if r["model"] == model: by[r["arm"]][r["task"]].append((parts(r), r["passed"], len(r["turns"]) == 1 and r["passed"]))
    print(f"\nwrite {model}: mean provider tokens per task\n  {'arm':13} runs passed first   input thinking   text   total")
    for arm, t in by.items():
        v = [x for xs in t.values() for x in xs]; print(f"  {arm:13} {len(v):4} {sum(x[1] for x in v):6} {sum(x[2] for x in v):5} " + " ".join(f"{st.mean(x[0][i] for x in v):7.0f}" for i in range(4)))
    for a, b in (("brief", "python"), ("brief", "python-terse"), ("python-terse", "python")):
        if a not in by or b not in by: continue
        keys = sorted(set(by[a]) & set(by[b])); d = [math.log(st.mean(x[0][3] for x in by[a][q]) / st.mean(x[0][3] for x in by[b][q])) for q in keys]
        rnd = random.Random(1); m = sorted(st.mean(rnd.choices(d, k=len(d))) for _ in range(10000)); pc = lambda x: 100 * (math.exp(x) - 1)
        print(f"  {a} against {b}: {pc(st.mean(d)):+.1f}% total, 95% interval {pc(m[250]):+.1f}% to {pc(m[9749]):+.1f}%, lower on {sum(x < 0 for x in d)} of {len(d)}")
