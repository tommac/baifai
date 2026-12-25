#!/usr/bin/env python3
"""New programs written by agents that never saw the short form, against Python. A test harness; every attempt is kept.

  trial.py make GROUP                                        specifications and hidden tests, in tasks/
  trial.py run GROUP --dir D [--model M] [--reps 0-1] [--arm python,short]
  trial.py score D[:ARM,ARM] [D ...]                         some arms of a trial only, to compare trials

The specification names no language. An agent gets it, a shell and, for the short form, docs/SHORT.md in the prompt. All of
that is charged: learning, failed attempts and repairs. The hidden tests stay outside its box."""
import argparse, ast, collections, concurrent.futures as cf, json, math, os, random, re, shutil, statistics as st, subprocess, sys, tempfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from agent import ALLOW  # noqa: E402
import b as short_b  # noqa: E402
from b import TOOL, tests, value  # noqa: E402
from modules import code, run as run_python  # noqa: E402
from private import clean  # noqa: E402
from run import BOX, MODELS, ask  # noqa: E402

short_b.SECONDS = 60  # as long as Python's hidden calls may take
TASKS, RUNS, GUIDE = HERE / "tasks", HERE.parent / "runs", (HERE.parents[2] / "docs/SHORT.md")
TOPICS = {
    "dev": {"library": "a lending library: loans, due days, fines, reservations in order",
            "tiles": "a sliding tile puzzle on a small grid: moves, solved check, fewest moves",
            "ledger": "double-entry bookkeeping: postings, balances, trial balance, errors"},
    # Fixed before any trial was run on them.
    "held": {"parking": "a parking garage: entries, exits, tariffs by time, full levels, revenue",
             "shift": "staff shifts: overlaps, rest rules, hours per person, uncovered times",
             "brackets": "an arithmetic formula: parse with priorities, evaluate with variables, print with fewest brackets",
             "votes": "ranked voting: ballots, elimination rounds, ties, final order",
             "robot": "a robot on a grid with walls: command text, moves, visited cells, shortest way home",
             "recipes": "recipes: scale amounts, combine a shopping list, what can be cooked from a pantry",
             "bus": "a bus line: timetable, next departure, travel time with a change, delays",
             "cards": "a rummy hand: runs and sets, points left, best way to lay down"}}
SPEC = ("Write the specification of a small module: {}. It has three public functions that share rules. A programmer will write it in a language you don't know, so don't name one and don't use its terms. "
        "The functions take and return only whole numbers, truth values, text, lists whose elements all have the same type, tuples of fixed size, and maps from text or whole numbers to values of one type; a result may also be nothing. "
        "Every function always returns the same type. Wrong input makes the function fail; say exactly when. No fractions, input or output, randomness or clock. A solution needs about 100 lines. "
        "State every rule, order, format and edge case so exactly that two programmers who never meet get identical results. At most 400 words. "
        "Then give twelve calls that together exercise every rule, two of which fail, with literal arguments written as in Python: [..] lists, (..) tuples, {{..: ..}} maps, True, False, None. "
        'Reply with only JSON: {{"spec":"...","calls":["name(...)", ...]}}')
SOLVE = "{}\n\nWrite this module in Python: plain functions, lists, tuples, dicts, str, int, bool, None. A function fails by raising ValueError. Reply with only the source."
ASK = "{spec}\n\nWrite this module as {file}. Check that it works. When it does, reply with only: done."
TEXT = {"python": "\nWrite it in Python; a function fails by raising ValueError. One shell command can write {file} from standard input and then run `python3 -c` to print the results of some calls.",
        "python-tip": "\nNobody reads the code: no comments or docstrings, short names. Check by printing the results of a few calls that reach every rule.",
        "python-now": "\nWrite the program at once, without a draft or a check in your head: Python names a mistake in one line, and a repair costs less than doubt. Nobody reads the code: no comments or docstrings, short names. Check by printing the results of a few calls that reach every rule.",
        "python-one": "\nBegin with the command that writes the file: no plan, no draft, no check in your head. Python names a mistake in one line, and a repair costs less than doubt. Nobody reads the code: no comments or docstrings, short names, dense lines, each rule stated once. One short printed call for each main function is enough as a check.",
        "short": "\nWrite it in the language that is described below. The command `b {file}` compiles it and runs its tests. One shell command can write {file} from standard input and then run `b {file}`.\n\n{guide}"}


