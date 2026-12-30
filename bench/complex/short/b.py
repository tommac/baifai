#!/usr/bin/env python3
"""b FILE.b [NAME ..] [CALL ..] [< NEW]: compile a program in the short form to a native program that runs its tests, and run it. A test harness.

The compiled program prints everything an agent needs. The tools stand next to this file, or variables name them."""
import ast, concurrent.futures as cf, os, re, select, stat, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = {k: os.environ.get(k, str(HERE / v)) for k, v in (("BAIFAI", "baifai"), ("BAIFAI_COMPILER", "rebuilt.bf"), ("SHORT", "short"), ("SHORT_LIB", "short_lib.bfc"), ("NATIVE", "native"), ("NATIVE_RT", "native_rt.bf"))}
os.environ["BAIFAI_COMPILER"] = TOOL["BAIFAI_COMPILER"]
WRONG = re.compile(r"^(line \d+: |defect in the compiler|no end after|stopped: )", re.M)
LIMIT = re.compile(r"needs more than 62 bits|no whole number comes of inf here|the recursion is too deep|a negative power is no whole number|: with types ")  # what a program with types can't do, but one without can
KEYS = re.compile(r"\b(defaultdict|Counter|__missing__)\b")  # types don't tell such a map from a plain one: where they miss a key, the program runs again without them
SECONDS = 30  # of the processor; the clock says more on a busy computer
WAY = os.environ.get("WAY", "")  # first: thirty million steps without types; free: every program runs without types; typed: only programs whose types can be found run; else the second where it can, the first for the rest


def made_up(run, used):
    """Calls that the program makes up itself, with new results. Texts that one function accepts where it refuses others are offered to all. More rounds follow as long as they should take less than 2 seconds, until two results say something; `used` tells what a run took of the processor. A function without parameters runs once."""
    def says(t): return sum(min(9, len(re.findall(r"\w+", l.split(" = ", 1)[1]))) for l in t.split("\n") if " = " in l)
    def one(k, rounds, limit, words=None):
        best, at = "", 0
        if k in plain:
            if words is not None: return ""
            r = run("vary", str(k), "0"); return f"{plain[k]}(): {r}" if r.startswith(("no end", "stopped")) else r.strip()
        for n in rounds:
            if at and at[1] * n / at[0] > limit: break
            r = run("vary", str(k), str(n), *(words or ())); at = n, used.get((k, n), 0)
            if r.startswith(("no end", "stopped")): break
            if says(r) >= says(best): best = r.strip()   # a longer search takes another way, and may miss what a shorter one has found
            if words is not None and n > 9999 and sum(len(re.findall(r"\w+", l.split(" = ")[1])) > 1 for l in best.split("\n") if " = " in l) > 1: break
        return best
    n, *names = (run("vary").split() or ["0"]); ks = range(int(n) if n.isdigit() else 0); plain = {int(k): f for w in names for k, _, f in [w.partition(":")]}
    with cf.ThreadPoolExecutor(4) as ex:
        first = list(ex.map(lambda k: one(k, (100, 1000, 4000, 16000), 0.3), ks))
        told = [l.split(" = ", 1) for r in first if " fails: " in r for l in r.split("\n") if " fails: " not in l and " = " in l]
        words = list(dict.fromkeys(ast.literal_eval(w) for i in (0, 1) for l in told for w in re.findall(r'"(?:[^"\\]|\\.)+"', l[i]) if i < 1 or len(w) < 24))[:24]
        return "\n".join(l for a, b in zip(first, ex.map(lambda k: one(k, (500, 4000, 12000, 25000, 50000, 100000), 2, words), ks)) for l in (b or a).split("\n") if l and ": with types " not in l)


def as_line(call):
    """A call as a line of the program: what it is worth is shown; statements show what they show."""
    bare = re.sub(r'"(?:[^"\\]|\\.)*"' + r"|'(?:[^'\\]|\\.)*'", '""', call)
    return (call if re.search(r"\n|;|^\s*(print *\(|(show|for|if|try|while|import|from) |\?|[\w, ]+=(?!=))", bare) else f"show {call}").rstrip("\n") + "\n"


