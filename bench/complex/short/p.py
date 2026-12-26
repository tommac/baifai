"""p FILE.py [NAME ..] [CALL ..] [< NEW]: what `b` does for a program in the short form, for one in Python. A test harness:
it tells how much of a difference comes from the language and how much from reading and changing a program by its parts."""
import ast, re, subprocess, sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from b import given, parts  # noqa: E402

path, args, new = sys.argv[1], sys.argv[2:], given(); text = Path(path).read_text(); bad, shows = 0, ""
names = [a for a in args if re.fullmatch(r"[^\W\d]\w*(\.[^\W\d]\w*)?", a) and ("." not in a or re.search(rf"^class +{a.split('.')[0]}\b", text, re.M))]
defs = [a for a in args if re.match(r"@|def |class ", a)]; new = "\n".join([new, *defs])
if new.strip():
    try: ast.parse(new)
    except SyntaxError as e: sys.exit(f"line {e.lineno}: {e.msg}")
    bad, r, shows = parts(path, (), new)
    if r: print(r)
if names and not bad: bad, r, _ = parts(path, names); print(r)
calls = [a for a in args if a not in names and a not in defs] + ([shows] if shows.strip() else [])
if calls and not bad:
    code = f"""import sys
sys.path.insert(0, {str(Path(path).resolve().parent)!r})
import {Path(path).stem} as m
for c in sys.argv[1:]:
    try:
        try: e = compile(c, "call", "eval")
        except SyntaxError: exec(c, vars(m))
        else:
            r = eval(e, vars(m))
            if not c.startswith("print("): print(repr(r))
    except Exception as e: print("fails:", type(e).__name__ + ":", e)
"""
    r = subprocess.run(["python3", "-B", "-c", code, *calls], capture_output=True, text=True); print((r.stdout + r.stderr).rstrip("\n"))
sys.exit(bad)
