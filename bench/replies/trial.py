#!/usr/bin/env python3
"""Do agents need fewer attempts with the replies of the `baifai` command written in BAIFAI than with those of the Rust one? A test harness.

  trial.py build                                         both commands, the compiler and the guide, where an agent in the box can read them
  trial.py check                                         do the hidden calls reach a program with each signature?
  trial.py run dev|held|A,B --dir D [--model M,M] [--reps 0-1] [--arm old,new]
  trial.py score D [D ...]                               reads runs/D/*.json only

Both arms get the same task, guide, tools and verdicts. Only the replies differ: `old` is target/release/baifai, `new` is target/cli/baifai.
A script in front of the command keeps each call: its arguments, the reply and the file as it was. The agent doesn't see that.
The tasks are functions of the modules in bench/complex/short/tasks, whose hidden calls and answers were agreed on by two models."""
import argparse, ast, collections, concurrent.futures as cf, difflib, functools, hashlib, json, math, os, pathlib, random, re, shutil, statistics as st, subprocess, sys, tempfile
sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "bench/complex"), str(ROOT / "bench/skill")]
import trial as skill
from private import clean
from run import MODELS, parse_type, tname
TASKS = ROOT / "bench/complex/short/tasks"
PROGRAMS = {"old": ROOT / "target/release/baifai", "new": ROOT / "target/cli/baifai"}
LINE, SHIFTS, EVENTS, ITEMS = "(* [S] [I] [S]) {S I}", "[(* S I I)]", "[I] [(* I I)] I [(* I S S)]", "[(* S I S)]"
BOOK = "{S (* I %s)}" % ITEMS
SIGNATURES = {  # chosen before any run: the second and third function of each module
 "dev": {"library.process": ("{S S} [(* I S S S)]", "(* [S] {S I} {S [S]})"), "tiles.is_solved": ("S", "B"), "ledger.balances": ("[(* S [(* S S I)])] B", "{S I}")},
 "held": {"parking.log": (EVENTS, "[S]"), "parking.summary": (EVENTS, "(* {I I} [I] [S])"), "shift.conflicts": (SHIFTS + " I", "[(* S S I I)]"), "shift.uncovered": (SHIFTS + " I I I", "[(* I I I)]"),
          "votes.count_rounds": ("[S] {S I}", "[(* {S I} I S)]"), "votes.final_order": ("[S] {S I}", "? [S]"), "robot.run_robot": ("[S] S", "(* I I S I {S I})"), "robot.way_home": ("[S] S", "? S"),
          "recipes.shopping": (f"{BOOK} [(* S I)] {ITEMS}", "[S]"), "recipes.cookable": (f"{BOOK} {ITEMS}", "[(* S I)]"), "bus.next_departure": (LINE + " S S", "? (* S S I)"), "bus.travel": (f"{LINE} {LINE} S S S S", "? (* S S S S I)"),
          "cards.points_left": ("[S] [[S]]", "I"), "cards.best_laydown": ("[S]", "(* [[S]] [S] I)"), "brackets.evaluate": ("S {S I}", "I"), "brackets.tidy": ("S", "S")}}
ALL = {**SIGNATURES["dev"], **SIGNATURES["held"]}
RULE = ("This project has BAIFAI code (`.bfc`, `.bfp`). Before you read or write it, read the language guide: run `baifai guide` alone, so that it isn't cut off. "
        "Check it with `baifai build-total FILE.bfc FILE.bf --json`.\n")
ASK = ("{spec}\n\nWrite only the function `{name}` of this module, in BAIFAI, with tests of it, in the file {name}.bfc. Its signature is\n\nfn {name}({args})->{result}\n\n"
       "Where the text says that the function fails, it returns `err` with any text.{nothing} "
       "The strict gate has to accept the file: `baifai build-total {name}.bfc {name}.bf --json` must answer with \"success\":true. Work until it does, then reply with one word: accepted. If you have to give up, reply: refused.")


def signature(k):
    """arguments, whether the result may be nothing, its type"""
    args, result = ALL[k]
    return args, result.startswith("? "), result.removeprefix("? ")


