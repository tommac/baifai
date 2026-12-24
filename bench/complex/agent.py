#!/usr/bin/env python3
"""Change requests carried out by an agent with tools, in Python and in BAIFAI. Every attempt is kept.

  agent.py run dev|held --dir D [--model M] [--reps 0-1]
  agent.py score D [D ...]

Both agents start in a directory with the same program, get the same request and may use a shell, Read, Edit and Write.
They decide themselves what to read and how to check. The BAIFAI prompt also explains its three commands, and that text is charged."""
import argparse, collections, concurrent.futures as cf, json, math, os, pathlib, random, statistics as st, shutil, subprocess, sys, tempfile
sys.dont_write_bytecode = True
from large import DIR, jobs
from private import clean
from modules import brief, run, same
from run import BAIFAI, BOX, HERE, MODELS, outside
ASK = "In {file}: {request} Check that it works. When it does, reply with only: done."
TOOLS = ("\n{file} is BAIFAI, which accepts Python syntax. `baifai view {file} NAME` prints the code that NAME depends on. `baifai edit {file}` reads whole functions from standard input and replaces or adds them; "
         "lines such as `>>> f(1)` after them print results.")
ALLOW = ["Read", "Edit", "Write", "Bash(baifai:*)", "Bash(python3:*)", "Bash(cat:*)", "Bash(grep:*)", "Bash(sed:*)", "Bash(head:*)", "Bash(tail:*)", "Bash(ls:*)", "Bash(wc:*)"]
def trial(a, arm, k, i, src, x, rep):
    f = HERE / "runs" / a.dir / f"agent-{a.model}-{arm}-{k}{i}-{rep}.json"
    if f.exists(): return
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d).resolve(); w = d / "work"; w.mkdir(); (d / "bin").mkdir(); (d / "bin/baifai").symlink_to(outside())
        name = k + (".py" if arm == "python" else ".bfc"); (w / name).write_text(("" if arm == "python" else f"!brief {k}\n") + src)
        prompt = ASK.format(file=name, request=x["request"]) + (TOOLS.format(file=name) if arm == "brief" else "")
        cmd = [*BOX, "claude", "-p", "--model", MODELS[a.model], "--safe-mode", "--no-session-persistence", "--tools", "Bash,Read,Edit,Write", "--allowedTools", *ALLOW, "--system-prompt", "You are a careful programmer.", "--output-format", "stream-json", "--verbose", "--effort", a.effort]
        p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=w, timeout=900, env={**os.environ, "PATH": f"{d / 'bin'}:{os.environ['PATH']}", "PYTHONDONTWRITEBYTECODE": "1"})
        ev = [json.loads(l) for l in p.stdout.splitlines() if l.startswith("{")]; r = next((e for e in ev if e.get("type") == "result"), {})
        steps = [{"tool": c["name"], "input": c["input"]} for e in ev if e.get("type") == "assistant" for c in e["message"]["content"] if c["type"] == "tool_use"]
        end = (w / name).read_text() if (w / name).exists() else ""
        if arm == "python":
            got = run(end, x["calls"]); bad = next((f"{c} gives {g}" for c, g, v in zip(x["calls"], got, x["answers"]) if g[0] == "!" or not same(g, v)), "")
        else: bad = brief(end.split("\n", 1)[1] if end else "", x["calls"], x["answers"])
    m = list(r.get("modelUsage", {}).values()); s = lambda n: sum(v.get(n, 0) for v in m)
    out = {"kind": "agent", "model": a.model, "effort": a.effort, "arm": arm, "module": k, "item": i, "rep": rep, "passed": not bad and bool(r), "error": bad, "prompt": prompt, "turns": r.get("num_turns"), "cost_usd": r.get("total_cost_usd"),
           "usage": {"input": s("inputTokens"), "cache_read": s("cacheReadInputTokens"), "cache_write": s("cacheCreationInputTokens"), "output": s("outputTokens")}, "steps": clean(steps), "reply": clean(r.get("result")), "final": end}
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
def score(dirs):
    rs = [json.loads(f.read_text()) for d in dirs for f in sorted((HERE / "runs" / d).glob("agent-*.json"))]
    for model in sorted({r["model"] for r in rs}):
        by = collections.defaultdict(lambda: collections.defaultdict(list))
        for r in rs:
            if r["model"] == model: by[r["arm"]][r["module"], r["item"]].append(r)
        tot = lambda r: sum(r["usage"].values()); fresh = lambda r: r["usage"]["input"] + r["usage"]["cache_write"] + r["usage"]["output"]
        print(f"\nagent {model}: means per task\n  {'arm':8} runs passed  turns  total tokens  not cached  output  cost USD")
        for arm, t in by.items():
            v = [r for xs in t.values() for r in xs]; print(f"  {arm:8} {len(v):4} {sum(r['passed'] for r in v):6} {st.mean(r['turns'] or 0 for r in v):6.1f} {st.mean(map(tot, v)):13.0f} {st.mean(map(fresh, v)):11.0f} {st.mean(r['usage']['output'] for r in v):7.0f} {st.mean(r['cost_usd'] or 0 for r in v):9.4f}")
        for what, g in (("total tokens", tot), ("not cached", fresh), ("output", lambda r: r["usage"]["output"])):
            keys = sorted(set(by["brief"]) & set(by["python"])); d = [math.log(st.mean(map(g, by["brief"][q])) / st.mean(map(g, by["python"][q]))) for q in keys]
            if len(d) < 2: continue
            rnd = random.Random(1); m = sorted(st.mean(rnd.choices(d, k=len(d))) for _ in range(10000)); pc = lambda x: 100 * (math.exp(x) - 1)
            print(f"  brief against python, paired by task, {what}: {pc(st.mean(d)):+.1f}%, 95% interval {pc(m[250]):+.1f}% to {pc(m[9749]):+.1f}%, lower on {sum(x < 0 for x in d)} of {len(d)}")
if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("cmd"); p.add_argument("group", nargs="+"); p.add_argument("--dir", default="a1"); p.add_argument("--model", default="sonnet"); p.add_argument("--reps", default="0"); p.add_argument("--effort", default="low"); p.add_argument("--jobs", type=int, default=6); a = p.parse_args()
    if a.cmd == "score": score(a.group)
    else:
        lo, _, hi = a.reps.partition("-"); todo = [(arm, k, i, src, x, rep) for rep in range(int(lo), int(hi or lo) + 1) for _, k, i, src, x in jobs(a.group[0], ["change"]) for arm in ("python", "brief")]
        with cf.ThreadPoolExecutor(a.jobs) as ex:
            for f in cf.as_completed([ex.submit(trial, a, *j) for j in todo]): f.result()
