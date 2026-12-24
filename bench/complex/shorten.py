#!/usr/bin/env python3
"""Prints a Python program in `!brief` spelling: same syntax tree, less text. Development helper."""
import ast, re, sys

KEEP = False  # True keeps every word Python needs, so only the formatting is dense

def expr(e): return tight(ast.unparse(e))

def tight(s):
    """Drops optional spaces outside strings."""
    out, i, n = "", 0, len(s)
    while i < n:
        c = s[i]
        if c in "'\"":
            q = s[i:i+3] if s[i:i+3] in ("'''", '"""') else c; j = i + len(q)
            while s[j:j+len(q)] != q: j += 2 if s[j] == "\\" else 1
            out += s[i:j+len(q)]; i = j + len(q); continue
        if c == " " and out and i + 1 < n and not (re.match(r"\w", out[-1]) and re.match(r"[\w'\"]", s[i+1])) and not (out[-1] in "'\"" and re.match(r"\w", s[i+1])): i += 1; continue
        out += c; i += 1
    return out

def stmt(s, d, last=False, fn=None):
    pad = " " * d
    if not KEEP and isinstance(s, (ast.Import, ast.ImportFrom, ast.Nonlocal, ast.Global)): return []
    if isinstance(s, ast.FunctionDef):
        body = suite(s.body, d + 1, True)
        return join(pad + "def " * KEEP + s.name + "(" + tight(ast.unparse(s.args)) + "):", body)
    if isinstance(s, ast.Return):
        if last and s.value is not None and not KEEP: return [pad + tuple_(s.value)]
        return [pad + ("return" if s.value is None else "return " + tuple_(s.value))]
    if isinstance(s, ast.If):
        out = join(pad + "if " + expr(s.test) + ":", suite(s.body, d + 1, last))
        while len(s.orelse) == 1 and isinstance(s.orelse[0], ast.If):
            s = s.orelse[0]; out += join(pad + "elif " + expr(s.test) + ":", suite(s.body, d + 1, last))
        if s.orelse: out += join(pad + "else:", suite(s.orelse, d + 1, last))
        return out
    if isinstance(s, ast.For):
        out = join(pad + "for " + tuple_(s.target) + " in " + tuple_(s.iter) + ":", suite(s.body, d + 1))
        if s.orelse: out += join(pad + "else:", suite(s.orelse, d + 1))
        return out
    if isinstance(s, ast.While): return join(pad + "while " + expr(s.test) + ":", suite(s.body, d + 1))
    if isinstance(s, ast.Try):
        out = join(pad + "try:", suite(s.body, d + 1, last))
        for h in s.handlers: out += join(pad + "except" + (" " + expr(h.type) if h.type else "") + ":", suite(h.body, d + 1, last))
        if s.orelse: out += join(pad + "else:", suite(s.orelse, d + 1, last))
        return out
    if isinstance(s, ast.Assign): return [pad + "=".join(map(tuple_, s.targets + [s.value]))]
    return [pad + tight(ast.unparse(s))]

def tuple_(e):
    t = expr(e)
    return t[1:-1] if isinstance(e, ast.Tuple) and len(e.elts) > 1 and t[0] == "(" else t

def suite(ss, d, last=False):
    out = []
    for i, s in enumerate(ss):
        r = stmt(s, d, last and i == len(ss) - 1)
        simple = len(r) == 1 and not r[0].rstrip().endswith(":") and not isinstance(s, (ast.If, ast.For, ast.While, ast.FunctionDef, ast.Try))
        if simple and out and out[-1][1]: out[-1] = (out[-1][0] + ";" + r[0].strip(), True)
        else: out += [(l, simple) for l in r]
    return [l for l, _ in out]

def join(head, body):
    if len(body) == 1 and not re.match(r"\s*(if|for|while|try|elif|else|except|\w+\(.*\):)", body[0]): return [head + body[0].strip()]
    return [head] + body

def dense(src):
    """The same formatting, still ordinary Python: the control that separates language from layout."""
    global KEEP
    KEEP = True
    try: return "\n".join(l for s in ast.parse(src).body for l in stmt(s, 0)) + "\n"
    finally: KEEP = False

def shorten(src): return "\n".join(l for s in ast.parse(src).body for l in stmt(s, 0)) + "\n"

if __name__ == "__main__": print((dense if "--dense" in sys.argv else shorten)(open(sys.argv[1]).read()), end="")
