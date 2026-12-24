#!/usr/bin/env python3
"""New programs written and checked by an agent with tools, in Python and in BAIFAI. Every attempt is kept.

  create.py make dev|held                                specifications and hidden tests, in new/
  create.py run dev|held --dir D [--model M] [--reps 0-1] [--arm A,B]
  create.py score D [D ...] [--finished]                  --finished leaves out runs that recorded no usage"""
import argparse, collections, concurrent.futures as cf, json, math, os, pathlib, random, statistics as st, subprocess, sys, tempfile
sys.dont_write_bytecode = True
from agent import ALLOW
from private import clean
from modules import brief, code, js, run, same
from run import BAIFAI, BOX, HERE, MODELS, ask, outside
DIR = HERE / "new"
TOPICS = {
 "dev": {"stock": "a warehouse stock ledger: lots, reservations, expiry, picking order",
         "tmpl": "a small text template engine: variables, loops, conditions, filters",
         "elect": "election counting: ballots, quotas, transfers, ties"},
 # Fixed before any trial was run on them.
 "held": {"query": "a tiny query engine over lists of dicts: filters, joins, grouping, ordering",
          "sheet": "a spreadsheet evaluator: cell references, formulas, ranges, cycles",
          "lift": "an elevator simulator: calls, direction rules, capacity, event log",
          "poker": "poker: hand ranking, comparison, side pots",
          "build": "a build planner: rules, timestamps, stale targets, order of work",
          "conf": "a configuration format: parser with error positions, defaults, pretty printer",
          "parcel": "parcel pricing: zones, price tables, volumetric weight, surcharges, discounts",
          "vcs": "a small version control model: commits, branches, line diffs, three-way merges"},
 # The second held-out trial. Fixed before its compiler was frozen.
 "held2": {"regexp": "a small regular expression matcher: alternation, groups, classes, repetition",
           "hotel": "hotel room booking: seasonal rates, availability, cancellation fees",
           "recur": "calendar recurrence: weekly and monthly events, exceptions, conflicts",
           "mark": "a small Markdown to HTML converter: blocks, lists, inline marks, escaping",
           "trick": "a trick-taking card game: legal moves, trump, scoring",
           "train": "a train timetable: connections, transfers, earliest arrival",
           "jason": "a JSON parser and printer with error positions",
           "perm": "access control: roles, inheritance, wildcards, deny rules",
           "asm": "a small stack machine: assembler with labels, interpreter, errors",
           "tourn": "a round-robin tournament: schedule, points, tie-breaks",
           "tax": "payslips: tax brackets, allowances, rounding, yearly totals",
           "goban": "a Go board: moves, captures, ko, territory"},
 # The exam of the learning test. Fixed before any practice.
 "held3": {"chess": "chess positions: board notation, legal moves, check, mate and stalemate",
           "loan": "loan schedules: instalments, interest by days, early repayment, rounding",
           "seat": "theatre seating: adjacent seats, holds that expire, price zones, refunds",
           "csvio": "a CSV reader and writer: quoting, column types, error positions",
           "cron": "cron expressions: parsing, matching, next run times",
           "units": "unit conversion with exact fractions: parsing, dimensions, formatting",
           "huff": "Huffman coding: code tables with fixed tie rules, encoding, decoding, errors",
           "deps": "package dependencies: version ranges, resolution order, conflicts",
           "bids": "auctions: reserve prices, proxy bids, increments, ties, settlement",
           "cross": "a crossword grid: numbering, word placement, validation, clue lists",
           "meter": "electricity billing: meter readings with rollover, tiers, time-of-use tariffs",
           "dungeon": "a turn-based dungeon on a grid: movement, doors and keys, line of sight, monsters"}}
SPEC = ("Write the specification of a small Python module: {}. It has three public functions that share rules, take and return plain data (dicts, lists, tuples, strings, integers, booleans, None) and need about 120 lines to implement. "
        "No floats, input or output, randomness or clock; standard library only. State every rule, order, format and edge case so exactly that two programmers who never meet get identical results. At most 450 words. "
        'Then give twelve calls with literal arguments that together exercise every rule. Reply with only JSON: {{"spec":"...","calls":["name(...)", ...]}}')
