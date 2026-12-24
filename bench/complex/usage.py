#!/usr/bin/env python3
"""Mean usage of the stored guide tests: input, thinking, text (output minus thinking) and their sum. No model calls."""
import collections, json, statistics as st, sys
sys.dont_write_bytecode = True
from run import HERE
rows = collections.defaultdict(list)
for f in sorted((HERE / "runs" / "guidetest").glob("*.json")):
    p = f.stem.split("-"); mode = "-".join(p[4:]) or "low"; u = json.loads(f.read_text())["usage"]; t = u["thinking"] or 0
    rows[p[0], mode, p[1]].append((u["input"], t, u["output"] - t))
for k in sorted(rows):
    v = rows[k]; m = [st.mean(x[i] for x in v) for i in range(3)]
    print(f"{k[0]:7}{k[1]:5} {k[2]:9} n={len(v):3}  in {m[0]:5.0f}  think {m[1]:5.0f}  text {m[2]:5.0f}  total {sum(m):5.0f}  sd {st.pstdev([sum(x) for x in v]):5.0f}")
