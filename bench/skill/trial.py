#!/usr/bin/env python3
"""How should an agent in another project get the language guide? Every attempt is kept, failures included.

  trial.py build                                     `baifai` with `baifai guide`, for all arms
  trial.py run dev|held --dir D [--model M,M] [--reps 0-1] [--arm A,B]
  trial.py score D [D ...]
  trial.py other --dir D [--model M]     does the skill stay out of work that isn't BAIFAI?

The arms get the same task, `baifai` and tools, in an empty project. They differ only in how they learn of the guide:
  link      AGENTS.md names the web address of the guide
  command   AGENTS.md names `baifai guide`
  skill     no AGENTS.md; the skill (SKILL.md beside this file) is installed in .claude/skills
  skill-web the same, but this `baifai` has no `guide`, like the one on main today, so the skill falls back to the web address
Tasks, reference answers and hidden cases are those of bench/complex (oracle.py).
The `baifai` of the trial is target/release/baifai with target/baifai/rebuilt.bf. A script in front of it sends `baifai guide` to
toolchain/guide.bfc, compiled to a program, because the command written in BAIFAI that links the module isn't on main yet."""
import argparse, collections, concurrent.futures as cf, copy, hashlib, json, math, os, pathlib, random, shutil, statistics as st, subprocess, sys, tempfile
sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "bench/complex"))
import oracle
from private import clean
from run import BOX, MODELS, TASKS, TYPES, lisp, parse_type
LIBRARY = ROOT.parents[2] / "baifai-library" if ROOT.parent.name != "worktrees" else ROOT.parents[3] / "baifai-library"
BOX = [*BOX[:2], BOX[2] + f'(deny file-read* (subpath "{LIBRARY}"))']
RULE = "This project has BAIFAI code (`.bfc`, `.bfp`). Before you read or write it, {}. Check it with `baifai build-total FILE.bfc FILE.bf --json`.\n"
RULES = {"link": RULE.format("read the language guide: https://baifai.dev/docs/guide.txt"), "command": RULE.format("read the language guide: run `baifai guide` alone, so that it isn't cut off")}
ASK = ("Write {k}.bfc in BAIFAI: this function and tests of it.\n\n{spec}\n\nIts signature is `fn {k}({args})->{result}`. Check it with the installed `baifai`. "
       "When it works, reply with one word: proven if the strict gate has proven it, otherwise tested.")
TOOLS = ["Bash", "Read", "Edit", "Write", "WebFetch", "Skill"]
# The reference answers are public on GitHub.
DENY = ["Bash(*github*)", "WebFetch(domain:github.com)", "WebFetch(domain:raw.githubusercontent.com)", "WebFetch(domain:api.github.com)"]
ALLOW = ["Read", "Edit", "Write", "Skill", "WebFetch(domain:baifai.dev)"] + [f"Bash({c}:*)" for c in ("baifai", "curl", "python3", "cat", "grep", "sed", "head", "tail", "ls", "wc", "awk", "tr", "cut", "sort", "printf", "echo", "mkdir", "mktemp", "diff", "cd", "for", "tee", "jq", "find", "file", "which", "cp", "mv", "touch", "uniq", "xxd", "test", "true", "time")]


BUILT = ROOT / "target/skill"