SOLVE = "{}\n\nWrite this module. Reply with only the source."
ASK = "{spec}\n\nWrite this module as {file}. Check that it works. When it does, reply with only: done."
TEXT = {"python": "",
        "python-tip": "\nOne shell command can write {file} from standard input and then run `python3 -c` to print the results of some calls.",
        "brief": "\n{file} holds ordinary Python without floats. This installed command saves it, checks it and prints the results of the `>>>` lines:\nbaifai edit {file} <<'EOF'\n(source)\n>>> f(1)\nEOF\nTo change it later, send only the functions that change."}
NOTES = "\nNotes from someone who practised with other modules of this kind:\n{}"
def text(arm, k, rep, model):
    """What an arm says after the task. A `-notes` arm adds what a practice session of the same model wrote."""
    base = arm.removesuffix("-notes"); name = k + (".bfc" if base == "brief" else ".py")
    return TEXT[base].format(file=name) + (NOTES.format((HERE / "learn" / f"{model}-{base}-{rep}.md").read_text().strip()) if arm != base else "")
def make(k, topic):
    f = DIR / f"{k}.json"
    if f.exists(): return json.loads(f.read_text())
    r = {"topic": topic, "replies": []}; DIR.mkdir(exist_ok=True)
    def say(model, prompt):
        t, u = ask(model, prompt, "medium", "You are an experienced programmer."); r["replies"].append({"model": model, "text": t, "usage": u}); return t
    for n in range(3):
        try:
            t = say("opus", SPEC.format(topic)); s = json.loads(t[t.index("{"):t.rindex("}") + 1])
            with cf.ThreadPoolExecutor(2) as ex: a, b = ex.map(lambda m: run(code(say(m, SOLVE.format(s["spec"]))), s["calls"]), ("opus", "sonnet"))
        except Exception as e: r.setdefault("rejected", []).append(repr(e)[:200]); continue
        ok = [i for i in range(len(a)) if a[i][0] != "!" and same(a[i], b[i])]
        if len(ok) >= 6: r.update(spec=s["spec"], calls=[s["calls"][i] for i in ok], answers=[a[i] for i in ok], disputed=len(a) - len(ok)); f.write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n"); return r
        r.setdefault("rejected", []).append(f"only {len(ok)} of {len(a)} calls agree")
    (DIR / f"{k}.failed.json").write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n"); return None
def trial(a, arm, k, x, rep):
    f = HERE / "runs" / a.dir / f"create-{a.model}-{arm}-{k}-{rep}.json"
    if f.exists(): return
    py = not arm.startswith("brief")
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d).resolve(); w = d / "work"; w.mkdir(); (d / "bin").mkdir(); (d / "bin/baifai").symlink_to(outside())
        name = k + (".py" if py else ".bfc"); prompt = ASK.format(spec=x["spec"], file=name) + text(arm, k, rep, a.model)
        cmd = [*BOX, "claude", "-p", "--model", MODELS[a.model], "--safe-mode", "--no-session-persistence", "--tools", "Bash,Read,Edit,Write", "--allowedTools", *ALLOW, "--system-prompt", "You are a careful programmer.", "--output-format", "stream-json", "--verbose", "--effort", a.effort]
        try: out = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=w, timeout=900, env={**os.environ, "PATH": f"{d / 'bin'}:{os.environ['PATH']}", "PYTHONDONTWRITEBYTECODE": "1"}).stdout
        except subprocess.TimeoutExpired as e: out = (e.stdout or b"").decode()
        ev = [json.loads(l) for l in out.splitlines() if l.startswith("{") and l.endswith("}")]; r = next((e for e in ev if e.get("type") == "result"), {})
        steps = [{"tool": c["name"], "input": c["input"]} if c["type"] == "tool_use" else {"result": c.get("content")} for e in ev if e.get("type") in ("assistant", "user") for c in e["message"]["content"] if isinstance(c, dict) and c.get("type") in ("tool_use", "tool_result")]
        end = (w / name).read_text() if (w / name).exists() else ""
    if py: got = run(end, x["calls"]); bad = next((f"{c} gives {g}"[:300] for c, g, v in zip(x["calls"], got, x["answers"]) if g[0] == "!" or not same(g, v)), "")
    else: bad = brief(end.split("\n", 1)[1] if "\n" in end else "", x["calls"], x["answers"])
    m = list(r.get("modelUsage", {}).values()); s = lambda n: sum(v.get(n, 0) for v in m)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"kind": "create", "model": a.model, "effort": a.effort, "arm": arm, "task": k, "rep": rep, "passed": not bad and bool(r), "error": bad, "prompt": prompt, "turns": r.get("num_turns"), "cost_usd": r.get("total_cost_usd"),
        "usage": {"input": s("inputTokens"), "cache_read": s("cacheReadInputTokens"), "cache_write": s("cacheCreationInputTokens"), "output": s("outputTokens")}, "steps": clean(steps), "reply": clean(r.get("result")), "final": end}, indent=1, ensure_ascii=False) + "\n")