def result_type(k):
    _, maybe, t = signature(k)
    return f"(+ S (+ () {t}))" if maybe else f"(+ S {t})"


def prompt(k):
    module, name = k.split(".")
    return ASK.format(spec=json.loads((TASKS / f"{module}.json").read_text())["spec"], name=name, args=signature(k)[0], result=result_type(k), nothing=" Where it returns nothing, that is `none` within `ok`." if signature(k)[1] else "")


def pairs(a, b):
    if len(a) != len(b): raise ValueError(f"{len(a)} against {len(b)}: {a} {b}")
    return zip(a, b)


def literal(v, t):
    if t == "S": return json.dumps(v, ensure_ascii=False)
    if t == "I": return str(int(v))
    if t == "B": return "true" if v else "false"
    if t[0] == "list": return f"(list_new {tname(t[1])})" if not v else f"(list {tname(t[1])} {' '.join(literal(x, t[1]) for x in v)})"
    if t[0] == "tup": return f"(tup {' '.join(literal(x, u) for x, u in pairs(v, t[1]))})"
    e = f"(map_new {tname(t[1])} {tname(t[2])})"
    for a, b in dict(v).items(): e = f"(map_put {e} {literal(a, t[1])} {literal(b, t[2])})"
    return e


def hidden(k):
    """tests with the calls of this function: the answer, or that it fails"""
    module, name = k.split("."); m = json.loads((TASKS / f"{module}.json").read_text()); args, maybe, result = signature(k); full, (res,) = result_type(k), parse_type(result)
    out = []
    for call, (kind, answer) in pairs(m["calls"], m["answers"]):
        tree = ast.parse(call, mode="eval").body
        if tree.func.id != name: continue
        given = " ".join(literal(ast.literal_eval(a), t) for a, t in pairs(tree.args, parse_type(args)))
        if kind == "fails": out.append(f"(assert (match (@{name} {given}) ((e) true) ((v) false)))"); continue
        v = ast.literal_eval(answer); want = literal(v, res) if v is not None else ""
        if maybe: want = f"(some (+ () {result}) {want})" if v is not None else f"(none (+ () {result}))"
        out.append(f"(assert (== (@{name} {given}) (ok {full} {want})))")
    return [f"test hidden_{i} eff(diverge):{t}" for i, t in enumerate(out)]


@functools.lru_cache
def place():
    """both commands with their compiler and the guide, outside the repository"""
    parts = {"baifai-old": PROGRAMS["old"], "baifai-new": PROGRAMS["new"], "compiler.bf": ROOT / "target/baifai/rebuilt.bf", "baifai-guide": skill.BUILT / "guide"}
    d = pathlib.Path(tempfile.gettempdir()) / ("baifai-replies-trial-" + hashlib.sha256(b"".join(f.read_bytes() for f in parts.values())).hexdigest()[:12])
    if not (d / "ready").exists():
        d.mkdir(exist_ok=True)
        for name, part in parts.items(): shutil.copy(part, d / name)
        (d / "ready").touch()
    return d


KEEPER = """#!/bin/zsh -f
zmodload zsh/datetime
if [[ $1 == guide ]]; then shift; exec {place}/baifai-guide "$@"; fi
d={log}/$EPOCHREALTIME-$$; mkdir $d
print -rN -- "$@" > $d/argv
for a in "$@"; do [[ $a == *.bfc && -f $a ]] && cp $a $d/source; done
BAIFAI_COMPILER={place}/compiler.bf {place}/baifai-{arm} "$@" > $d/out 2> $d/err
c=$?
print $c $EPOCHREALTIME > $d/end
cat $d/out; cat $d/err >&2
exit $c
"""


def command(arm, *args, seconds=600):
    p = subprocess.run([place() / f"baifai-{arm}", *map(str, args)], capture_output=True, text=True, timeout=seconds, env={**os.environ, "BAIFAI_COMPILER": str(place() / "compiler.bf")})
    return json.loads(p.stdout[p.stdout.index("{"):])