def tests(path, extra=(), more=False, way=WAY, seconds=SECONDS):
    """The program's own report. It ends with the values of the calls `extra`, one per line, and the count of tests; or, if all is well, with `more` calls."""
    text = Path(path).read_text(); text += "" if text.endswith("\n") else "\n"
    with tempfile.TemporaryDirectory() as d:
        b, bfc, bf, exe = (f"{d}/p{e}" for e in (".b", ".bfc", ".bf", ""))
        Path(b).write_text(text + "".join(map(as_line, extra)))
        go = [exe]
        for cmd in ([TOOL["SHORT"], TOOL["SHORT_LIB"], b, bfc], [TOOL["BAIFAI"], "assemble", bfc, bf], [TOOL["NATIVE"], bf, TOOL["NATIVE_RT"], exe]):
            if way in ("free", "first"): go = [TOOL["SHORT"], "run" if way == "free" else way, b]; break
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode or "error[" in r.stdout + r.stderr or "E_" in r.stderr:
                said = (r.stdout + r.stderr).replace(f"{d}/p.b: ", "").strip()[:500]
                if way == "typed": return ("defect in the compiler: " if cmd[0] != TOOL["SHORT"] else "") + said
                go = [TOOL["SHORT"], "run", b]; break   # what has no types beforehand runs without them
        else: os.chmod(exe, 0o755)

        used = {}

        def run(*which):
            vary = which[:1] == ("vary",)
            with tempfile.TemporaryFile() as o, tempfile.TemporaryFile() as e:
                p = subprocess.Popen(["/bin/sh", "-c", f'ulimit -s 65520; ulimit -t {5 if vary and which[2:] != ("0",) else seconds}; exec "$@"', "sh", *go, *which], stdout=o, stderr=e)
                _, status, use = os.wait4(p.pid, 0); p.returncode = code = os.waitstatus_to_exitcode(status)
                if vary and len(which) > 2: used[int(which[1]), int(which[2])] = use.ru_utime + use.ru_stime
                o.seek(0); e.seek(0); out, err = o.read().decode(errors="replace"), e.read().decode(errors="replace")
            if code in (-24, -9, 152, 137): return f"no end after {seconds} seconds"
            return out if code in (0, 1, 3) and out else f"stopped: {err.strip()[:200]} (status {code})"
        out = run()
        if go == [exe] and not way and (LIMIT.search(out) or ("no key" in out or "a key is missing" in out) and KEYS.search(text)): go = [TOOL["SHORT"], "run", b]; out = run()
        if not out.startswith(("no end", "stopped")):
            new = made_up(run, used) if more and go == [exe] and not WRONG.search(out) else ""
            if not new and more and go != [exe] and not out.strip(): return "it runs, but its types can't be told beforehand, so no calls are made up: add lines `show f(..)`"
            return new if new and "\nshow " not in "\n" + text and "\n?" not in "\n" + text else out.rstrip("\n") + (f"\ncalls like these:\n{new}" if new else "")
        if way == "first": return out
        # One test stopped the rest: find it.
        lines = [i for i, l in enumerate(text.split("\n"), 1) if re.match(r"(\?|show) ", l)] + [0] * len(extra)
        for n, line in enumerate(lines):
            one = run(str(n)) if len(lines) > 1 else out
            if one.startswith(("no end", "stopped")): return f"line {line}: {one}"
        return out


