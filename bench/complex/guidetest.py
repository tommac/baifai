#!/usr/bin/env python3
"""Does a guide wording change thinking or text length? Development specs only; answers and usage are kept."""
import concurrent.futures as cf, json, sys
sys.dont_write_bytecode = True
import os
from run import COMMON, HERE, SYSTEM, ask, guide
from corpus import T
G = json.loads((HERE / "guidetest.json").read_text())
EFFORT = os.environ.get("EFFORT", "low"); NOW = "Start writing at once, without planning.\n" if os.environ.get("NOW") else ""; COMMON += NOW
model, reps = sys.argv[1], int(sys.argv[2]); names = sys.argv[3].split(","); keys = sys.argv[4].split(",") if len(sys.argv) > 4 else ["topo", "league", "decode", "wrap", "booking", "sheet"]
out = HERE / "runs" / "guidetest"; out.mkdir(parents=True, exist_ok=True)
def one(a):
    n, k, r = a; f = out / f"{model}-{n}-{k}-{r}{'' if EFFORT == 'low' else '-' + EFFORT}{'-now' if NOW else ''}.json"
    if f.exists(): return n, k, json.loads(f.read_text())
    g = G[n]  # a guide starting with "system:" goes into the system prompt instead
    if g.startswith("system:"): text, u = ask(model, COMMON + "\n" + T[k][0], EFFORT, SYSTEM + " " + g[7:])
    else: text, u = ask(model, COMMON + g + "\n" + T[k][0], EFFORT)
    d = {"guide": G[n], "answer": text, "usage": u}; f.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n"); return n, k, d
with cf.ThreadPoolExecutor(6) as ex: rs = list(ex.map(one, [(n, k, r) for r in range(reps) for k in keys for n in names]))
for n in names:
    us = [(d["usage"]["input"], d["usage"]["thinking"] or 0, d["usage"]["output"] - (d["usage"]["thinking"] or 0)) for m, _, d in rs if m == n]
    print(f"{model} {n:8} in {sum(u[0] for u in us) / len(us):6.0f} think {sum(u[1] for u in us) / len(us):6.0f} text {sum(u[2] for u in us) / len(us):6.0f} total {sum(map(sum, us)) / len(us):6.0f}  thinks {[u[1] for u in us]}")
