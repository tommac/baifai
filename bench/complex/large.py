#!/usr/bin/env python3
"""Understanding and changing larger programs: provider tokens of Python against BAIFAI. Every attempt is kept.

  large.py sizes dev|held                      visible tokens of what each arm reads, no model calls
  large.py run dev|held --dir D [--model M] [--reps 0-2] [--kinds read,change] [--arms python,brief]
  large.py score D [D ...]                     table and paired statistics of stored runs, no model calls

Arms, on the same program text:
  python       the file, as an agent reads it
  python-dense the file without optional spaces, still whole: what layout alone gives
  brief        `baifai view FILE NAME`: what the named function depends on; a change goes in with `baifai edit`
The prompt after the source is the same in every arm."""
import argparse, collections, concurrent.futures as cf, hashlib, json, math, os, pathlib, random, statistics as st, subprocess, sys, tempfile
sys.dont_write_bytecode = True
import modules
from modules import DIR, TOPICS, brief, run, same
from run import BAIFAI, HERE, NOW, ask, strip
SYSTEM = "You are a careful programmer."
READ = "\nWhat does {} return? Reply with only the value, as a Python literal."
CHANGE = "\nChange this module: {}\nReply with only the functions you add or change, whole: no fence, no explanation. Use as few tokens as you can while staying correct."
def view(src, *names):
    with tempfile.TemporaryDirectory() as d:
        f = pathlib.Path(d) / "m.bfc"; f.write_text("!brief m\n" + src)
        p = subprocess.run([BAIFAI, "view", str(f), *names], capture_output=True, text=True)
        if p.returncode: raise SystemExit(p.stdout + p.stderr)
        return p.stdout
def source(arm, src, fn): return src if arm == "python" else view(src) if arm == "python-dense" else view(src, fn)
def jobs(group, kinds):
    for k in TOPICS[group]:
        r = json.loads((DIR / f"{k}.json").read_text())
        for kind, items in (("read", r["questions"]), ("change", r["changes"])):
            if kind in kinds: yield from ((kind, k, i, r["source"], x) for i, x in enumerate(items))
def trial(a, arm, kind, k, i, src, x, rep):
    f = HERE / "runs" / a.dir / f"{kind}-{a.model}-{arm}-{k}{i}-{rep}.json"
    if f.exists(): return json.loads(f.read_text())
    prompt = source(arm, src, x["fn"]) + (READ.format(x["call"]) if kind == "read" else CHANGE.format(x["request"])) + (" " + NOW.strip() if a.now else "")
    first, turns = prompt, []
    for n in range(1 if kind == "read" else 3):
        text, u = ask(a.model, prompt, a.effort, SYSTEM)
        if kind == "read":
            try: bad = "" if same(strip(text).strip(), x["answer"]) else "wrong"
            except Exception: bad = "not a literal"
        elif arm == "brief": bad = brief(src, x["calls"], x["answers"], strip(text))
        else:
            got = run(src + "\n" + strip(text), x["calls"]); bad = next((f"{c} gives {g}, expected {w}" for c, g, w in zip(x["calls"], got, x["answers"]) if g[0] == "!" or not same(g, w)), "")
        turns.append({"answer": text, "usage": u, "error": bad})
        if not bad: break
        prompt += "\n\nYour previous reply:\n" + text + "\n\nIt fails: " + bad[:400] + "\nReply again with all functions you add or change."
    r = {"kind": kind, "model": a.model, "effort": a.effort, "now": a.now, "arm": arm, "module": k, "item": i, "rep": rep, "prompt_sha256": hashlib.sha256(first.encode()).hexdigest(), "passed": not bad, "turns": turns}
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n"); return r
def parts(r):
    i = sum(t["usage"]["input"] for t in r["turns"]); o = sum(t["usage"]["output"] for t in r["turns"]); h = sum(t["usage"]["thinking"] or 0 for t in r["turns"])
    return i, h, o - h, i + o
def score(dirs):
    rs = [json.loads(f.read_text()) for d in dirs for f in sorted((HERE / "runs" / d).glob("*.json"))]; rs = [r for r in rs if "module" in r]
    for kind, model in sorted({(r["kind"], r["model"]) for r in rs}):
        by = collections.defaultdict(lambda: collections.defaultdict(list))
        for r in rs:
            if (r["kind"], r["model"]) == (kind, model): by[r["arm"]][r["module"], r["item"]].append((parts(r), r["passed"]))
        print(f"\n{kind} {model}: mean provider tokens per task\n  {'arm':13} runs passed   input thinking   text   total")
        for arm, t in by.items():
            v = [x for xs in t.values() for x in xs]; print(f"  {arm:13} {len(v):4} {sum(p for _, p in v):6} " + " ".join(f"{st.mean(x[i] for x, _ in v):7.0f}" for i in range(4)))
        for arm in by:
            if arm == "python": continue
            keys = sorted(set(by[arm]) & set(by["python"]))
            d = [math.log(st.mean(x[3] for x, _ in by[arm][q]) / st.mean(x[3] for x, _ in by["python"][q])) for q in keys]
            rnd = random.Random(1); m = sorted(st.mean(rnd.choices(d, k=len(d))) for _ in range(10000)); pc = lambda x: 100 * (math.exp(x) - 1)
            print(f"  {arm} against python, paired by task: {pc(st.mean(d)):+.1f}% total tokens, 95% interval {pc(m[250]):+.1f}% to {pc(m[9749]):+.1f}%, lower on {sum(x < 0 for x in d)} of {len(d)} tasks")
def sizes(group):
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(HERE.parents[1] / "target/tokenizer-cache"))
    import tiktoken; n = lambda s: len(tiktoken.get_encoding("o200k_base").encode(s)); t = collections.defaultdict(list)
    for kind, k, i, src, x in jobs(group, ("read", "change")):
        v = [n(source(a, src, x["fn"])) for a in ("python", "python-dense", "brief")]; t[k].append(v); print(f"{kind:6} {k}{i} {x['fn']:28} python {v[0]:5} dense {v[1]:5} view {v[2]:5}")
    a = [v for vs in t.values() for v in vs]; s = [sum(c) for c in zip(*a)]; print(f"all: dense {100 * (s[1] / s[0] - 1):+.0f}%, view {100 * (s[2] / s[0] - 1):+.0f}% (o200k_base)")
if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("cmd"); p.add_argument("group", nargs="+"); p.add_argument("--dir", default="l1"); p.add_argument("--model", default="sonnet"); p.add_argument("--reps", default="0")
    p.add_argument("--kinds", default="read,change"); p.add_argument("--arms", default="python,brief"); p.add_argument("--effort", default="low"); p.add_argument("--now", action="store_true"); p.add_argument("--jobs", type=int, default=8); a = p.parse_args()
    if a.cmd == "score": score(a.group)
    elif a.cmd == "sizes": sizes(a.group[0])
    else:
        lo, _, hi = a.reps.partition("-"); todo = [(arm, *j, rep) for rep in range(int(lo), int(hi or lo) + 1) for j in jobs(a.group[0], a.kinds.split(",")) for arm in a.arms.split(",")]
        with cf.ThreadPoolExecutor(a.jobs) as ex:
            for f in cf.as_completed([ex.submit(trial, a, *j) for j in todo]): f.result()