def spelled(x):
    """A Python value as a literal of the short form."""
    if isinstance(x, bool): return str(x).lower()
    if x is None: return "none"
    if isinstance(x, str): return json.dumps(x, ensure_ascii=False)
    if isinstance(x, list): return "[" + " ".join(map(spelled, x)) + "]"
    if isinstance(x, tuple): return "(" + " ".join(map(spelled, x)) + ")"
    if isinstance(x, dict): return "{" + " ".join(spelled(k) + " " + spelled(v) for k, v in x.items()) + "}"
    return str(x)


def call(c):
    e = ast.parse(c, mode="eval").body
    return f"{e.func.id}({' '.join(spelled(ast.literal_eval(a)) for a in e.args)})"


def plain(x):
    """Lists and tuples are equal, and so are an empty list, tuple and map."""
    if isinstance(x, (list, tuple)): return tuple(map(plain, x))
    if isinstance(x, dict): return {plain(k): plain(v) for k, v in x.items()} or ()
    return x


def answers(source, calls):
    """Python's answers: ("ok", value) or ("fails", text)."""
    return [("fails", g) if g[0] == "!" else ("ok", plain(ast.literal_eval(g))) for g in run_python(source, calls)]


def wrong(arm, path, x):
    want = [tuple(a) if a[0] == "fails" else ("ok", plain(ast.literal_eval(a[1]))) for a in x["answers"]]
    if not path.exists(): return "no program"
    if arm != "short": have = answers(path.read_text(), x["calls"])
    else:
        r = tests(path, [call(c) for c in x["calls"]])
        # The program's own tests end with a count; the values of the calls stand before it.
        found = [l for l in r.split("\n") if not re.match(r"line \d+: |\d+ of \d+ tests pass$", l)][-len(x["calls"]):]
        if len(found) < len(x["calls"]): return r[:500]
        have = [("fails", l) if l.startswith("fails: ") else ("ok", value(l)) for l in found]
    bad = [f"{c} gives {h}, not {w}" for c, h, w in zip(x["calls"], have, want) if h[0] != w[0] or h[0] == "ok" and h[1] != w[1]]
    return f"{len(bad)} of {len(want)} differ: {bad[0][:400]}" if bad else ""


def make(k, topic):
    f = TASKS / f"{k}.json"
    if f.exists(): return json.loads(f.read_text())
    r = {"topic": topic, "rejected": []}
    for _ in range(3):
        try:
            t, _u = ask("opus", SPEC.format(topic), "medium", "You are an experienced programmer.")
            s = json.loads(t[t.index("{"):t.rindex("}") + 1])
            with cf.ThreadPoolExecutor(2) as ex:
                a, b = ex.map(lambda m: answers(code(ask(m, SOLVE.format(s["spec"]), "medium", "You are an experienced programmer.")[0]), s["calls"]), ("opus", "sonnet"))
            ok = [i for i, c in enumerate(s["calls"]) if a[i][0] == b[i][0] and (a[i][0] == "fails" or a[i][1] == b[i][1]) and call(c)]
            if len(ok) >= 9:
                r.update(spec=s["spec"], calls=[s["calls"][i] for i in ok], answers=[[a[i][0], repr(a[i][1]) if a[i][0] == "ok" else ""] for i in ok], disputed=len(a) - len(ok))
                f.write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n"); return r
            r["rejected"].append(f"only {len(ok)} of {len(a)} calls agree")
        except Exception as e: r["rejected"].append(repr(e)[:200])
    return print(k, "FAILED", r["rejected"])


def box(d):
    """The programs an agent may use, copied to where its sandbox can read them."""
    (d / "bin").mkdir()
    for name, path in (("baifai", TOOL["BAIFAI"]), ("rebuilt.bf", TOOL["BAIFAI_COMPILER"]), ("short", TOOL["SHORT"]), ("short_lib.bfc", TOOL["SHORT_LIB"]), ("native", TOOL["NATIVE"]), ("native_rt.bf", TOOL["NATIVE_RT"]), ("b.py", Path(os.environ.get("B_PY", HERE / "b.py")))): shutil.copy(path, d / "bin" / name)
    (d / "bin/b").write_text(f'#!/bin/sh\nunset {' '.join(TOOL)}\nexec python3 "{d}/bin/b.py" "$@"\n'); (d / "bin/b").chmod(0o755)


