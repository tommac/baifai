#!/usr/bin/env python3
"""b FILE.b: compile a program in the short form to a native program that runs its tests, and run it. A test harness.

The compiled program prints everything an agent needs. The tools stand next to this file, or variables name them."""
import ast, concurrent.futures as cf, os, re, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = {k: os.environ.get(k, str(HERE / v)) for k, v in (("BAIFAI", "baifai"), ("BAIFAI_COMPILER", "rebuilt.bf"), ("SHORT", "short"), ("SHORT_LIB", "short_lib.bfc"), ("NATIVE", "native"), ("NATIVE_RT", "native_rt.bf"))}
os.environ["BAIFAI_COMPILER"] = TOOL["BAIFAI_COMPILER"]
WRONG = re.compile(r"^(line \d+: |defect in the compiler|no end after|stopped: )", re.M)
SECONDS = 30  # of the processor; the clock says more on a busy computer


def made_up(run):
    """Calls like those of the tests that the program makes up itself, with new results: more rounds as long as they take no longer than a second."""
    def one(k):
        best = ""
        for n in (100, 300, 1000, 3000, 10000, 30000):
            r = run("vary", str(k), str(n))
            if r.startswith(("no end", "stopped")): break
            best = r.strip()
        return best
    n = run("vary").strip()
    with cf.ThreadPoolExecutor(3) as ex: return "\n".join(filter(None, ex.map(one, range(int(n) if n.isdigit() else 0))))


def tests(path, extra=(), more=False):
    """The program's own report. It ends with the values of the calls `extra`, one per line, and the count of tests; or, if all is well, with `more` calls."""
    text = Path(path).read_text(); text += "" if text.endswith("\n") else "\n"
    with tempfile.TemporaryDirectory() as d:
        b, bfc, bf, exe = (f"{d}/p{e}" for e in (".b", ".bfc", ".bf", ""))
        Path(b).write_text(text + "".join(f"show {c}\n" for c in extra))
        for cmd in ([TOOL["SHORT"], TOOL["SHORT_LIB"], b, bfc], [TOOL["BAIFAI"], "assemble", bfc, bf], [TOOL["NATIVE"], bf, TOOL["NATIVE_RT"], exe]):
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode or "error[" in r.stdout + r.stderr or "E_" in r.stderr:
                return ("" if cmd[0] == TOOL["SHORT"] else "defect in the compiler: ") + (r.stdout + r.stderr).replace(f"{d}/p.b: ", "").strip()[:500]
        os.chmod(exe, 0o755)

        def run(*which):
            r = subprocess.run(["/bin/sh", "-c", f'ulimit -s 65520; ulimit -t {1 if which[:1] == ("vary",) else SECONDS}; exec "$@"', "sh", exe, *which], capture_output=True, text=True)
            if r.returncode in (-24, -9, 152, 137): return f"no end after {SECONDS} seconds"
            return r.stdout if r.returncode in (0, 1) and r.stdout else f"stopped: {r.stderr.strip()[:200]} (status {r.returncode})"
        out = run()
        if not out.startswith(("no end", "stopped")):
            new = made_up(run) if more and not WRONG.search(out) else ""
            return out.rstrip("\n") + (f"\ncalls like these:\n{new}" if new else "")
        # One test stopped the rest: find it.
        lines = [i for i, l in enumerate(text.split("\n"), 1) if re.match(r"(\?|show) ", l)] + [0] * len(extra)
        for n, line in enumerate(lines):
            one = run(str(n))
            if one.startswith(("no end", "stopped")): return f"line {line}: {one}"
        return out


def value(text, named={}):
    """A printed value as Python has it; lists, tuples, records and trees become tuples, which start with `named[NAME]`."""
    ts = re.findall(r'"(?:[^"\\]|\\.)*"|-?\d+|set\(\[|\w+\(?|[][(){}]', text)
    def read(i):
        t = ts[i]
        if t[0] == '"': return ast.literal_eval(t), i + 1
        if re.fullmatch(r"-?\d+", t): return int(t), i + 1
        if t in "[{" or t[-1] in "([":
            out, i = [], i + 1
            while ts[i] not in "])}": v, i = read(i); out.append(v)
            i += 2 if t == "set([" else 1
            return (dict(zip(out[::2], out[1::2])) or () if t == "{" else named.get(t[:-1], ()) + tuple(out)), i
        return {"true": True, "false": False, "none": None}.get(t, named.get(t, t)), i + 1
    return read(0)[0]


if __name__ == "__main__":
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_file(): sys.exit("usage: b FILE.b compiles the program and runs its `?` and `show` lines")
    r = tests(sys.argv[1], more=True); print(r)
    # A `show` that prints a failure isn't an error. Compile errors and failed tests start with their line.
    sys.exit(bool(WRONG.search(r.split("\ncalls like these:\n")[0])))
