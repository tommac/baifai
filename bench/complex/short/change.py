"""Changes to programs of about 300 lines by an agent with tools: the same program in Python and in the short form. A test harness.

  change.py sizes                                      visible tokens of the programs, no model calls
  change.py run --dir D [--group fresh] [--model M] [--reps 0-1] [--arm python,python-parts,python-tight,short]
  change.py make fresh                                 programs and requests for the topics below; the authors know nothing of BAIFAI
  change.py read --dir D [--group fresh] [--model M]   what does a call give? Answered by reading alone; the program whole or, in short-part, only what the function called uses
  trial.py score D                                     the table, no model calls

The programs, requests and hidden calls are those of modules.py. The short program is the Python one with nothing changed but the
spelling (respell.py), and gives the same answers to all calls. python-parts is Python with the tool p.py, which shows and
replaces single functions as `b` does. python-tight is the Python program as `ast.unparse` writes it: no blank lines, no comments."""
import argparse, ast, concurrent.futures as cf, json, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(HERE.parent)]
import trial as t  # noqa: E402
from respell import respell  # noqa: E402

import modules  # noqa: E402

MODULES = {"dev": HERE.parent / "modules", "fresh": HERE / "modules"}
# Chosen before any of these programs existed, for a trial whose rules stand in RESULTS-short-change.md.
FRESH = {"invoices": "an invoicing tool: line items, discounts, tax classes, credit notes, matching payments, reminders",
    "railway": "a railway interlocking: tracks, signals, points, routes that exclude each other, train moves",
    "records": "a small query engine over lists of records: a text query language, filters, joins, grouping, ordering",
    "farm": "a farm season simulator: fields, crops, weather given as data, storage, sales"}
CLASSES = {"sheet": "a spreadsheet: cells, formulas with references, ranges, recalculation in order, errors",
    "store": "a version store for texts: commits, branches, differences, merges, conflicts",
    "tricks": "a trick-taking card game: deals given as data, legal moves, tricks, scoring, a simple player",
    "matcher": "a pattern matcher: parsing a small pattern language, matching, groups, replacing"}
ASK = "In {file}: {request} Check that it works. When it does, reply with only: done.\n"
HOW = "\nRead what you need with one command. Then make the change and check it in a second one. Nobody reads the code: no comments, short names."
PARTS = """
`{tool} {file} NAME ..` prints these functions, what they use and who uses them. To replace or add functions and then print the values of calls:
{tool} {file} {calls} <<'E'
{new}
E"""
FORM_IS = "\n{file} is Python that leaves out `def`, commas, colons after headers, `return` before a function's last value, imports and `f` before texts; plain Python works in it too."
TEXT = {"python": "", "python-tight": "", "python-parts": PARTS.replace("{tool}", "p").replace("{calls}", "'f(1, 2)' 'g(\"a\")'").replace("{new}", "def f(a, b):\n    return a + b"),
    "short": FORM_IS + PARTS.replace("{tool}", "b").replace("{calls}", "'f(1 2)' 'g(\"a\")'").replace("{new}", "f(a b)\n  a + b")}
FORM = {"python": lambda s: s, "python-parts": lambda s: s, "python-tight": lambda s: ast.unparse(ast.parse(s)) + "\n", "short": respell}


def programs(group="dev"): return {f.stem: json.loads(f.read_text()) for f in sorted(MODULES[group].glob("*.json"))}


def make():
    """The programs of FRESH and CLASSES as modules.py makes them, without a look at what BAIFAI does with them. Kept whatever it does."""
    modules.DIR = MODULES["fresh"]; plain = modules.MODULE; klass = plain.replace("; no classes, floats,", "; no floats,").replace("use shared helpers.", "are the way in; behind them two to four classes with methods do the work.")
    assert klass.count("classes with methods") == 1 and "no classes" not in klass
    for group, text in ((FRESH, plain), (CLASSES, klass)):
        modules.MODULE = text
        with cf.ThreadPoolExecutor(4) as ex:
            for k, r in zip(group, ex.map(lambda k: modules.make(k, group[k]), group)): print(k, len(r["source"].splitlines()), "lines,", len(r["changes"]), "requests,", len(r["dropped"]), "dropped")


def spelled(x):
    """The program in the short form: respelled if that gives the same answers to all calls that are asked of it, else as it stands."""
    calls = [q["call"] for q in x["questions"]] + [c for h in x["changes"] for c in h["calls"]]; new = respell(x["source"])
    want = {"calls": calls, "answers": [["fails", ""] if g[0] == "!" else ["ok", g] for g in modules.run(x["source"], calls)]}
    with tempfile.TemporaryDirectory() as d:
        f = Path(d, "p.b"); f.write_text(new); return x["source"] if wrong("short", f, want) else new


def one(a, arm, k, i, x, c, rep):
    name = k + (".b" if arm == "short" else ".py")
    prompt = (ASK + TEXT[arm] + HOW).replace("{file}", name).replace("{request}", c["request"])
    # The answers were stored as text; a failure is the name of its exception.
    want = {"calls": c["calls"], "answers": [["fails", ""] if g[0] == "!" else ["ok", g] for g in c["answers"]]}
    t.keep(a, "change", arm, f"{k}{i}", rep, lambda: t.act(a, name, prompt, lambda f: wrong(arm, f, want), spelled(x) if arm == "short" else FORM[arm](x["source"])))


def needed(path, names):
    """All that a reader of these functions needs. A long answer of `b FILE NAME` ends with names that it doesn't show; they are asked for as an agent would, until nothing is left."""
    seen, left, out = set(), list(names), []
    while left:
        text = t.short_b.parts(path, left)[1]; seen |= set(left); more = t.re.findall(r"^# and those (.*)$", text, t.re.M)
        for p in t.re.split(r"\n(?=\S)", t.re.sub(r"^# .*\n?", "", text, flags=t.re.M).strip()):
            if p not in out: out.append(p)
        left = [n for l in more for n in l.split() if n not in seen]
    return "\n".join(out)


