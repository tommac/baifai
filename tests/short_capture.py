"""Keep the winning regex captures together, including a last empty iteration."""
import json
from pathlib import Path
import re
import subprocess
import tempfile

# The original python_calls.py disagreement on tree 4f9cdbf9e3.
ORIGINAL = '(?im)(?:\\u00e9|\\w{0,1}[^^a-c]{2}(\\x41µ{2}|é*?[\\n]+a)|([\\dA-Z]*?|aΣa{1,2})([0-9\\WA-Z]+?)??b{0,1})+|\\D* {2}((?=a)(a+?\\w{1,2}[^-\\s]{2,}){,2}|_*?(?:[\\W]Σ)*[x0-9\\w])?'
SIBLINGS = "(?:(?P<first>a)|(?P<second>b))+"


def display(v):
    if v is None:
        return "none"
    if isinstance(v, (list, tuple)):
        left, right = ("[", "]") if isinstance(v, list) else ("(", ")")
        return left + " ".join(map(display, v)) + right
    return json.dumps(v, ensure_ascii=False)


def detail(m):
    return m.lastindex, m.lastgroup, m.span(), m.span(1), m.span(2), m.span(m.lastindex or 0), m.groups()


def check(command):
    cases = [
        ("finditer", ORIGINAL, "Zz中μİ"),
        ("finditer", "(?:()(a)?)+", "a"),
        ("finditer", "(?:(a)?())+", "a"),
        ("finditer", "(?:(a)|(b))", "ba"),
        ("match", SIBLINGS, "ba"),
        ("fullmatch", SIBLINGS, "ab"),
        ("fullmatch", "(?:(a)|(b))+a", "ba"),
        ("fullmatch", "(?:(a)|(b))+?a", "baa"),
        ("fullmatch", "(?P<outer>(a)|(b))+", "ba"),
        ("fullmatch", "(?:(a)x|a)(b)?", "a"),
        ("fullmatch", "(a)?(b)?", ""),
        ("search", SIBLINGS, "πba"),
        ("search", SIBLINGS, "π" * 501 + "ba"),
        ("fullmatch", SIBLINGS, "πbaβ", 1, 3),
        ("finditer", SIBLINGS, "πbaβ", 1, 3),
    ]
    program = ["def view(m):",
               "  return (m.lastindex,m.lastgroup,m.span(),m.span(1),m.span(2),m.span(m.lastindex or 0),m.groups())"]
    expected = []
    for op, pattern, text, *bounds in cases:
        if bounds:
            expr = f"re.compile({pattern!r}).{op}({text!r}, {bounds[0]}, {bounds[1]})"
            result = getattr(re.compile(pattern), op)(text, *bounds)
        else:
            expr = f"re.{op}({pattern!r}, {text!r})"
            result = getattr(re, op)(pattern, text)
        if op == "finditer":
            program.append(f"show [view(m) for m in {expr}]")
            expected.append(display([detail(m) for m in result]))
        else:
            program.append(f"show view({expr})")
            expected.append(display(detail(result)))
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, "captures.b").write_text("\n".join(program) + "\n")
        result = subprocess.run([Path(command).resolve(), "captures.b"], cwd=folder, capture_output=True, text=True,
                                timeout=30, env={"PATH": "", "LC_ALL": "C", "HOME": folder})
    actual = result.stdout.splitlines()
    if result.returncode or result.stderr or len(actual) != len(expected):
        raise AssertionError((result.returncode, result.stderr, actual))
    for i, (want, got) in enumerate(zip(expected, actual)):
        if want != got:
            raise AssertionError((i, cases[i][:2], want, got))
    print(f"{len(cases)} regular expression capture results agree with Python")
