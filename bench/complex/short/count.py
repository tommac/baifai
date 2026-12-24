"""Visible tokens of programs in the short form against Python that is written just as tightly.

  count.py            needs tiktoken. A test harness; the short form has no compiler yet, so only the Python runs.

The Python next to each .b file makes the same simplifications. It must still give what the program in pairs/ gives.
"""
import re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
import pairs as p  # noqa: E402

total, wrong = [0, 0], 0
for f in sorted(HERE.glob("*.b")):
    name, tight = f.stem, p.bare(f.with_suffix(".py").read_text())
    short = "\n".join(l for l in f.read_text().split("\n") if l.strip())
    new = {}
    exec(tight, new)
    source, old = p.python(name)
    calls = [c for c in re.findall(r"^# >>> (.*)$", source, re.M) if "None" not in c]
    bad = [c for c in calls if p.py(eval(c, new)) != p.py(eval(c, old))]
    a, b, wrong = p.n(tight), p.n(short), wrong + len(bad)
    total = [total[0] + a, total[1] + b]
    print(f"{name:22} Python {a:5}  short {b:5} ({b / a * 100 - 100:+.0f}%)  {len(calls) - len(bad)} of {len(calls)} Python calls as before {bad or ''}")
print(f"{'TOTAL':22} Python {total[0]:5}  short {total[1]:5} ({total[1] / total[0] * 100 - 100:+.0f}%)")
sys.exit(wrong > 0)