def grade(k, source):
    """what the strict gate says to the file, for both commands, and which hidden calls give a wrong answer"""
    if not source: return {"accepted": False, "agree": True, "wrong": "no file"}
    with tempfile.TemporaryDirectory() as d:
        f = pathlib.Path(d) / "a.bfc"; out = f.with_suffix(".bf"); f.write_text(source)
        try: gate = {arm: command(arm, "build-total", f, out, "--json", "--no-cache").get("success", False) for arm in PROGRAMS}
        except (subprocess.TimeoutExpired, ValueError) as e: return {"accepted": False, "agree": True, "wrong": repr(e)[:200]}
        r = {"accepted": gate["new"], "agree": gate["old"] == gate["new"]}; tests = hidden(k)
        try:
            f.write_text(source.rstrip() + "\n" + "\n".join(tests) + "\n"); a = command("old", "assemble", f, out, "--json", "--no-cache")
            if not a["success"]: return {**r, "wrong": "; ".join(f"{x['code']}: {x['message']}" for x in a["diagnostics"][:3])[:400]}
            done = {t["name"].split(".")[-1]: t["status"] for t in command("old", "run", out, "--max-steps", 50000000, "--max-depth", 4000, "--json", "--no-cache").get("tests", [])}
        except (subprocess.TimeoutExpired, ValueError) as e: return {**r, "wrong": repr(e)[:200]}
    bad = [i for i in range(len(tests)) if done.get(f"hidden_{i}") != "passed"]
    return {**r, "wrong": f"{len(bad)} of {len(tests)} hidden calls: {tests[bad[0]]}"[:400] if bad else ""}


def calls(log):
    """each call that the script kept, in order; files as the change from the last one"""
    out, last = [], ""
    for d in sorted(log.iterdir(), key=lambda d: float(d.name.rsplit("-", 1)[0])):
        argv = (d / "argv").read_text().rstrip("\0").split("\0"); reply = (d / "out").read_text(errors="replace") + (d / "err").read_text(errors="replace")
        end = (d / "end").read_text().split() if (d / "end").exists() else ["killed", d.name.rsplit("-", 1)[0]]
        r = {"argv": argv, "exit": end[0], "seconds": round(float(end[1]) - float(d.name.rsplit("-", 1)[0]), 2), "bytes": len(reply.encode()), "codes": dict(collections.Counter(re.findall(r'"code":\s*"(E_\w+)"', reply)))}
        if (d / "source").exists():
            s = (d / "source").read_text(errors="replace")
            if s != last: r["file"] = "".join(difflib.unified_diff(last.splitlines(True), s.splitlines(True), n=0)); last = s
        out.append(r)
    return out


def agent(a, model, k, arm):
    name = k.split(".")[1]
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d).resolve(); w = d / "work"; w.mkdir(); (d / "bin").mkdir(); (d / "kept").mkdir()
        script = d / "bin/baifai"; script.write_text(KEEPER.format(place=place(), log=d / "kept", arm=arm)); script.chmod(0o755); (w / "AGENTS.md").write_text(RULE)
        cmd = [*skill.BOX, "claude", "-p", "--model", MODELS[model], "--setting-sources", "project", "--strict-mcp-config", "--no-session-persistence", "--tools", "Bash,Read,Edit,Write", "--allowedTools", *skill.ALLOW, "--disallowedTools", *skill.DENY,
               "--permission-mode", "acceptEdits", "--append-system-prompt", "You work without a person to ask.", "--output-format", "stream-json", "--verbose", "--effort", a.effort]
        env = {x: v for x, v in os.environ.items() if not x.startswith(("CLAUDE", "BAIFAI"))}
        try: out = subprocess.run(cmd, input=prompt(k), capture_output=True, text=True, cwd=w, timeout=a.seconds, env={**env, "PATH": f"{d / 'bin'}:{os.environ['PATH']}", "PYTHONDONTWRITEBYTECODE": "1"}).stdout
        except subprocess.TimeoutExpired as e: out = (e.stdout or b"").decode()
        end = (w / f"{name}.bfc").read_text() if (w / f"{name}.bfc").exists() else ""; kept = calls(d / "kept")
    ev = [json.loads(l) for l in out.splitlines() if l.startswith("{") and l.endswith("}")]; r = next((e for e in ev if e.get("type") == "result"), {})
    m = list(r.get("modelUsage", {}).values()); s = lambda n: sum(v.get(n, 0) for v in m)
    return {"stopped": not r, "service_error": bool(r.get("is_error")), "turns": r.get("num_turns"), "cost_usd": r.get("total_cost_usd"), "seconds": round((r.get("duration_ms") or 0) / 1000), "reply": r.get("result"),
            "usage": {"input": s("inputTokens"), "cache_read": s("cacheReadInputTokens"), "cache_write": s("cacheCreationInputTokens"), "output": s("outputTokens"), "thinking": s("thinkingTokens")}, "calls": kept}, end, ev


