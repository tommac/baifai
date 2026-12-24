#!/usr/bin/env python3
"""Programs from anywhere, run in Python and as `!brief`, and compared. Development only, no model calls.

  compare.py DIR     every new NAME.py in DIR; its calls are the lines `# >>> f(1)`. Results go to DIR/results.json

Python runs them in the box of `modules.run`: no network, writing, signals or reading of the user's files. A program counts once Python answers every call."""
import collections, concurrent.futures as cf, hashlib, json, pathlib, re, sys
sys.dont_write_bytecode = True
from modules import brief, run
def one(f):
    src = f.read_text(); calls = re.findall(r"^\s*#\s*>>>\s*(.+?)\s*$", src, re.M)
    if not calls: return "no calls", ""
    try: got = run(src, calls)
    except Exception as e: return "python fails", repr(e)[:200]
    bad = next((f"{c}: {g}"[:200] for c, g in zip(calls, got) if g[0] == "!"), "")
    if bad: return "python fails", bad
    try: why = brief(src, calls, got)
    except Exception as e: why = repr(e)
    return ("same" if not why else "refused" if why.startswith("assemble") else "different"), why[:400]
if __name__ == "__main__":
    d = pathlib.Path(sys.argv[1]).expanduser(); out = d / "results.json"; old = json.loads(out.read_text()) if out.exists() else {}
    again = "--again" in sys.argv; fs = {f: hashlib.sha256(f.read_bytes()).hexdigest()[:16] for f in sorted(d.glob("*.py"))}
    todo = [f for f, h in fs.items() if old.get(f.name, {}).get("hash") != h or again and old[f.name]["result"] in ("refused", "different")]
    with cf.ThreadPoolExecutor(6) as ex:
        for f, (r, why) in zip(todo, ex.map(one, todo)): old[f.name] = {"hash": fs[f], "result": r, "why": why}
    out.write_text(json.dumps(old, indent=1, ensure_ascii=False) + "\n")
    for f in todo:
        if old[f.name]["result"] != "same": print(f.name, old[f.name]["result"], old[f.name]["why"][:200].replace("\n", " "))
    print(dict(collections.Counter(v["result"] for v in old.values())))
