#!/usr/bin/env python3
"""Makes the larger programs of the understanding and changing trials. Every reply is kept in modules/.

The author model sees only the topic. It is not told about BAIFAI, views or token counts.
  modules.py make dev|held     write module, questions and change requests, with two independent solutions
  modules.py check dev|held    run everything again, no model calls"""
import ast, concurrent.futures as cf, json, os, pathlib, re, subprocess, sys, tempfile
sys.dont_write_bytecode = True
from run import BAIFAI, HERE, ask, lit, strip, tolist
DIR = HERE / "modules"
TOPICS = {
 "dev": {"library": "a lending library: members, loans, reservations, fines, reports",
         "robots": "a warehouse robot simulator: command parsing, movement on a grid, collisions, battery, logs"},
 # Fixed before any trial was run on them.
 "held": {"ledger": "double-entry bookkeeping: accounts, postings, currencies in minor units, period closing, statements",
          "adventure": "a text adventure engine: rooms, items, a command parser, inventory rules, scoring",
          "netplan": "an IP network planner: address parsing, subnets, allocation, overlap checks, route tables",
          "tourney": "a chess tournament manager: pairings, results, tie-breaks, ratings, standings",
          "docs": "a small markup toolkit: tokenizing, nested lists, tables, links, a table of contents, plain-text output",
          "planner": "a project planner: tasks, dependencies, calendars, critical path, resource levelling, a text chart"}}
MODULE = ("Write one realistic Python module of about 250 lines: {}. Plain functions over dicts, lists, tuples, strings and integers; no classes, floats, "
          "input or output, randomness or clock, standard library only. Five or six public functions with literal arguments and results use shared helpers. "
          "No comments, docstrings, tests or type annotations. Reply with only the source.")
CALLS = ("{}\nChoose four different public functions of this module. For each write one call with literal arguments that exercises several of its rules and returns a result of moderate size. "
         'Reply with only JSON: [{{"fn":"name","call":"name(...)"}}, ...], where call is a Python expression.')
CHANGES = ("{}\nWrite two change requests for this module, each about a different public function. A request is one to three precise sentences that name the function and leave no choice open about results, "
           'including edge cases. For each give six calls with literal arguments that check it. Reply with only JSON: [{{"fn":"name","request":"...","calls":["name(...)", ...]}}, ...].')
SOLVE = "{}\nChange this module: {}\nReply with only the functions you add or change, whole, without fence or explanation."
def code(t):
    """A reply without the fence around it. Programs about markup hold fences of their own."""
    t = t.strip("\n"); m = re.fullmatch(r"```\w*\n(.*)\n```\s*", t, re.S); return (m.group(1) if m else t) + "\n"
def js(t):
    t = strip(t); return json.loads(t[min(i for i in (t.find("["), t.find("{")) if i >= 0):t.rindex("]") + 1])
def run(src, calls):
    """Results of the calls, each on a fresh copy of the module. An exception gives its name."""
    code = "import json,sys\nsrc,calls=json.load(sys.stdin)\nout=[]\nfor c in calls:\n g={}\n try:exec(src,g);out.append(repr(eval(c,g)))\n except Exception as e:out.append('!'+type(e).__name__)\nprint(json.dumps(out))"
    # No network, no writing, no signals, and nothing of the user's to read but this Python.
    box = f'(version 1)(allow default)(deny network*)(deny file-write*)(deny signal)(deny file-read-data (subpath "{pathlib.Path.home()}"))(allow file-read-data (subpath "{pathlib.Path(sys.prefix).resolve()}"))'
    p = subprocess.run(["sandbox-exec", "-p", box, sys.executable, "-I", "-c", code], input=json.dumps([src, calls]), capture_output=True, text=True, timeout=60)
    return json.loads(p.stdout)
def same(a, b):
    if a[0] == "!" or b[0] == "!": return a == b
    return ast.literal_eval(a) == ast.literal_eval(b)