def trial(a, model, arm, k, rep):
    f = HERE / "runs" / a.dir / f"{model}-{arm}-{k}-{rep}.json"
    if f.exists(): return
    r, end, events = agent(a, model, k, arm)
    r = clean({"task": k, "model": model, "arm": arm, "rep": rep, "effort": a.effort, **grade(k, end), **r, "final": end})
    f.parent.mkdir(parents=True, exist_ok=True)
    if r["service_error"]:  # not the agent's doing: kept beside the results, and `run` starts it again the next time
        f.with_name(f"{f.name}.error-{len(list(f.parent.glob(f.name + '.error-*')))}").write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n"); return print(model, arm, k, rep, "SERVICE ERROR", str(r["reply"])[:200], flush=True)
    f.write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n")
    if a.transcripts: t = pathlib.Path(a.transcripts) / a.dir / f"{f.stem}.jsonl"; t.parent.mkdir(parents=True, exist_ok=True); t.write_text("\n".join(json.dumps(clean(e), ensure_ascii=False) for e in events) + "\n")
    print(model, arm, k, rep, "ACCEPTED" if r["accepted"] else "REFUSED", "" if r["agree"] else "THE COMMANDS DISAGREE", f"{refusals(r)[0]} refusals", r["turns"], "turns", total(r), "tokens", r["cost_usd"], "USD", r["seconds"], "s", r["wrong"][:150], flush=True)


CHECKS = ("build-total", "assemble", "check", "verify", "run", "self-build", "test")
def refusals(r, codes=""):
    """(versions of the file that a check refused before the gate first accepted the task's file, was it ever accepted?); with `codes` only those refused with one of them"""
    version, refused, name = 0, set(), r["task"].split(".")[1]
    for c in r["calls"]:
        version += "file" in c
        if version and c["argv"][:1] and c["argv"][0] in CHECKS:
            if c["exit"] != "0": refused |= {version} if not codes or any(re.match(codes, x) for x in c["codes"]) else set()
            elif c["argv"][0] == "build-total" and any(x.endswith(f"{name}.bfc") for x in c["argv"]): return len(refused), True
    return len(refused), False


def total(r): return sum(r["usage"][x] for x in ("input", "cache_read", "cache_write", "output"))