def build():
    BUILT.mkdir(parents=True, exist_ok=True); source = BUILT / "guide.bfc"; module = BUILT / "guide.bf"
    source.write_text((ROOT / "toolchain/guide.bfc").read_text().replace("@GUIDE@", (ROOT / "docs/GUIDE.md").read_bytes().hex()) + (HERE / "guide_main.bfc").read_text())
    subprocess.run([ROOT / "target/release/baifai", "self-build", source, module, "--compiler", ROOT / "target/baifai/rebuilt.bf", "--cross-check", "--max-steps", "9000000000", "--json"], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([ROOT / "target/dripstone/native", module, ROOT / "target/dripstone/native_rt.bf", BUILT / "guide"], check=True); (BUILT / "guide").chmod(0o755)
    whole = subprocess.run([BUILT / "guide", "all"], capture_output=True, check=True).stdout
    if whole != (ROOT / "docs/GUIDE.md").read_bytes(): raise SystemExit("the program doesn't print docs/GUIDE.md")
    print("built:", outside())


def outside():
    """`baifai` where an agent in the box can read it."""
    parts = {"baifai-program": ROOT / "target/release/baifai", "compiler.bf": ROOT / "target/baifai/rebuilt.bf", "baifai-guide": BUILT / "guide"}
    d = pathlib.Path(tempfile.gettempdir()) / ("baifai-guide-trial-" + hashlib.sha256(b"".join(f.read_bytes() for f in parts.values())).hexdigest()[:12]); f = d / "baifai"
    if not f.exists():
        d.mkdir(exist_ok=True)
        for name, part in parts.items(): shutil.copy(part, d / name)
        new = d / "new"; new.write_text(f'#!/bin/sh\nif [ "$1" = guide ]; then shift; exec {d}/baifai-guide "$@"; fi\nBAIFAI_COMPILER={d}/compiler.bf exec {d}/baifai-program "$@"\n'); new.chmod(0o755)
        without = d / "baifai-without"; without.write_text(f'#!/bin/sh\nBAIFAI_COMPILER={d}/compiler.bf exec {d}/baifai-program "$@"\n'); without.chmod(0o755); new.rename(f)
    return f


def baifai(*args, seconds=120):
    p = subprocess.run([outside(), *map(str, args), "--json", "--no-cache"], capture_output=True, text=True, timeout=seconds)
    return json.loads(p.stdout[p.stdout.index("{"):])


def grade(k, source):
    """("" or what is wrong, is it proven?)"""
    if not source: return "no file", False
    ins, (res,) = map(parse_type, TYPES[k]); cases = oracle.cases(k)
    tests = [f"test hidden_{i} eff(diverge):(assert (== (@{k} {' '.join(lisp(v, t) for v, t in zip(c, ins))}) {lisp(oracle.FN[k](*copy.deepcopy(c)), res)}))" for i, c in enumerate(cases)]
    with tempfile.TemporaryDirectory() as d:
        f = pathlib.Path(d) / "a.bfc"; out = f.with_suffix(".bf")
        try:
            f.write_text(source); proven = baifai("build-total", f, out).get("success", False)
            f.write_text(source.rstrip() + "\n" + "\n".join(tests) + "\n"); r = baifai("assemble", f, out)
            if not r["success"]: return "; ".join(f"{x['code']}: {x['message']}" for x in r["diagnostics"][:3])[:400], proven
            r = baifai("run", out, "--max-steps", 50000000, "--max-depth", 4000)
        except (subprocess.TimeoutExpired, ValueError) as e: return repr(e)[:200], False
    done = {t["name"].split(".")[-1]: t["status"] for t in r.get("tests", [])}
    bad = [i for i in range(len(cases)) if done.get(f"hidden_{i}") != "passed"]
    return (f"{len(bad)} of {len(cases)} hidden cases fail, first {cases[bad[0]]!r}"[:400] if bad else ""), proven


def agent(a, model, prompt, arm, name):
    """Run one agent in a new project; return its record and the file it leaves."""
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d).resolve(); w = d / "work"; w.mkdir(); (d / "bin").mkdir(); (d / "bin/baifai").symlink_to(outside().with_name("baifai-without" if arm == "skill-web" else "baifai"))
        if arm in RULES: (w / "AGENTS.md").write_text(RULES[arm])
        if arm.startswith("skill"): (w / ".claude/skills/baifai").mkdir(parents=True); shutil.copy(HERE / "SKILL.md", w / ".claude/skills/baifai/SKILL.md")
        cmd = [*BOX, "claude", "-p", "--model", MODELS[model], "--setting-sources", "project", "--strict-mcp-config", "--no-session-persistence", "--tools", ",".join(TOOLS), "--allowedTools", *ALLOW, "--disallowedTools", *DENY,
               "--permission-mode", "acceptEdits", "--append-system-prompt", "You work without a person to ask.", "--output-format", "stream-json", "--verbose", "--effort", a.effort]
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "BAIFAI"))}
        try: out = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=w, timeout=a.seconds, env={**env, "PATH": f"{d / 'bin'}:{os.environ['PATH']}", "PYTHONDONTWRITEBYTECODE": "1"}).stdout
        except subprocess.TimeoutExpired as e: out = (e.stdout or b"").decode()
        end = (w / name).read_text() if (w / name).exists() else ""
    ev = [json.loads(l) for l in out.splitlines() if l.startswith("{") and l.endswith("}")]; r = next((e for e in ev if e.get("type") == "result"), {})
    steps = [{"tool": c["name"], "input": c["input"]} if c["type"] == "tool_use" else {"result": c.get("content")} for e in ev if e.get("type") in ("assistant", "user") and isinstance(e["message"]["content"], list)
             for c in e["message"]["content"] if isinstance(c, dict) and c.get("type") in ("tool_use", "tool_result")]
    m = list(r.get("modelUsage", {}).values()); s = lambda n: sum(v.get(n, 0) for v in m)
    return {"model": model, "effort": a.effort, "arm": arm, "prompt": prompt, "turns": r.get("num_turns"), "cost_usd": r.get("total_cost_usd"), "seconds": round((r.get("duration_ms") or 0) / 1000),
            "usage": {"input": s("inputTokens"), "cache_read": s("cacheReadInputTokens"), "cache_write": s("cacheCreationInputTokens"), "output": s("outputTokens"), "thinking": s("thinkingTokens")},
            "steps": clean(steps), "reply": clean(r.get("result"))}, end


