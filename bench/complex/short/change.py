"""Changes to programs of about 300 lines by an agent with tools: the same program in Python and in the short form. A test harness.

  change.py sizes                                      visible tokens of the programs, no model calls
  change.py run --dir D [--model M] [--reps 0-1] [--arm python,python-parts,python-tight,short]
  trial.py score D                                     the table, no model calls

The programs, requests and hidden calls are those of modules.py. The short program is the Python one with nothing changed but the
spelling (respell.py), and gives the same answers to all calls. python-parts is Python with the tool p.py, which shows and
replaces single functions as `b` does. python-tight is the Python program as `ast.unparse` writes it: no blank lines, no comments."""
import argparse, ast, concurrent.futures as cf, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(HERE.parent)]
import trial as t  # noqa: E402
from respell import respell  # noqa: E402

MODULES = HERE.parent / "modules"
ASK = "In {file}: {request} Check that it works. When it does, reply with only: done.\n"
HOW = "\nRead what you need with one command. Then make the change and check it in a second one. Nobody reads the code: no comments, short names."
PARTS = """
`{tool} {file} NAME ..` prints these functions, what they use and who uses them. To replace or add functions and then print the values of calls:
{tool} {file} {calls} <<'E'
{new}
E"""
TEXT = {"python": "", "python-tight": "", "python-parts": PARTS.replace("{tool}", "p").replace("{calls}", "'f(1, 2)' 'g(\"a\")'").replace("{new}", "def f(a, b):\n    return a + b"),
    "short": "\n{file} is Python that leaves out `def`, commas, colons after headers, `return` before a function's last value, imports and `f` before texts; plain Python works in it too." + PARTS.replace("{tool}", "b").replace("{calls}", "'f(1 2)' 'g(\"a\")'").replace("{new}", "f(a b)\n  a + b")}
FORM = {"python": lambda s: s, "python-parts": lambda s: s, "python-tight": lambda s: ast.unparse(ast.parse(s)) + "\n", "short": respell}


def programs(): return {f.stem: json.loads(f.read_text()) for f in sorted(MODULES.glob("*.json"))}


def one(a, arm, k, i, x, c, rep):
    name = k + (".b" if arm == "short" else ".py")
    prompt = (ASK + TEXT[arm] + HOW).replace("{file}", name).replace("{request}", c["request"])
    # The answers were stored as text; a failure is the name of its exception.
    want = {"calls": c["calls"], "answers": [["fails", ""] if g[0] == "!" else ["ok", g] for g in c["answers"]]}
    t.keep(a, "change", arm, f"{k}{i}", rep, lambda: t.act(a, name, prompt, lambda f: wrong(arm, f, want), FORM[arm](x["source"])))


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
    p = argparse.ArgumentParser(); p.add_argument("cmd"); p.add_argument("--dir", default="c1"); p.add_argument("--model", default="sonnet"); p.add_argument("--reps", default="0")
    p.add_argument("--arm", default="python,python-tight,short"); p.add_argument("--effort", default="low"); p.add_argument("--jobs", type=int, default=4); a = p.parse_args(); X = programs()
    if a.cmd == "sizes":
        import tiktoken
        n = lambda s: len(tiktoken.get_encoding("o200k_base").encode(s)); rows = [[n(f(x["source"])) for f in FORM.values()] for x in X.values()]
        for k, r in [*zip(X, rows), ("all", [sum(c) for c in zip(*rows)])]: print(f"{k:10}", *(f"{arm} {v:6}" for arm, v in zip(FORM, r)), f"short against python {100 * (r[3] / r[0] - 1):+.1f}%, against tight {100 * (r[3] / r[2] - 1):+.1f}%")
    else:
        t.box_works(); lo, _, hi = a.reps.partition("-")
        with cf.ThreadPoolExecutor(a.jobs) as ex:
            for f in cf.as_completed([ex.submit(one, a, arm, k, i, x, c, rep) for rep in range(int(lo), int(hi or lo) + 1) for k, x in X.items() for i, c in enumerate(x["changes"]) for arm in a.arm.split(",")]): f.result()
