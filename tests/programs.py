#!/usr/bin/env python3
"""The programs that agents wrote in the short form, as they stand in the records of the trials: each has to go on giving what it gave.

    python3 -B tests/programs.py [--record [--repair]] [--only TEXT] [--jobs N]        SHORT and SHORT_LIB name other tools than target/short/short

The 240 first programs on 60 topics came without a test; they have to run, or to be refused as before. Those of the trials and the changed programs of v1
have the hidden calls that they were judged by, with Python's answers. tests/programs.txt says of each one whether its types are found, whether it runs,
is refused, or gives all hidden answers (`right`), and a digest of all that it prints. Any difference is a failure until somebody has looked at it:
`--record` writes the new state, and the diff of that file shows what became of each program. Programs from before 25 December are left out: the short
form was spelled another way then, and nothing in a file says so.

Since then a program says which meaning of the short form it was written for (`!b2` in its first line, none is 1), and `meaning` in toolchain/short.bfc says which
one the compiler has. When a program that ran gives something else, that number has to go up, or `--record` refuses. `--repair` records it all the same: only
where the old output was wrong by what the meaning promises, so that no right program changes. A test harness, not part of the product.
"""
import argparse, ast, concurrent.futures as cf, hashlib, json, os, pathlib, re, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
HERE, KNOWN = ROOT / "bench/complex", ROOT / "tests/programs.txt"
sys.dont_write_bytecode = True; sys.path[:0] = [str(HERE / "short")]
from b import value  # noqa: E402  how a printed value reads
SHORT, LIB = os.environ.get("SHORT", str(ROOT / "target/short/short")), os.environ.get("SHORT_LIB", str(ROOT / "toolchain/short_lib.bfc"))
MEANING = int(re.search(r"^fn meaning\(\)->I:(\d+)$", (ROOT / "toolchain/short.bfc").read_text(), re.M)[1])
FIRST = ("s8-F1", "fresh-C-full", "fresh-C-sq3", "fresh-C-sq5", "fresh-C-sq7")
TRIALS = ("j1-A", *(f"s9-I{i}" for i in range(1, 10)), "s9-L1", "s9-L2", "s9-W5", "v1-write")
WRONG = re.compile(r"^(line \d+: (?!fails)|defect|stopped|no end)", re.M)


def spelled(x):
    """A Python value as a literal of the short form."""
    if isinstance(x, bool) or x is None: return str(x).lower()
    if isinstance(x, str): return json.dumps(x, ensure_ascii=False)
    if isinstance(x, list): return "[" + " ".join(map(spelled, x)) + "]"
    if isinstance(x, tuple): return "(" + " ".join(map(spelled, x)) + (",)" if len(x) == 1 else ")")
    if isinstance(x, dict): return "{" + " ".join(spelled(k) + ": " + spelled(v) for k, v in x.items()) + "}"
    return str(x)


def call(text):
    e = ast.parse(text, mode="eval").body
    try: return f"{e.func.id}({' '.join([spelled(ast.literal_eval(a)) for a in e.args] + [f'{k.arg}={spelled(ast.literal_eval(k.value))}' for k in e.keywords])})"
    except ValueError: return text  # an argument such as "a" * 3: the short form reads Python's spelling too


def plain(x):
    """Lists and tuples are equal, and so are an empty list, tuple and map."""
    if isinstance(x, (set, frozenset)): return tuple(sorted(map(plain, x), key=lambda y: (type(y).__name__, y)))
    if isinstance(x, (list, tuple)): return tuple(map(plain, x))
    if isinstance(x, dict): return {plain(k): plain(v) for k, v in x.items()} or ()
    return x


def stored():
    """name -> (program, hidden calls, their answers)."""
    out = {}
    for group in FIRST:
        for f in sorted((HERE / "runs" / group).glob("first-*.json")): out[f"{group}/{f.stem}"] = json.loads(f.read_text())["source"], [], []
    for f in sorted(f for group in TRIALS for f in (HERE / "runs" / group).glob("*.json")):
        run = json.loads(f.read_text())
        if not str(run.get("arm")).startswith("short") or not run["passed"]: continue
        tasks = [json.loads((HERE / "short/tasks" / f"{task}.json").read_text()) for task in run["task"].split("+")]
        out[f"{f.parent.name}/{f.stem}"] = run["final"], [c for t in tasks for c in t["calls"]], [("fails",) if kind == "fails" else ("ok", plain(ast.literal_eval(text))) for t in tasks for kind, text in t["answers"]]
    for f in sorted((HERE / "runs/v1-change").glob("*-short-*.json")):
        run = json.loads(f.read_text())
        if run["arm"] != "short": continue
        at = re.fullmatch(r"(\D+)(\d+)", run["task"]); change = json.loads((HERE / "short/modules" / f"{at[1]}.json").read_text())["changes"][int(at[2])]
        out[f"v1-change/{f.stem}"] = run["final"], change["calls"], [("fails",) if text[0] == "!" else ("ok", plain(ast.literal_eval(text))) for text in change["answers"]]
    return out