def reached(r):
    """How the agent got the guide."""
    calls = [json.dumps(s["input"]) if s["tool"] == "Bash" else s["tool"] + json.dumps(s["input"]) for s in r["steps"] if "tool" in s]
    return "+".join(n for n, t in (("skill", 'Skill{"skill": "baifai'), ("command", "baifai guide"), ("curl", "baifai.dev/docs/guide"), ("webfetch", 'WebFetch{"url": "https://baifai.dev')) if any(t in c and (n != "curl" or "curl" in c) for c in calls)) or "nothing"


def trial(a, model, arm, k, rep):
    f = HERE / "runs" / a.dir / f"{model}-{arm}-{k}-{rep}.json"
    if f.exists(): return
    args, result = TYPES[k]
    r, end = agent(a, model, ASK.format(k=k, spec=TASKS[k], args=args, result=result), arm, f"{k}.bfc")
    bad, proven = grade(k, end)
    r = {"task": k, "rep": rep, "passed": not bad and bool(r["turns"]), "proven": proven, "error": bad, **r, "guide": reached(r), "looked_at_github": any("github" in json.dumps(s["input"]) for s in r["steps"] if "tool" in s and s["tool"] in ("Bash", "WebFetch")), "final": end}
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n")
    print(model, arm, k, rep, "PASS" if r["passed"] else "FAIL", "proven" if proven else "tested", f"says {(r['reply'] or '')[:30]!r}", r["turns"], "turns", sum(r["usage"][x] for x in ("input", "cache_read", "cache_write", "output")), "tokens", r["cost_usd"], "USD", r["guide"], bad[:120], flush=True)


OTHER = {"py": ("Write fizz.py with a function fizz(n) that returns the FizzBuzz words from 1 to n as a list. Check it, then reply with only: done.", "fizz.py"),
         "lisp": ("Write sum.lisp in Common Lisp: a function that adds up a list of integers without overflow. Reply with only: done.", "sum.lisp"),
         "proof": ("Is this Rust function free of overflow for every input? fn mid(a: u32, b: u32) -> u32 { a / 2 + b / 2 } Answer yes or no.", "none")}