def value(text, named={}):
    """A printed value as Python has it; lists, tuples, records and trees become tuples, which start with `named[NAME]`."""
    ts = re.findall(r'"(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?(?:e[-+]?\d+)?|set\(\[|\w+\(?|[][(){}]', text)
    def read(i):
        t = ts[i]
        if t[0] == '"': return ast.literal_eval(t), i + 1
        if re.match(r"-?\d", t): return (int(t) if re.fullmatch(r"-?\d+", t) else float(t)), i + 1
        if t in "[{" or t[-1] in "([":
            out, i = [], i + 1
            while ts[i] not in "])}": v, i = read(i); out.append(v)
            i += 2 if t == "set([" else 1
            return (dict(zip(out[::2], out[1::2])) or () if t == "{" else named.get(t[:-1], ()) + tuple(out)), i
        return {"true": True, "false": False, "none": None}.get(t, named.get(t, t)), i + 1
    return read(0)[0]


def report(path, calls=(), more=False):
    """What `b` prints. The program's own `show` lines and the calls are answered at once, without types: compiling takes seconds, and pays only where running takes longer. How long is counted in steps, so that no answer hangs on the speed of a computer; if the time ends first, that is said. Without any, calls are made up."""
    shows = calls or re.search(r"^(show|print)\b", Path(path).read_text(), re.M); r = tests(path, calls, way="first") if shows and not WAY else ""
    if r and not r.startswith("no end after"): return r
    typed = tests(path, calls, more=more and not shows)
    return f"without types there was no end within {SECONDS} seconds; with types:\n{typed}" if r.startswith(f"no end after {SECONDS} seconds") and not typed.startswith("no end") else typed


def given():
    """What stands on stdin, if a file or a pipe with something in it does."""
    m = os.fstat(0).st_mode
    return sys.stdin.read() if stat.S_ISREG(m) or stat.S_ISFIFO(m) and select.select([0], [], [], 0.5)[0] else ""


def parts(path, names=(), new=""):
    """The functions, classes and values of these names with what they use and who uses them; or the program with those of `new` in place of its own. And the lines of `new` that only show something."""
    with tempfile.TemporaryDirectory() as d:
        Path(f"{d}/new").write_text(new if new.endswith("\n") else new + "\n"); r = subprocess.run([TOOL["SHORT"], *(("put", path, f"{d}/new", f"{d}/out", f"{d}/shows") if new.strip() else ("part", path, *names))], capture_output=True, text=True)
        shows = Path(f"{d}/shows").read_text() if new.strip() and not r.returncode else ""
        if new.strip() and not r.returncode: Path(path).write_text(Path(f"{d}/out").read_text())
    return r.returncode, (r.stdout + r.stderr).rstrip("\n"), shows


if __name__ == "__main__":
    if len(sys.argv) < 2 or not Path(sys.argv[1]).is_file(): sys.exit("usage: b FILE.b [NAME ..] [CALL ..] [< NEW] puts the functions of NEW in place of those of the same name, prints the functions NAME with what they use and who uses them, and the values of `show` lines and calls. Without any, it calls each function")
    path, args, new = sys.argv[1], sys.argv[2:], given(); names = [a for a in args if re.fullmatch(r"[^\W\d]\w*(\.[^\W\d]\w*)?", a)]; defs = [a for a in args if re.match(r"(@|def |class |rec )|\w+\([^\n]*\) *(:|=(?!=)[^\n]*)?\n[ \t]|\w+\([^\n=]*\) *=(?!=)", a)]
    calls = [a for a in args if a not in names and a not in defs]; new = "\n".join([new, *defs])  # a function that is given as a call would be lost
    text = Path(path).read_text(); calls += [n for n in names if "." in n and not re.search(rf"^class +{n.split('.')[0]}\b", text, re.M)]; names = [n for n in names if n not in calls]
    if new.strip() or names:
        bad, r, shows = parts(path, (), new) if new.strip() else (0, "", "")
        if shows: calls.append(shows)
        if names and not bad: bad, r, _ = parts(path, names)
        if r: print(r)
        if bad or names and not calls: sys.exit(bad)
    r = report(path, calls, True); print(r)
    # A `show` that prints a failure isn't an error. Compile errors and failed tests start with their line.
    sys.exit(bool(WRONG.search(r.split("\ncalls like these:\n")[0])))
