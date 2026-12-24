"""Visible tokens of programs in the short form against Python that is written just as tightly.

  count.py            needs tiktoken. A test harness. check.py compiles and runs the short programs.

The tight Python lives outside this repository, in the folder TIGHT names (~/code/baifai-python-reference/short). It makes
the same simplifications as the short program and must still give what the program in pairs/ gives.
"""
import os, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TIGHT = Path(os.environ.get("TIGHT", Path.home() / "code/baifai-python-reference/short"))
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import pairs as p  # noqa: E402
from more import MORE  # noqa: E402


def answer(call, names):
    try:
        return p.py(eval(call, names))
    except (ValueError, KeyError, IndexError, TypeError):
        return "an error"


total, wrong = [0, 0], 0
for f in sorted(HERE.glob("*.b")):
    name, tight = f.stem, p.bare((TIGHT / f"{f.stem}.py").read_text())
    short = "\n".join(l for l in f.read_text().split("\n") if l.strip())
    new = {}
    exec(tight, new)
    source, old = p.python(name)
    calls = [c for c in re.findall(r"^# >>> (.*)$", source, re.M) if "None" not in c] + MORE.get(name, [])
    bad = [c for c in calls if answer(c, new) != answer(c, old)]
    a, b, wrong = p.n(tight), p.n(short), wrong + len(bad)
    total = [total[0] + a, total[1] + b]
    print(f"{name:22} Python {a:5}  short {b:5} ({b / a * 100 - 100:+.0f}%)  {len(calls) - len(bad)} of {len(calls)} Python calls as before {bad or ''}")
print(f"{'TOTAL':22} Python {total[0]:5}  short {total[1]:5} ({total[1] / total[0] * 100 - 100:+.0f}%)")
sys.exit(wrong > 0)
