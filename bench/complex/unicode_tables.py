#!/usr/bin/env python3
"""Writes the character tables of src/brief/lib_wide.brief from this Python's own Unicode data."""
import pathlib, sys
F = pathlib.Path(__file__).parents[2] / "src/brief/lib_wide.brief"
LO, HI = 0x80, 0x530
def flags(c):
    s = chr(c); title = s.istitle() and not s.isupper()
    return s.isalpha() + 2 * s.isalnum() + 4 * (s.isupper() or title) + 8 * (s.islower() or title) + 16 * (s.isdigit() or s.isdecimal() or s.isnumeric()) + 32 * (not s.isprintable())
def two(c, f):
    r = f(chr(c)); return r if len(r) == 1 and 0x80 <= ord(r) < 0x800 and not (f is str.upper and chr(c).title() != r) and c != 0x3A3 else None
def runs():
    out = []
    for c in range(HI, sys.maxunicode + 1):
        s = chr(c); v = flags(c) + 64 * (s.upper() != s or s.lower() != s)
        if out and out[-1][2] == v: out[-1][1] = c
        else: out.append([c, c, v])
    return out
if __name__ == "__main__":
    q = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\0", "\\0") + '"'
    up, lo = ("".join(two(c, f) or "??" for c in range(LO, HI)) for f in (str.upper, str.lower))
    # Marks of unassigned and control characters stay out of the source file.
    clean = lambda t: "".join("??" if ord(x) < 0xA1 and x != "?" or x == "\xad" else x for x in t)
    t = F.read_text().split("# Tables, written by bench/complex/unicode_tables.py.\n")[0]
    t += "# Tables, written by bench/complex/unicode_tables.py.\n"
    t += "_wflags(): return " + q("".join(chr(32 + flags(c)) for c in range(LO, HI))) + "\n_wup(): return " + q(clean(up)) + "\n_wlo(): return " + q(clean(lo)) + "\n"
    t += "# Eight hexadecimal digits a run: its first character and its flags.\n_wruns(): return " + q("".join(f"{a:06x}{v:02x}" for a, _, v in runs())) + "\n"
    F.write_text(t); print(len(runs()), "runs,", len(t), "characters")