def box_works():
    """The guide's program has to pass in the box, as an agent would run it."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d).resolve(); w = d / "work"; w.mkdir(); box(d)
        (w / "g.b").write_text(re.search(r"^```\n(!b .*?)^```$", GUIDE.read_text(), re.M | re.S)[1])
        env = {**{k: v for k, v in os.environ.items() if k not in TOOL}, "PATH": f"{d / 'bin'}:{os.environ['PATH']}"}
        r = subprocess.run([*BOX, "b", "g.b"], capture_output=True, text=True, cwd=w, env=env)
    if r.returncode: sys.exit(f"the box doesn't work: {r.stdout + r.stderr}")


def trial(a, arm, k, x, rep):
    f = RUNS / a.dir / f"short-{a.model}-{arm}-{k}-{rep}.json"
    if f.exists(): return
    name = k + (".b" if arm == "short" else ".py"); prompt = ASK.format(spec=x["spec"], file=name) + (TEXT["python"] if arm.startswith("python-") else "") + TEXT[arm].format(file=name, guide=GUIDE.read_text())
    with tempfile.TemporaryDirectory() as d:
        d = Path(d).resolve(); w = d / "work"; w.mkdir(); box(d)
        cmd = [*BOX, "claude", "-p", "--model", MODELS[a.model], "--safe-mode", "--no-session-persistence", "--tools", "Bash,Read,Edit,Write", "--allowedTools", *ALLOW, "Bash(b:*)", "--system-prompt", "You are a careful programmer.",
               "--output-format", "stream-json", "--verbose", "--effort", a.effort]
        env = {**{k: v for k, v in os.environ.items() if k not in TOOL}, "PATH": f"{d / 'bin'}:{os.environ['PATH']}", "PYTHONDONTWRITEBYTECODE": "1"}
        try: out = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=w, timeout=900, env=env).stdout
        except subprocess.TimeoutExpired as e: out = (e.stdout or b"").decode()
        ev = [json.loads(l) for l in out.splitlines() if l.startswith("{") and l.endswith("}")]; r = next((e for e in ev if e.get("type") == "result"), {})
        steps = [{"tool": c["name"], "input": c["input"]} if c["type"] == "tool_use" else {"result": c.get("content")} for e in ev if e.get("type") in ("assistant", "user") for c in e["message"]["content"] if isinstance(c, dict) and c.get("type") in ("tool_use", "tool_result")]
        thought = sum(len(c.get("thinking") or "") for e in ev if e.get("type") == "assistant" for c in e["message"]["content"] if isinstance(c, dict) and c.get("type") == "thinking")
        bad = wrong(arm, w / name, x); end = (w / name).read_text() if (w / name).exists() else ""
    m = list(r.get("modelUsage", {}).values()); s = lambda n: sum(v.get(n, 0) for v in m)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"kind": "short", "model": a.model, "effort": a.effort, "arm": arm, "task": k, "rep": rep, "passed": not bad and bool(r), "error": bad, "prompt": prompt, "turns": r.get("num_turns"), "cost_usd": r.get("total_cost_usd"),
        "usage": {"input": s("inputTokens"), "cache_read": s("cacheReadInputTokens"), "cache_write": s("cacheCreationInputTokens"), "output": s("outputTokens")}, "thinking_chars": thought, "thinking": (r.get("usage") or {}).get("output_tokens_details", {}).get("thinking_tokens"), "steps": clean(steps), "reply": clean(r.get("result")), "final": end}, indent=1, ensure_ascii=False) + "\n")
    print(a.model, arm, k, rep, "passed" if not bad and r else f"FAILED {bad[:200]}", r.get("num_turns"), "turns", s("outputTokens"), "output", flush=True)


def score(dirs):
    import tiktoken
    e = tiktoken.get_encoding("o200k_base"); rs = [r for d in dirs for f in sorted((RUNS / d.split(":")[0]).glob("short-*.json")) for r in [json.loads(f.read_text())] if r["arm"] in (d.split(":")[1].split(",") if ":" in d else [r["arm"]])]
    tot = lambda r: sum(r["usage"].values()); fresh = lambda r: tot(r) - r["usage"]["cache_read"]; output = lambda r: r["usage"]["output"]
    # Tests are left out of the program: Python agents check with commands instead.
    size = lambda r: len(e.encode("\n".join(l for l in r["final"].split("\n") if l.strip() and not l.startswith(("? ", "show ")))))
    # A run that was stopped has no usage. It counts as failed, and as costly as the dearest run of its model.
    for r in [r for r in rs if not tot(r)]: r["usage"] = max((x for x in rs if x["model"] == r["model"]), key=tot)["usage"]; print("stopped:", r["model"], r["arm"], r["task"], r["rep"], "counted as", tot(r))
    for model in sorted({r["model"] for r in rs}):
        by = collections.defaultdict(lambda: collections.defaultdict(list))
        for r in rs:
            if r["model"] == model: by[r["arm"]][r["task"]].append(r)
        print(f"\n{model}: means per task\n  {'arm':10} runs passed  turns  total tokens  not cached  output  program  cost USD")
        for arm, t in by.items():
            v = [r for xs in t.values() for r in xs]; mean = lambda g: st.mean(map(g, v))
            print(f"  {arm:10} {len(v):4} {sum(r['passed'] for r in v):6} {mean(lambda r: r['turns'] or 0):6.1f} {mean(tot):13.0f} {mean(fresh):11.0f} {mean(output):7.0f} {mean(size):8.0f} {mean(lambda r: r['cost_usd'] or 0):9.4f}")
        for other in sorted(set(by) - {"short"}):
            for what, g in (("total tokens", tot), ("not cached", fresh), ("output", output), ("program", size), ("cost", lambda r: r["cost_usd"] or 1e-9)):
                keys = sorted(set(by["short"]) & set(by[other])); d = [math.log(st.mean(map(g, by["short"][q])) / st.mean(map(g, by[other][q]))) for q in keys]
                if len(d) < 2: continue
                rnd = random.Random(1); m = sorted(st.mean(rnd.choices(d, k=len(d))) for _ in range(10000)); pc = lambda x: 100 * (math.exp(x) - 1)
                print(f"  short against {other}, {what}: {pc(st.mean(d)):+.1f}%, 95% interval {pc(m[250]):+.1f}% to {pc(m[9749]):+.1f}%, lower on {sum(x < 0 for x in d)} of {len(d)}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("cmd"); p.add_argument("group", nargs="+"); p.add_argument("--dir", default="s1"); p.add_argument("--model", default="sonnet"); p.add_argument("--reps", default="0")
    p.add_argument("--arm", default="python,python-tip,short"); p.add_argument("--effort", default="low"); p.add_argument("--guide", help="another text than docs/SHORT.md"); p.add_argument("--jobs", type=int, default=6); a = p.parse_args()
    if a.cmd == "score": sys.exit(score(a.group))
    if a.guide: GUIDE = Path(a.guide)
    T = TOPICS[a.group[0]]; TASKS.mkdir(exist_ok=True)
    if a.cmd == "make":
        with cf.ThreadPoolExecutor(6) as ex:
            for k, r in zip(T, ex.map(lambda k: make(k, T[k]), T)):
                if r: print(k, f"{len(r['spec'].split())} words, {len(r['calls'])} tests, {sum(x[0] == 'fails' for x in r['answers'])} fail, {r['disputed']} disputed, {len(r['rejected'])} drafts rejected")
    else:
        box_works(); X = {k: json.loads((TASKS / f"{k}.json").read_text()) for k in T}; lo, _, hi = a.reps.partition("-")
        with cf.ThreadPoolExecutor(a.jobs) as ex:
            for f in cf.as_completed([ex.submit(trial, a, arm, k, X[k], rep) for rep in range(int(lo), int(hi or lo) + 1) for k in X for arm in a.arm.split(",")]): f.result()
