#!/usr/bin/env python3
"""Same program, same change request, two spellings. Development experiment: usage only, answers kept."""
import concurrent.futures as cf, json, os, sys
sys.dont_write_bytecode = True
from run import HERE, NOW, ask
from shorten import dense, shorten
WRITE = bool(os.environ.get("NOW"))
E = {
"league": "A win at the away ground now gives 4 points, and lines also show the number of matches played after the points.",
"decode": "Allow a negative count such as \"-2[ab]\", which repeats the reversed text, and return the total number of brackets as a third value.",
"booking": "A request may also push out two conflicting bookings of one room when both have fewer people than half of its own.",
"wrap": "Add a parameter align (\"left\", \"right\" or \"full\"): \"full\" is the current behaviour, the others pad every line on one side.",
"topo": "Also return the longest chain: the list of names from a target without dependencies to the target in the last level, first alphabetically when several exist.",
"poker": "Support two jokers \"*\" that stand for any card giving the best hand.",
"lru": "Add an operation \"grow n\" that raises the capacity by n, and \"peek key\" that counts a hit or miss without marking the entry as used.",
"sheet": "Support \"*\" between values with higher precedence than + and -.",
}
model, reps, arms = sys.argv[1], int(sys.argv[2]), sys.argv[3].split(","); effort = os.environ.get("EFFORT", "low")
out = HERE / "runs" / "edittest"; out.mkdir(parents=True, exist_ok=True)
def one(a):
    arm, k, r = a; f = out / f"{model}-{arm}-{k}-{r}{'' if effort == 'low' else '-' + effort}{'-now' * WRITE}.json"
    if f.exists(): return arm, json.loads(f.read_text())
    src = (HERE / "corpus" / f"sonnet-{k}.py").read_text()
    if arm == "dense": src = dense(src)
    elif arm != "python": src = f"!brief {k}\n" + shorten(src)
    p = f"{src}\nChange this program: {E[k]} Reply with only the whole new program: no fence, no explanation. Use as few tokens as you can while staying correct." + (" " + NOW.strip()) * WRITE
    text, u = ask(model, p, effort); d = {"prompt": p, "answer": text, "usage": u}; f.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n"); return arm, d
with cf.ThreadPoolExecutor(6) as ex: rs = list(ex.map(one, [(n, k, r) for r in range(reps) for k in E for n in arms]))
for n in arms:
    us = [(d["usage"]["input"], d["usage"]["thinking"] or 0, d["usage"]["output"] - (d["usage"]["thinking"] or 0)) for m, d in rs if m == n]
    print(f"{model} {effort} {n:8} in {sum(u[0] for u in us) / len(us):6.0f} think {sum(u[1] for u in us) / len(us):6.0f} text {sum(u[2] for u in us) / len(us):6.0f} total {sum(map(sum, us)) / len(us):6.0f}  thinks {[u[1] for u in us]}")
