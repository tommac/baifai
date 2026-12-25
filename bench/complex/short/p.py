"""p FILE.py [NAME ..] [CALL ..] [< NEW]: what `b` does for a program in the short form, for one in Python. A test harness:
it tells how much of a difference comes from the language and how much from reading and changing a program by its parts."""
import ast, re, subprocess, sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from b import given, parts  # noqa: E402

path, args, new = sys.argv[1], sys.argv[2:], given(); names = [a for a in args if re.fullmatch(r"[^\W\d]\w*", a)]; bad = 0
if new.strip():
    try: ast.parse(new)
    except SyntaxError as e: sys.exit(f"line {e.lineno}: {e.msg}")
    bad, r = parts(path, (), new)
    if r: print(r)
if names and not bad: bad, r = parts(path, names); print(r)
calls = [a for a in args if a not in names]
if calls and not bad:
    code = f"import sys\nsys.path.insert(0, {str(Path(path).resolve().parent)!r})\nimport {Path(path).stem} as m\nfor c in sys.argv[1:]:\n    try: print(repr(eval(c, vars(m))))\n    except Exception as e: print('fails:', type(e).__name__ + ':', e)\n"
    r = subprocess.run(["python3", "-B", "-c", code, *calls], capture_output=True, text=True); print((r.stdout + r.stderr).rstrip("\n"))
sys.exit(bad)