def read(a, arm, k, x, i):
    """One question on one sheet: the program, a call, and its answer as JSON. Nothing can be run."""
    f = t.RUNS / a.dir / f"read-{a.model}-{arm}-{k}{i}.json"; q = x["questions"][i]
    if not f.exists():
        code, call = x["source"], q["call"]
        if arm != "python":
            code = spelled(x); call = t.call(call)
            if arm == "short-part":
                with tempfile.TemporaryDirectory() as d: g = Path(d, "p.b"); g.write_text(code); code = needed(g, [q["fn"]])
        ask = (FORM_IS.replace("{file}", "This").strip() + "\n\n" if arm != "python" else "") + code.strip() + f"\n\nWhat does this call give? Work it out by reading; nothing can be run.\n\n{call}\n\nReply with only the value as JSON: lists and tuples as arrays, maps as objects, their keys as texts."
        text, u = t.ask(a.model, ask, a.effort, "You are a careful programmer.")
        try: got = json.loads(modules.strip(text))
        except ValueError: got = text
        def same(v): return [same(e) for e in v] if isinstance(v, (list, tuple)) else {str(m): same(n) for m, n in v.items()} if isinstance(v, dict) else v
        f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps({"kind": "read", "model": a.model, "effort": a.effort, "arm": arm, "task": f"{k}{i}", "right": same(got) == same(ast.literal_eval(q["answer"])), "usage": u, "prompt": ask, "reply": text, "want": q["answer"]}, indent=1, ensure_ascii=False) + "\n")
    return json.loads(f.read_text())


def compare(rs):
    """Every arm against ordinary Python: the mean of the logarithms over the questions, with a 95% interval."""
    import math, random, statistics as st
    of = {(r["arm"], r["task"]): r for r in rs}; arms = sorted({r["arm"] for r in rs})
    for arm in arms:
        v = [r for r in rs if r["arm"] == arm]; print(f"{arm:11} {sum(r['right'] for r in v)} of {len(v)} right, input {st.mean(r['usage']['input'] for r in v):.0f}, output {st.mean(r['usage']['output'] for r in v):.0f}")
        for what, g in (("all tokens", lambda u: u["input"] + u["output"]), ("output", lambda u: u["output"]), ("input + 5 x output", lambda u: u["input"] + 5 * u["output"])):
            d = [math.log(g(r["usage"]) / g(of["python", r["task"]]["usage"])) for r in v if arm != "python"]
            if d:
                z = random.Random(1); m = sorted(st.mean(z.choices(d, k=len(d))) for _ in range(10000)); e = lambda y: f"{100 * (math.exp(y) - 1):+.1f}%"
                print(f"            {what}: {e(st.mean(d))} ({e(m[250])} to {e(m[9750])})")


def wrong(arm, path, x):
    """As trial.wrong, but why a call fails doesn't matter."""
    if not path.exists(): return "no program"
    if arm != "short": have = t.answers(path.read_text(), x["calls"])
    else:
        r = t.report(path, [t.call(c) for c in x["calls"]]); found = [l for l in r.split("\n") if not t.re.match(r"line \d+: |\d+ of \d+ tests pass$", l)][-len(x["calls"]):]
        if len(found) < len(x["calls"]): return r[:500]
        have = [("fails", l) if l.startswith("fails: ") else ("ok", t.value(l)) for l in found]
    want = [("fails",) if g[0] == "fails" else ("ok", t.plain(ast.literal_eval(g[1]))) for g in x["answers"]]
    bad = [f"{c} gives {h}, not {w}" for c, h, w in zip(x["calls"], have, want) if h[0] != w[0] or h[0] == "ok" and h[1] != w[1]]
    return f"{len(bad)} of {len(want)} differ: {bad[0][:400]}" if bad else ""


if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("cmd"); p.add_argument("what", nargs="?"); p.add_argument("--dir", default="c1"); p.add_argument("--model", default="sonnet"); p.add_argument("--reps", default="0")
    p.add_argument("--arm", default="python,python-tight,short"); p.add_argument("--effort", default="low"); p.add_argument("--jobs", type=int, default=4); p.add_argument("--group", default="dev"); a = p.parse_args(); X = programs(a.group)
    if a.cmd == "make": make()
    elif a.cmd == "read":
        with cf.ThreadPoolExecutor(a.jobs) as ex: compare(list(ex.map(lambda j: read(a, *j), [(arm, k, x, i) for k, x in X.items() for i in range(min(2, len(x["questions"]))) for arm in ("python", "short", "short-part")])))
    elif a.cmd == "sizes":
        import tiktoken
        n = lambda s: len(tiktoken.get_encoding("o200k_base").encode(s)); rows = [[n(f(x["source"])) for f in FORM.values()] for x in X.values()]
        for k, r in [*zip(X, rows), ("all", [sum(c) for c in zip(*rows)])]: print(f"{k:10}", *(f"{arm} {v:6}" for arm, v in zip(FORM, r)), f"short against python {100 * (r[3] / r[0] - 1):+.1f}%, against tight {100 * (r[3] / r[2] - 1):+.1f}%")
    else:
        t.box_works(); lo, _, hi = a.reps.partition("-")
        with cf.ThreadPoolExecutor(a.jobs) as ex:
            for f in cf.as_completed([ex.submit(one, a, arm, k, i, x, c, rep) for rep in range(int(lo), int(hi or lo) + 1) for k, x in X.items() for i, c in enumerate(x["changes"]) for arm in a.arm.split(",")]): f.result()
