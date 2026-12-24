#!/usr/bin/env python3
"""show.py DIR...: one line per attempt, then totals per model and arm. No model calls."""
import collections, json, pathlib, sys
HERE = pathlib.Path(__file__).resolve().parent
tot = collections.defaultdict(lambda: [0] * 6)
for d in sys.argv[1:]:
    for f in sorted((HERE / "runs" / d).glob("*.json")):
        r = json.loads(f.read_text()); u = [t["usage"] for t in r["turns"]]
        i, o, th = (sum(x[k] or 0 for x in u) for k in ("input", "output", "thinking"))
        print(f"{d:8} {r['kind']:5} {r['model']:6} {r['arm']:7} {r['task']:6} {r['rep']} {'pass' if r['passed'] else 'FAIL'} turns {len(u)} in {i:6} think {th:6} text {o - th:5} total {i + o:6}")
        t = tot[d, r["kind"], r["model"], r["arm"]]
        for k, v in enumerate((1, r["passed"], i, th, o - th, i + o)): t[k] += v
print()
for k, (n, ok, i, th, tx, t) in sorted(tot.items()): print(f"{' '.join(k):34} pass {ok}/{n}  in {i:7} think {th:7} text {tx:6} total {t:7}  mean {t / n:8.0f}")
