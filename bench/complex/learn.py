#!/usr/bin/env python3
"""Practice before an exam. One agent writes several modules with their hidden tests at hand, then notes for others.

  learn.py run [--model M] [--lang python,brief] [--reps 0-1] [--topics a,b]     sessions go to runs/DIR, notes to learn/
  learn.py cost DIR [EXAM]                                                      what the sessions cost, and after how many programs of the exam it is earned back

The command `check` in the box only asks. The hidden tests and what runs them stay outside."""
import argparse, concurrent.futures as cf, json, os, pathlib, re, statistics as st, subprocess, sys, tempfile, threading
sys.dont_write_bytecode = True
from agent import ALLOW
from create import DIR, TEXT
from modules import run, same
from private import clean
from run import BAIFAI, BOX, HERE, MODELS, outside
# Where the agents of the second held-out trial needed most steps, in either language.
TOPICS = "query,sheet,regexp,hotel,recur,train,jason,asm"
LIMIT = 300
ASK = """You practise writing modules in {lang}, so that others can learn from it. Write these {n} modules one after another. When one is done, run the shell command `check NAME`, such as `check {first}`. It was made for this exercise, runs hidden tests on that file in this directory, takes a few seconds and prints what differs. Go on to the next module when it prints ok.{how}

When all are done, reply with only notes for another programmer: at most {limit} words. They will write one other module of this kind, in the same way and with the same tools, but without `check` and without having seen any of this. The notes should help them get it right the first time, with as few commands and as little text as possible. Their module will be about something else, so details of these modules are of no use to them. Write only what they would not do anyway.

{specs}"""
def check(lang, f, x):
    if not f.exists(): return f"{f.name} does not exist"
    src = f.read_text()
    if lang == "python":
        try: got = run(src, x["calls"])
        except Exception as e: return repr(e)[:300]
    else:
        p = subprocess.run([BAIFAI, "try", str(f)], input="".join(f">>> {c}\n" for c in x["calls"]), capture_output=True, text=True, timeout=300)
        got = p.stdout.splitlines()
        if len(got) != len(x["calls"]): return (p.stdout + p.stderr)[:700]
    def right(g, v):
        try: return g[0] != "!" and same(g, v)
        except (ValueError, SyntaxError): return False
    bad = [f"{c} gives {g}, not {v}" for c, g, v in zip(x["calls"], got, x["answers"]) if not right(g, v)]
    return "ok" if not bad else f"{len(bad)} of {len(x['calls'])} differ\n" + "\n".join(b[:700] for b in bad[:3])
