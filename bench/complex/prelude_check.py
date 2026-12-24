#!/usr/bin/env python3
"""The Python prelude of `!brief` against the standard library, on random texts. No model calls."""
import html, pathlib, random, textwrap
g = {}; exec((pathlib.Path(__file__).resolve().parents[2] / "src/brief/prelude.py").read_text(), g)
R = random.Random(5); W = ["a", "to", "well-known", "x-y-z", "state-of-the-art", "--", "end--start", "-", "e-mail", "don't", "3-4", "a--b", "https://x.org/a-b", "supercalifragilistic", "(so)", "-flag", "--opt", "semi;", "é-tude", "\t", "\n", "  "]
bad = n = 0
for _ in range(40000):
    t = "".join(R.choice(W) + R.choice([" ", " ", " ", "  ", "", "\n"]) for _ in range(R.randrange(9))); w = R.randrange(1, 24)
    for a, b in ((g["textwrap_wrap"](t, w), textwrap.wrap(t, w)), (g["textwrap_wrap"](t, w + 4, "* ", "  "), textwrap.wrap(t, w + 4, initial_indent="* ", subsequent_indent="  ")), (g["textwrap_fill"](t, w), textwrap.fill(t, w)),
                 (g["html_escape"](t + "<&'\">"), html.escape(t + "<&'\">")), (g["textwrap_indent"](t, "> "), textwrap.indent(t, "> ")), (g["textwrap_shorten"](t, w + 6), textwrap.shorten(t, w + 6))):
        n += 1
        if a != b:
            bad += 1
            if bad < 6: print(repr(t), w, a, b)
print(f"{n - bad} of {n} results equal the standard library")