def brief(src, calls, want, edits=None):
    """"" if the module compiled as `!brief`, with `edits` put in by `baifai edit`, returns these results."""
    with tempfile.TemporaryDirectory() as d:
        f, o = pathlib.Path(d) / "m.bfc", pathlib.Path(d) / "m.bf"; f.write_text("!brief m\n" + src)
        env = {**os.environ, "BAIFAI_COMPILER": str(HERE.parents[1] / "target/baifai/rebuilt.bf")}
        if edits is not None:
            p = subprocess.run([BAIFAI, "--json", "edit", str(f)], input=edits, capture_output=True, text=True, env=env)
            if p.returncode: return "edit: " + p.stdout[:300]
        # The self-hosted compiler builds the program, the host checks its output; then the host runs the calls.
        p = subprocess.run([BAIFAI, "--json", "--ai-brief", "assemble", str(f), str(o)], capture_output=True, text=True, env=env)
        if p.returncode:
            m = re.search(r'"message":"((?:[^"\\]|\\.)*)', p.stdout); return "assemble: " + (m.group(1) if m else p.stdout)[:300]
        for c, w in zip(calls, want):
            if w[0] == "!": continue
            p = subprocess.run([BAIFAI, "try", str(f)], input=f">>> {c}\n", capture_output=True, text=True, timeout=120); got = p.stdout.strip() or p.stderr[:200]
            try: ok = ast.literal_eval(got) == ast.literal_eval(w)
            except (ValueError, SyntaxError): ok = False
            if not ok: return f"{c[:150]} gives {got[:150]}"
        return ""
def make(k, topic):
    f = DIR / f"{k}.json"
    if f.exists(): return json.loads(f.read_text())
    r = {"topic": topic, "replies": []}
    def say(model, prompt):
        for n in range(3):
            t, u = ask(model, prompt, "medium", "You are an experienced programmer."); r["replies"].append({"model": model, "text": t, "usage": u})
            try: yield t
            except GeneratorExit: return
    for t in say("opus", MODULE.format(topic)):
        try: compile(code(t), k, "exec"); r["source"] = code(t); break
        except SyntaxError as e: r.setdefault("rejected", []).append(str(e))
    if "source" not in r: DIR.mkdir(exist_ok=True); (DIR / f"{k}.failed.json").write_text(json.dumps(r, indent=1) + "\n"); raise SystemExit(f"{k}: no valid module: {r['rejected']}")
    for t in say("opus", CALLS.format(r["source"])):
        try: q = js(t); got = run(r["source"], [c["call"] for c in q])
        except Exception: continue
        r["questions"] = [{**c, "answer": a} for c, a in zip(q, got) if a[0] != "!"]; break
    for t in say("opus", CHANGES.format(r["source"])):
        try: ch = js(t); break
        except Exception: continue
    r["changes"], r["dropped"] = [], []
    for c in ch:
        got = []
        for m in ("opus", "sonnet"):
            t = next(say(m, SOLVE.format(r["source"], c["request"]))); got.append(run(r["source"] + "\n" + code(t), c["calls"]))
        ok = [i for i in range(len(c["calls"])) if same(got[0][i], got[1][i]) and got[0][i][0] != "!"]
        old = run(r["source"], c["calls"])
        # Two solutions that agree on at least four calls, one of which the old module gets wrong.
        good = len(ok) >= 4 and any(not same(old[i], got[0][i]) for i in ok)
        (r["changes"] if good else r["dropped"]).append({**c, "calls": [c["calls"][i] for i in ok], "answers": [got[0][i] for i in ok]})
    DIR.mkdir(exist_ok=True); f.write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n"); return r
def main():
    cmd, group = sys.argv[1:3]
    with cf.ThreadPoolExecutor(6) as ex: rs = dict(zip(TOPICS[group], ex.map(lambda k: make(k, TOPICS[group][k]) if cmd == "make" else json.loads((DIR / f"{k}.json").read_text()), TOPICS[group])))
    for k, r in rs.items():
        q = r["questions"]; print(f"{k:10} {len(r['source'].splitlines())} lines, {len(q)} questions, {len(r['changes'])} changes, {len(r['dropped'])} dropped; as brief: {brief(r['source'], [x['call'] for x in q], [x['answer'] for x in q]) or 'accepted, same results'}")
if __name__ == "__main__": main()