def session(a, lang, rep):
    f = HERE / "runs" / a.dir / f"learn-{a.model}-{lang}-{rep}.json"; ks = a.topics.split(",")
    if f.exists(): return
    end = ".py" if lang == "python" else ".bfc"; X = {k: json.loads((DIR / f"{k}.json").read_text()) for k in ks}
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d).resolve(); w = d / "work"; w.mkdir(); (d / "bin").mkdir(); (d / "ask").mkdir(); (d / "bin/baifai").symlink_to(outside())
        c = d / "bin/check"; c.write_text(f'#!/bin/sh\na="{d}/ask/${{1%.*}}"; rm -f "$a.out"; : > "$a.ask"\nwhile [ ! -e "$a.out" ]; do sleep 0.1; done\ncat "$a.out"\n'); c.chmod(0o755)
        over = threading.Event()
        def answer():
            while not over.wait(0.1):
                for q in (d / "ask").glob("*.ask"):
                    q.unlink(); t = check(lang, w / (q.stem + end), X[q.stem]) if q.stem in X else f"no such module: one of {' '.join(ks)}"
                    (d / "ask/tmp").write_text(t + "\n"); (d / "ask/tmp").rename(q.with_suffix(".out"))
        threading.Thread(target=answer, daemon=True).start()
        prompt = ASK.format(lang="Python" if lang == "python" else "BAIFAI", n=len(ks), first=ks[0], how=TEXT[lang].format(file="NAME" + end), limit=LIMIT, specs="\n\n".join(f"## {k}{end}\n{X[k]['spec']}" for k in ks))
        cmd = [*BOX, "claude", "-p", "--model", MODELS[a.model], "--safe-mode", "--no-session-persistence", "--tools", "Bash,Read,Edit,Write", "--allowedTools", *ALLOW, "Bash(check:*)", "--system-prompt", "You are a careful programmer.", "--output-format", "stream-json", "--verbose", "--effort", a.effort]
        try: out = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=w, timeout=3600, env={**os.environ, "BAIFAI": str(BAIFAI), "PATH": f"{d / 'bin'}:{os.environ['PATH']}", "PYTHONDONTWRITEBYTECODE": "1"}).stdout
        except subprocess.TimeoutExpired as e: out = (e.stdout or b"").decode()
        over.set()
        ev = [json.loads(l) for l in out.splitlines() if l.startswith("{") and l.endswith("}")]; r = next((e for e in ev if e.get("type") == "result"), {})
        steps = [{"tool": c["name"], "input": c["input"]} if c["type"] == "tool_use" else {"result": c.get("content")} for e in ev if e.get("type") in ("assistant", "user") for c in e["message"]["content"] if isinstance(c, dict) and c.get("type") in ("tool_use", "tool_result")]
        done = {k: check(lang, w / f"{k}{end}", X[k])[:300] for k in ks}
    m = list(r.get("modelUsage", {}).values()); s = lambda n: sum(v.get(n, 0) for v in m); notes = clean(r.get("result") or "")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"kind": "learn", "model": a.model, "effort": a.effort, "lang": lang, "rep": rep, "checks": done, "prompt": prompt, "turns": r.get("num_turns"), "cost_usd": r.get("total_cost_usd"),
        "usage": {"input": s("inputTokens"), "cache_read": s("cacheReadInputTokens"), "cache_write": s("cacheCreationInputTokens"), "output": s("outputTokens")}, "words": len(notes.split()), "notes": notes, "steps": clean(steps)}, indent=1, ensure_ascii=False) + "\n")
    if notes and not a.dry:
        # Notes over the limit lose what is beyond it.
        cut = re.match(rf"(?:\s*\S+){{0,{LIMIT}}}", notes).group(0); (HERE / "learn").mkdir(exist_ok=True); (HERE / "learn" / f"{a.model}-{lang}-{rep}.md").write_text(cut.strip() + "\n")
    print(a.model, lang, rep, "right:", sum(v == "ok" for v in done.values()), "of", len(ks), "turns:", r.get("num_turns"), "words:", len(notes.split()), flush=True)
if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("cmd"); p.add_argument("dirs", nargs="*"); p.add_argument("--dir", default="learn"); p.add_argument("--model", default="sonnet"); p.add_argument("--lang", default="python,brief"); p.add_argument("--reps", default="0-1"); p.add_argument("--topics", default=TOPICS); p.add_argument("--effort", default="low"); p.add_argument("--dry", action="store_true"); a = p.parse_args()
    if a.cmd == "cost":
        for f in sorted((HERE / "runs" / a.dirs[0]).glob("learn-*.json")):
            r = json.loads(f.read_text()); u = r["usage"]; print(f"{f.stem[6:]:18} right {sum(v == 'ok' for v in r['checks'].values())} of {len(r['checks'])}, turns {r['turns']}, total {sum(u.values())}, not cached {sum(u.values()) - u['cache_read']}, output {u['output']}, words {r['words']}")
        if len(a.dirs) > 1:
            L = [json.loads(f.read_text()) for f in (HERE / "runs" / a.dirs[0]).glob("learn-*.json")]; E = [json.loads(f.read_text()) for f in (HERE / "runs" / a.dirs[1]).glob("create-*.json")]
            tot = lambda r: sum(r["usage"].values()); E = [r for r in E if tot(r)]
            for m in MODELS:
                mean = lambda arm: st.mean(tot(r) for r in E if r["model"] == m and r["arm"] == arm); cost = {l: st.mean(tot(r) for r in L if r["model"] == m and r["lang"] == l) for l in ("python", "brief")}
                for what, new, old, paid in (("brief-notes against brief", "brief-notes", "brief", cost["brief"]), ("python-notes against python", "python-notes", "python", cost["python"]), ("brief-notes against python", "brief-notes", "python", cost["brief"]), ("brief-notes against python-notes", "brief-notes", "python-notes", cost["brief"] - cost["python"])):
                    s = mean(old) - mean(new); print(f"{m} {what}: {s:+.0f} tokens saved per program, practice cost {paid:.0f}: " + ("no saving to earn it back" if s <= 0 else f"earned back after {max(0, paid) / s:.1f} programs"))
        sys.exit()
    lo, _, hi = a.reps.partition("-"); jobs = [(l, k) for l in a.lang.split(",") for k in range(int(lo), int(hi or lo) + 1)]
    with cf.ThreadPoolExecutor(4) as ex: list(ex.map(lambda j: session(a, *j), jobs))