def today(program):
    """The program as one of the present meaning, and how many lines that adds."""
    if MEANING == 1: return program, 0
    return (re.sub(r"^!b\d*", f"!b{MEANING}", program), 0) if re.match(r"!b\d*( |$)", program.split("\n")[0]) else (f"!b{MEANING}\n{program}", 1)


def ask(folder, name, program, calls, answers):
    """(its state in one word, a digest of what it prints, what it prints)"""
    program, more = today(program); path = pathlib.Path(folder, name.replace("/", "-") + ".b"); path.write_text(program.rstrip("\n") + "\n" + "".join(f"show {call(c)}\n" for c in calls))
    def go(*command):
        try: done = subprocess.run(["/bin/sh", "-c", 'ulimit -s 65520; ulimit -t 400; exec "$@"', "sh", *command], cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, timeout=1500)
        except subprocess.TimeoutExpired: return 99, "no end after 1500 seconds"
        return done.returncode, re.sub(r"\bline (\d+)", lambda m: f"line {int(m[1]) - more}", (done.stdout + done.stderr).decode(errors="replace").replace(str(path), "p.b").replace(path.name, "p.b"))
    code, found = go(SHORT, LIB, path.name, path.stem + ".bfc"); typed = "typed" if code == 0 and not WRONG.search(found) else "free"
    code, out = go(SHORT, "run", path.name); state = "runs" if code in (0, 1) and not WRONG.search(out) else "refused"
    if calls and state == "runs":
        lines = [l for l in out.rstrip("\n").split("\n") if not re.match(r"line \d+: |\d+ of \d+ tests pass$", l)][-len(calls):]
        try: state = "right" if [("fails",) if l.startswith("fails: ") else ("ok", value(l)) for l in lines] == answers else "wrong"
        except (ValueError, IndexError, SyntaxError): state = "wrong"
    return f"{typed} {state}", hashlib.sha256(out.encode()).hexdigest()[:16], out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--record", action="store_true"); ap.add_argument("--repair", action="store_true"); ap.add_argument("--only", default=""); ap.add_argument("--jobs", type=int, default=6); a = ap.parse_args()
    jobs = {name: job for name, job in stored().items() if a.only in name}
    with tempfile.TemporaryDirectory() as folder, cf.ThreadPoolExecutor(a.jobs) as pool: found = dict(zip(jobs, pool.map(lambda name: ask(folder, name, *jobs[name]), jobs)))
    old = dict(line.split(" ", 1) for line in KNOWN.read_text().splitlines()) if KNOWN.exists() else {}; meant = int(old.pop("meaning", 1))
    new = {name: f"{state} {digest}" for name, (state, digest, _) in found.items()}; differ = [name for name in new if old.get(name) != new[name]]
    gone = sorted(old.keys() - new.keys()) if not a.only else []
    other = [name for name in differ if name in old and old[name].split()[1] in ("right", "runs") and old[name].split()[1:] != new[name].split()[1:]] if MEANING == meant and not a.repair else []
    if a.record and not other: KNOWN.write_text(f"meaning {MEANING}\n" + "".join(f"{name} {row}\n" for name, row in sorted({**(old if a.only else {}), **new}.items())))
    count = lambda word: sum(word in row.split() for row in new.values())
    print(f"{len(new)} programs: {count('typed')} with types; {count('right')} give all hidden answers, {count('wrong')} don't, {count('runs')} have none and run, {count('refused')} are refused. {len(differ)} other than recorded")
    for name in differ[:20]: print(f"  {name}: recorded {old.get(name)}, now {new[name]}\n      " + "\n      ".join(line[:200] for line in found[name][2].rstrip().split("\n")[:6]))
    if gone: print("  recorded, but no longer stored:", *gone)
    if other: print(f"  {len(other)} programs that ran give something else, and the short form's meaning still has the number {MEANING}: raise `meaning` in toolchain/short.bfc, or record it with --repair if the old output was wrong")
    if MEANING != meant and not a.record: print(f"  the meaning has the number {MEANING} now, recorded is {meant}: --record")
    sys.exit(bool(other or (differ or gone or not new or MEANING != meant) and not a.record))


if __name__ == "__main__": main()