def score(dirs, finished):
    rs = [json.loads(f.read_text()) for d in dirs for f in sorted((HERE / "runs" / d).glob("create-*.json"))]
    tot = lambda r: sum(r["usage"].values()); fresh = lambda r: r["usage"]["input"] + r["usage"]["cache_write"] + r["usage"]["output"]; output = lambda r: r["usage"]["output"]
    # A run that was stopped after 900 seconds has no usage. It counts as failed, and as costly as the dearest run of its model.
    if finished: rs = [r for r in rs if tot(r)]
    lost = [r for r in rs if not tot(r)]
    for r in lost: r["usage"] = max((x for x in rs if x["model"] == r["model"]), key=tot)["usage"]; print(f"no usage recorded: {r['model']} {r['arm']} {r['task']} {r['rep']}, counted as {tot(r)} tokens")
    for model in sorted({r["model"] for r in rs}):
        by = collections.defaultdict(lambda: collections.defaultdict(list))
        for r in rs:
            if r["model"] == model: by[r["arm"]][r["task"]].append(r)
        print(f"\ncreate {model}: means per task\n  {'arm':12} runs passed  turns  total tokens  not cached  output  cost USD")
        for arm, t in by.items():
            v = [r for xs in t.values() for r in xs]; print(f"  {arm:12} {len(v):4} {sum(r['passed'] for r in v):6} {st.mean(r['turns'] or 0 for r in v):6.1f} {st.mean(map(tot, v)):13.0f} {st.mean(map(fresh, v)):11.0f} {st.mean(map(output, v)):7.0f} {st.mean(r['cost_usd'] or 0 for r in v):9.4f}")
        for a, b in (("brief", "python"), ("brief", "python-tip"), ("python-tip", "python"), ("brief-notes", "python-notes"), ("brief-notes", "python"), ("brief-notes", "brief"), ("python-notes", "python")):
            for what, g in (("total tokens", tot), ("not cached", fresh), ("output", output)):
                keys = sorted(set(by[a]) & set(by[b])); d = [math.log(st.mean(map(g, by[a][q])) / st.mean(map(g, by[b][q]))) for q in keys]
                if len(d) < 2: continue
                rnd = random.Random(1); m = sorted(st.mean(rnd.choices(d, k=len(d))) for _ in range(10000)); pc = lambda x: 100 * (math.exp(x) - 1)
                print(f"  {a} against {b}, {what}: {pc(st.mean(d)):+.1f}%, 95% interval {pc(m[250]):+.1f}% to {pc(m[9749]):+.1f}%, lower on {sum(x < 0 for x in d)} of {len(d)}")
if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("cmd"); p.add_argument("group", nargs="+"); p.add_argument("--dir", default="n1"); p.add_argument("--finished", action="store_true"); p.add_argument("--model", default="sonnet"); p.add_argument("--reps", default="0"); p.add_argument("--arm", default="python,python-tip,brief"); p.add_argument("--effort", default="low"); p.add_argument("--jobs", type=int, default=6); a = p.parse_args()
    if a.cmd == "score": score(a.group, a.finished); sys.exit()
    T = TOPICS[a.group[0]]
    with cf.ThreadPoolExecutor(8) as ex: X = dict(zip(T, ex.map(lambda k: make(k, T[k]) if a.cmd == "make" else json.loads((DIR / f"{k}.json").read_text()), T)))
    if a.cmd == "make":
        for k, r in X.items(): print(k, f"{len(r['spec'].split())} words, {len(r['calls'])} tests, {r['disputed']} disputed, {len(r.get('rejected', []))} drafts rejected" if r else "FAILED")
    else:
        lo, _, hi = a.reps.partition("-"); todo = [(arm, k, X[k], rep) for rep in range(int(lo), int(hi or lo) + 1) for k in X for arm in a.arm.split(",")]
        with cf.ThreadPoolExecutor(a.jobs) as ex:
            for f in cf.as_completed([ex.submit(trial, a, *j) for j in todo]): f.result()