def score(dirs):
    rs = [json.loads(f.read_text()) for d in dirs for f in sorted((HERE / "runs" / d).glob("*.json"))]
    # A run that was stopped has no usage. It counts as costly as the dearest run of its model.
    for r in [r for r in rs if not total(r)]:
        worst = max((x for x in rs if x["model"] == r["model"]), key=total); r["usage"], r["cost_usd"] = worst["usage"], worst["cost_usd"]
        print(f"no usage recorded: {r['model']} {r['arm']} {r['task']} {r['rep']}, counted as {total(r)} tokens")
    what = {"refusals": lambda r: refusals(r)[0], "refusals for want of a proof": lambda r: refusals(r, "E_TOTAL_|E_COUNTEREXAMPLE")[0], "total tokens": total, "output tokens": lambda r: r["usage"]["output"], "cost": lambda r: r["cost_usd"], "bytes of replies": lambda r: sum(c["bytes"] for c in r["calls"])}
    for model in [*sorted({r["model"] for r in rs}), "all"]:
        v = {arm: [r for r in rs if r["arm"] == arm and model in (r["model"], "all")] for arm in PROGRAMS}
        print(f"\n{model}\n  arm  runs accepted hidden calls right  refusals  turns  total tokens  output  cost USD  reply bytes | per accepted file: refusals  total tokens  cost USD")
        for arm, x in v.items():
            if not x: continue
            ok = sum(r["accepted"] for r in x); per = lambda g: sum(map(g, x)) / ok if ok else math.nan
            print(f"  {arm} {len(x):5} {ok:8} {sum(not r['wrong'] for r in x):18} {st.mean(map(what['refusals'], x)):9.2f} {st.mean(r['turns'] or 0 for r in x):6.1f} {st.mean(map(total, x)):13,.0f} {st.mean(r['usage']['output'] for r in x):7,.0f} {st.mean(r['cost_usd'] for r in x):9.3f} {st.mean(map(what['bytes of replies'], x)):12,.0f} | {per(what['refusals']):26.2f} {per(total):13,.0f} {per(what['cost']):9.3f}")
        tasks = sorted({r["task"] for x in v.values() for r in x}); of = {(arm, t): [r for r in v[arm] if r["task"] == t] for arm in v for t in tasks}
        for name, g in what.items():
            def ratio(ts):
                """what an accepted file takes, new against old; tasks are drawn, with all models and arms on a task together"""
                q = {arm: (sum(g(r) for t in ts for r in of[arm, t]), sum(r["accepted"] for t in ts for r in of[arm, t])) for arm in v}
                return (q["new"][0] / q["new"][1]) / (q["old"][0] / q["old"][1]) if q["new"][1] and q["old"][1] and q["old"][0] else math.nan
            if len(tasks) < 3 or math.isnan(ratio(tasks)): continue
            rnd = random.Random(1); m = sorted(x for _ in range(10000) if not math.isnan(x := ratio(rnd.choices(tasks, k=len(tasks)))))
            print(f"  new against old, {name} per accepted file: {100 * (ratio(tasks) - 1):+.1f}%, 95% interval {100 * (m[int(len(m) * .025)] - 1):+.1f}% to {100 * (m[int(len(m) * .975)] - 1):+.1f}%")


def check():
    """a stub with each signature must compile together with its hidden calls"""
    for k in ALL:
        name = k.split(".")[1]; args, maybe, result = signature(k); tests = hidden(k)
        stub = f"!bf2 stub\nfn {name}({args})->{result_type(k)}:(err \"stub\")\n" + "\n".join(tests) + "\n"
        with tempfile.TemporaryDirectory() as d:
            f = pathlib.Path(d) / "a.bfc"; f.write_text(stub); a = command("new", "assemble", f, f.with_suffix(".bf"), "--json", "--no-cache")
            done = [t["status"] for t in command("new", "run", f.with_suffix(".bf"), "--json", "--no-cache").get("tests", [])] if a["success"] else a["diagnostics"][:2]
        print(k, len(tests), "calls;", done)


if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("cmd"); p.add_argument("group", nargs="*"); p.add_argument("--dir", default="pilot"); p.add_argument("--model", default="haiku,sonnet,opus"); p.add_argument("--reps", default="0"); p.add_argument("--arm", default="old,new")
    p.add_argument("--effort", default="low"); p.add_argument("--jobs", type=int, default=6); p.add_argument("--seconds", type=int, default=2400); p.add_argument("--transcripts", help="folder for the whole transcripts"); a = p.parse_args()
    if a.cmd == "score": score(a.group); sys.exit()
    if a.cmd == "build": skill.build(); print("built:", place()); sys.exit()
    if a.cmd == "check": check(); sys.exit()
    lo, _, hi = a.reps.partition("-"); place()
    jobs = [(m, arm, k, rep) for rep in range(int(lo), int(hi or lo) + 1) for k in (SIGNATURES.get(a.group[0]) or a.group[0].split(",")) for m in a.model.split(",") for arm in a.arm.split(",")]
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        for f in cf.as_completed([ex.submit(trial, a, *j) for j in jobs]): f.result()