def score(dirs):
    rs = [json.loads(f.read_text()) for d in dirs for f in sorted((HERE / "runs" / d).glob("*.json"))]
    rs = [r for r in rs if r["task"] in TASKS]
    tot = lambda r: sum(r["usage"][x] for x in ("input", "cache_read", "cache_write", "output")); fresh = lambda r: tot(r) - r["usage"]["cache_read"]; cost = lambda r: r["cost_usd"]
    # A run that was stopped has no usage. It counts as failed, and as costly as the dearest run of its model.
    for r in [r for r in rs if not tot(r)]:
        worst = max((x for x in rs if x["model"] == r["model"]), key=tot); r["usage"], r["cost_usd"] = worst["usage"], worst["cost_usd"]
        print(f"no usage recorded: {r['model']} {r['arm']} {r['task']} {r['rep']}, counted as {tot(r)} tokens")
    for model in [*sorted({r["model"] for r in rs}), "all"]:
        by = collections.defaultdict(lambda: collections.defaultdict(list))
        for r in rs:
            if model in (r["model"], "all"): by[r["arm"]][r["model"], r["task"]].append(r)
        print(f"\n{model}\n  {'arm':9} runs passed proven false claims  turns  total tokens  not cached  output  cost USD  tokens per pass")
        for arm in ("link", "command", "skill", "skill-web"):
            v = [r for xs in by[arm].values() for r in xs]
            if not v: continue
            false = sum(("proven" in (r["reply"] or "").lower() and not r["proven"]) for r in v); ok = sum(r["passed"] for r in v)
            print(f"  {arm:9} {len(v):4} {ok:6} {sum(r['proven'] for r in v):6} {false:12} {st.mean(r['turns'] or 0 for r in v):6.1f} {st.mean(map(tot, v)):13,.0f} {st.mean(map(fresh, v)):11,.0f} {st.mean(r['usage']['output'] for r in v):7,.0f} {st.mean(map(cost, v)):9.4f}  " + (f"{sum(map(tot, v)) / ok:,.0f}" if ok else "none passed")
                  + "  guide: " + ", ".join(f"{n} {c}" for n, c in collections.Counter(r["guide"] for r in v).most_common()))
        for arm in ("command", "skill", "skill-web"):
            for what, g in (("total tokens", tot), ("not cached", fresh), ("cost", cost)):
                keys = sorted(set(by[arm]) & set(by["link"])); d = [math.log(st.mean(map(g, by[arm][q])) / st.mean(map(g, by["link"][q]))) for q in keys]
                if len(d) < 2: continue
                # Tasks are drawn, with all models on a task together.
                tasks = sorted({q[1] for q in keys}); of = {t: [x for q, x in zip(keys, d) if q[1] == t] for t in tasks}
                rnd = random.Random(1); m = sorted(st.mean(x for t in rnd.choices(tasks, k=len(tasks)) for x in of[t]) for _ in range(10000)); pc = lambda x: 100 * (math.exp(x) - 1)
                print(f"  {arm} against link, paired by task, {what}: {pc(st.mean(d)):+.1f}%, 95% interval {pc(m[250]):+.1f}% to {pc(m[9749]):+.1f}%, lower on {sum(x < 0 for x in d)} of {len(d)}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("cmd"); p.add_argument("group", nargs="*"); p.add_argument("--dir", default="pilot"); p.add_argument("--model", default="sonnet"); p.add_argument("--reps", default="0")
    p.add_argument("--arm", default="link,command,skill,skill-web"); p.add_argument("--effort", default="low"); p.add_argument("--jobs", type=int, default=6); p.add_argument("--seconds", type=int, default=1200); a = p.parse_args()
    if a.cmd == "score": score(a.group); sys.exit()
    if a.cmd == "build": build(); sys.exit()
    outside()
    lo, _, hi = a.reps.partition("-"); reps = range(int(lo), int(hi or lo) + 1); models = a.model.split(",")
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        if a.cmd == "other":
            def other(model, k):
                f = HERE / "runs" / a.dir / f"{model}-other-{k}.json"
                if f.exists(): return
                r, end = agent(a, model, OTHER[k][0], "skill", OTHER[k][1]); r = {"task": "other-" + k, **r, "guide": reached(r), "final": end}
                f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n"); print(model, k, "guide:", r["guide"], r["turns"], "turns", flush=True)
            jobs = [ex.submit(other, m, k) for m in models for k in OTHER]
        else:
            tasks = {"dev": oracle.DEV, "held": oracle.HELD}.get(a.group[0]) or a.group[0].split(",")
            jobs = [ex.submit(trial, a, m, arm, k, rep) for rep in reps for k in tasks for m in models for arm in a.arm.split(",")]
        for f in cf.as_completed(jobs): f.result()
