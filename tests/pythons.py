#!/usr/bin/env python3
"""tests/pythons.py [-n PROGRAMS] [-s SEED] [--only N] [--free] [--jobs N] [--show N]: random Python programs in the short form, whose answers Python itself gives. A test harness.

The short form promises that what looks like Python means what it means there, or is refused. So every program here is plain Python:
functions with loops, lists, maps, sets, texts, patterns, large numbers and failures, and calls of them. CPython answers the calls, and then
  the program runs without types (`short run`): each answer, each printed line and the kind of each failure has to be Python's;
  it is compiled with types, where they can be found: each answer has to be Python's, a failure has to be one there, and only a number of more than 62 bits may fail where Python goes on.
A refusal is never a fault, but it is counted by its reason, because a check that is always refused checks nothing. Each program takes a random part of the language's features, so that rare ones meet each other.
A program with another answer is made smaller, statement by statement and expression by expression, and shown with both answers."""
import ast, builtins, concurrent.futures as cf, io, math, os, random, re, signal, subprocess, sys, tempfile, contextlib, collections, time, warnings
from pathlib import Path

warnings.simplefilter("ignore", SyntaxWarning)


def newer_sum(xs, /, start=0, *, older=sum):
    """sum as Python 3.14 has it. 3.12 and 3.13 don't keep the rounding error of whole numbers behind the first float, and 3.11 keeps none."""
    if type(start) in (str, bytes, bytearray): return older(xs, start)
    it = iter(xs); s = start
    if type(s) is int and -2**63 <= s < 2**63:
        for x in it:
            s = s + x
            if type(x) not in (int, bool) or not -2**63 <= s < 2**63: break
        else: return s
    if type(s) is float:
        lost = 0.0
        for x in it:
            if not isinstance(x, (int, float)): s = (s + lost if lost and math.isfinite(lost) else s) + x; break
            v = float(x); t = s + v; lost += (s - t) + v if abs(s) >= abs(v) else (v - t) + s; s = t
        else: return s + lost if lost and math.isfinite(lost) else s
    for x in it: s = s + x
    return s


if sys.version_info < (3, 14): builtins.sum = newer_sum
ROOT = Path(__file__).resolve().parent.parent
SHORT = os.environ.get("SHORT", str(ROOT / "target/short/short")); LIB = os.environ.get("SHORT_LIB", str(ROOT / "toolchain/short_lib.bfc"))
COMMAND = os.environ.get("BAIFAI", str(ROOT / "target/cli/baifai")); NATIVE = os.environ.get("NATIVE", str(ROOT / "target/dripstone/native")); RUNTIME = os.environ.get("NATIVE_RT", str(ROOT / "target/dripstone/native_rt.bf"))
LIMIT = re.compile(r"needs more than 62 bits|the recursion is too deep|too large to work with|a negative power is no whole number|(^|: )with types ")

# ---------------------------------------------------------------- programs
# A type is "int", "str", "bool", "float", or a tuple: ("list", T), ("dict", K, V), ("set", K), ("tuple", T, ..), ("maybe", T).
SIMPLE = ("int", "str", "bool")
FEATURES = "big negative texts formats patterns dicts sets tuples slices comps lambdas alias loops whiles unpack nested chains words more calls maybe cached constants".split()   # these may get types
LOOSE = "floats tries closures prints classes generators mixed globals libraries unicode bare".split()   # with one of these a program runs without types only


def reads(c):
    try: compile(c, "p.b", "eval"); return True
    except SyntaxError: return False


class Program:
    """A random program: `text` holds its functions, `calls` the expressions that are asked for."""
    def __init__(self, seed, loose=None, sheet=None):
        r = self.r = random.Random(seed); self.n = 0; self.fns = []; self.scope = {}; self.lines = []; self.loop = 0; self.ret = None; self.names = {}
        self.loose = r.random() < 0.5 if loose is None else loose
        self.on = {f for f in FEATURES if r.random() < (0.55 if self.loose or f != "alias" else 0.2)} | ({f for f in LOOSE if r.random() < 0.35} if self.loose else set())
        self.top = []; self.calls = []; self.classes = {}; self.constants = {}
        if self.on & {"libraries", "patterns", "more", "cached", "classes"}: self.top.append("import re, math, itertools, functools, collections, heapq, bisect, json, string" + (", dataclasses" if "classes" in self.on else ""))
        if "globals" in self.on: self.top += ["COUNT = 0", "SEEN = []"]
        for _ in range(r.randint(1, 3) if "constants" in self.on else 0): t = self.pick((*SIMPLE, ("tuple", "int", "str"), ("list", "int")) if self.loose else SIMPLE); n = self.name("N"); self.top.append(f"{n} = {self.literal(t, 1)}"); self.constants[n] = t
        self.sheet = r.random() < 0.4 if sheet is None else sheet   # a sheet has no functions, only many expressions
        if self.sheet: self.fns = []; self.on -= {"calls", "alias"}; self.calls = [c for c in (self.e(self.type(), 3) for _ in range(40)) if reads(c)]
        else:
            for _ in range(r.randint(1, 2) if "classes" in self.on else 0): self.klass()
            for _ in range(r.randint(1, 4)): self.function()
        self.text = "\n".join(self.top) + "\n"
        if r.random() < 0.05: self.slip()

    def slip(self):
        """A name is misspelled in one place. That may be refused or fail as in Python, but it never gives another answer."""
        at = [m.end() for m in re.finditer(r"(?<![\w.'\"])[vpxykN]\d+(?![\w'\"=]| [-+*/%&|^]?/?=[^=]| in |, \w+ in )", self.text)]
        at = [i for i in at if not self.text[self.text.rfind("\n", 0, i) + 1:i].lstrip().startswith("nonlocal ")]   # Python refuses the whole program
        if at: i = self.pick(at); self.text = self.text[:i] + "q" + self.text[i:]

    def has(self, f): return f in self.on
    def name(self, base="v"): self.n += 1; return f"{base}{self.n}"
    def pick(self, xs): return self.r.choice(xs)
    def chance(self, p): return self.r.random() < p

    def type(self, d=2):
        r = self.r.random()
        if d <= 0 or r < 0.5: return self.pick(("int", "int", "int", "str", "str", "bool")) if not (self.has("floats") and self.chance(0.25)) else "float"
        if r < 0.75: return ("list", self.type(d - 1))
        if r < 0.86 and self.has("dicts"): return ("dict", self.key(), self.type(d - 1))
        if r < 0.92 and self.has("sets"): return ("set", self.key())
        if r < 0.97 and self.has("tuples"): return ("tuple", *(self.type(d - 1) for _ in range(self.r.randint(2, 3))))
        if self.has("maybe"): return ("maybe", self.pick(SIMPLE))
        return "int"

    def plain_type(self, d=1):
        """A type whose values Python always prints in the same order."""
        while "set" in str(t := self.type(d)): pass
        return t

    def key(self): return self.pick(("int", "str", "str", ("tuple", "int", "str"))) if self.has("tuples") else self.pick(("int", "str"))

    # values that are written down
    def number(self):
        r = self.r
        if self.has("big") and self.chance(0.3): return self.big()
        n = r.choice((0, 1, 2, 3, 4, 5, 7, 10, 12, 60, 100, r.randint(0, 1000), r.randint(0, 9)))
        return -n if self.has("negative") and self.chance(0.3) else n

    def big(self):
        r = self.r; k = r.randint(0, 6)
        if k == 0: n = 2 ** r.choice((8, 16, 24, 31, 32, 48, 61, 62, 63, 64, 72, 96, 128, 130)) + r.randint(-2, 2)
        elif k == 1: n = 10 ** r.randint(9, 40) + r.randint(-1, 1)
        elif k == 2: n = int("".join(r.choice(("0", "9", "9", "1", str(r.randint(0, 9)))) for _ in range(r.randint(9, 60))) or "0")
        elif k == 3: n = int("".join(r.choice(("0" * 8, "1" * 8, "1" * 8, "0" * 7 + "1", "1" + "0" * 7, f"{r.randint(0, 255):08b}")) for _ in range(r.randint(3, 24))), 2)
        elif k == 4: n = r.randint(2, 30) ** r.randint(5, 40)
        else: n = r.getrandbits(r.choice((30, 40, 48, 49, 62, 63, 64, 65, 72, 73, 100, 120, 121, 200)))
        if not self.loose and n >= 2 ** 61: n %= 2 ** r.choice((31, 40, 59, 61))   # with types there are no larger ones
        return -n if self.has("negative") and self.chance(0.3) else n

    ALPHABET = "abcAB xyz019 ,;:-_./!"
    def word(self):
        r = self.r
        if self.chance(0.25): return r.choice(("", " ", "a", "ab", "aba", "abc", "a b", "A-b c", "x1y22", "  pad ", "a,b,,c", "one two  three", "Hello World", "0", "12", "-7", "+3", "3.5", "x=1;y=2", "line\nnext\n", "tab\there", "a'b", 'say "hi"', "back\\slash", "{x}", "%s", "aaa", "abab", "The end."))
        abc = self.ALPHABET + ("éßÀ€日𝄞ǅͅ" if self.has("unicode") else "")
        return "".join(r.choice(abc) for _ in range(r.randint(1, 9)))

    def literal(self, t, d=2):
        """A value of the type `t`, written down."""
        r = self.r
        if t == "int": return str(self.number())
        if t == "str": return repr(self.word())
        if t == "bool": return r.choice(("True", "False"))
        if t == "float": return r.choice((repr(round(r.uniform(-50, 50), r.randint(0, 4))), "0.5", "1.0", "2.5", "-0.25", "1e3", "0.1", "1e-05", "123456.789", repr(r.uniform(-1, 1)), repr(r.uniform(0, 1) * 10.0 ** r.randint(-12, 22))))
        if t[0] == "maybe": return "None" if self.chance(0.4) else self.literal(t[1], d)
        n = r.choice((0, 1, 2, 3, 3, 4, 5)) if d > 0 else r.randint(0, 2)
        if t[0] == "list": return "[" + ", ".join(self.literal(t[1], d - 1) for _ in range(n)) + "]"
        if t[0] == "tuple": return "(" + ", ".join(self.literal(x, d - 1) for x in t[1:]) + ")"
        if t[0] == "dict": return "{" + ", ".join(f"{self.literal(t[1], d - 1)}: {self.literal(t[2], d - 1)}" for _ in range(n)) + "}"
        if t[0] == "set": return "{" + ", ".join(self.literal(t[1], d - 1) for _ in range(n)) + "}" if n else "set()"
        raise ValueError(t)

    # expressions
    def vars(self, t): return [n for n, x in self.scope.items() if x == t]

    def e(self, t, d=3):
        """An expression of the type `t`."""
        vs = self.vars(t)
        if d <= 0 or self.chance(0.2): return self.pick(vs) if vs and self.chance(0.85) else self.literal(t, 1)
        if self.chance(0.06): return f"({self.e(t, d - 1)} if {self.e('bool', d - 1)} else {self.e(t, d - 1)})"
        if self.has("calls") and self.chance(0.12):
            fs = [f for f in self.fns if f[2] == t]
            if fs: return self.call(self.pick(fs), d - 1)
        if self.classes and self.chance(0.2) and (x := self.of(t, d - 1)): return x
        if self.chance(0.06):
            boxes = [n for n, x in self.scope.items() if isinstance(x, tuple) and x[0] == "tuple" and t in x[1:]]
            if boxes: n = self.pick(boxes); return f"{n}[{self.pick([i for i, x in enumerate(self.scope[n][1:]) if x == t])}]"
        if self.chance(0.08):
            ls = [n for n, x in self.scope.items() if x == ("list", t)]
            if ls: return f"{self.pick(ls)}[{self.place(d - 1)}]"
        if self.chance(0.07) and self.has("dicts"):
            ds = [n for n, x in self.scope.items() if isinstance(x, tuple) and x[0] == "dict" and x[2] == t]
            if ds: n = self.pick(ds); k = self.e(self.scope[n][1], d - 1); return self.pick((f"{n}[{k}]", f"{n}.get({k}, {self.e(t, d - 1)})", f"{n}.pop({k}, {self.e(t, d - 1)})"))
        if t in SIMPLE or t == "float": return getattr(self, "e_" + t)(d - 1)
        return getattr(self, "e_" + t[0])(t, d - 1)

    def place(self, d): return self.pick((str(self.r.choice((0, 0, 1, 2, -1, -2))), str(self.r.choice((0, 1, -1))), self.e("int", d)))
    def call(self, f, d): return f"{f[0]}(" + ", ".join(self.e(t, d) if self.chance(0.7) or not v else f"{n}={self.e(t, d)}" for n, t, v in self.given(f[1])) + ")"

    def given(self, ps):
        """Some of the parameters that have a value of their own are left out, from the end."""
        ps = list(ps); named = False; out = []
        while ps and ps[-1][2] and self.chance(0.4): ps.pop()
        for n, t, v in ps: out.append((n, t, v and not named)); named = named or False
        return [(n, t, False) for n, t, v in out] if not out or not all(v for _, _, v in out[-1:]) else [(n, t, False) for n, t, _ in out[:-1]] + [out[-1]]

    def e_int(self, d):
        r = self.r; E = self.e; o = lambda: E("int", d)
        some = [lambda: f"{o()} {self.pick('+ - * + -'.split())} {o()}"] * 4 + [lambda: f"({o()} {self.pick('+ - *'.split())} {o()})"] * 3 + [
            lambda: f"{o()} {self.pick(('//', '%'))} {self.divisor(d)}", lambda: f"({o()} {self.pick(('//', '%'))} {self.divisor(d)})", lambda: f"{self.pick(('-', '~', '+' if self.loose else '-'))}{self.closed('int', d)}", lambda: f"abs({o()})",
            lambda: f"len({E(self.box(), d)})", lambda: f"len({E('str', d)})", lambda: f"sum({E(('list', 'int'), d)})", lambda: f"{self.pick(('min', 'max'))}({o()}, {o()})", lambda: f"{self.pick(('min', 'max'))}({E(('list', 'int'), d)}{self.pick(('', ', default=0', ', default=-1'))})",
            lambda: f"({o()} {self.pick(('or', 'and'))} {o()})", lambda: f"int({E('bool', d)})"]
        if self.has("words"): some += [lambda: f"({o()} {self.pick('& | ^'.split())} {o()})", lambda: f"({o()} >> {r.randint(0, 9)})", lambda: f"({o()} << {r.randint(0, 9)})", lambda: f"({self.closed('bool', d)} + {self.closed('bool', d)})", lambda: f"({o()}).bit_length()"]
        if self.has("texts"): some += [lambda: f"{E('str', d)}.{self.pick(('count', 'find', 'rfind', 'find', 'index'))}({self.part()})", lambda: f"int({self.pick((E('str', d), repr(str(r.randint(-99, 99)))))})", lambda: f"ord({E('str', d)}[0])", lambda: f"int({E('str', d)} or '0')"]
        if self.has("more"): some += [lambda: f"divmod({o()}, {self.divisor(d)})[{r.randint(0, 1)}]", lambda: f"pow({o()}, {r.randint(0, 9)}{f', {r.randint(1, 50)}' if self.loose else ''})", lambda: f"{self.closed('int', d)} ** {r.randint(0, 5)}", lambda: f"{E(('list', 'int'), d)}.{self.pick(('count', 'index'))}({o()})",
                                      lambda: f"math.gcd({o()}, {o()})", lambda: f"math.isqrt(abs({o()}))", lambda: f"round({o()}, {r.randint(-3, 1)})" if self.loose else o()]
        if self.has("comps"): some += [lambda: self.over("sum", "int", d), lambda: self.over("sum", "int", d), lambda: self.over("max", "int", d, ", default=0"), lambda: self.over("sum", None, d), lambda: f"len({self.comp(('list', 'int'), d)})"]
        if self.has("lambdas"): some += [lambda: f"{self.pick(('min', 'max'))}({E(('list', 'int'), d)}, key={self.key_of('int', d)})", *([lambda: f"(lambda x, y=2: x * y - {o()})({o()})"] if self.loose else [])]
        if self.has("patterns"): some += [lambda: f"len(re.findall({self.pattern()}, {E('str', d)}))"]
        if self.has("sets"): some += [lambda: f"len(set({E(('list', self.key()), d)}))"]
        if self.has("libraries"): some += [lambda: f"functools.reduce(lambda x, y: x * 3 + y, {E(('list', 'int'), d)}, {o()})", lambda: f"bisect.bisect_{self.pick(('left', 'right'))}(sorted({E(('list', 'int'), d)}), {o()})", lambda: f"sum(collections.Counter({E(('list', 'str'), d)}).values())"]
        if self.has("floats"): some += [lambda: f"{self.pick(('int', 'round', 'math.floor' if self.has('more') else 'int'))}({E('float', d)})"]
        if self.has("mixed"): some += [lambda: f"hash({r.randint(0, 9)})", lambda: f"({E('str', d)} and {o()} or {o()})"]
        return self.pick(some)()

    def divisor(self, d): return self.pick((str(self.r.choice((2, 3, 4, 7, 10, -3))), str(self.big() or 1) if self.has("big") else "5", f"({self.e('int', d)} or 1)", self.closed("int", d)))
    def closed(self, t, d):
        """An expression that nothing in front of it or behind it takes apart."""
        x = self.e(t, d); return x if re.fullmatch(r"\w+", x) else f"({x})"
    def box(self): return self.pick([("list", self.pick(SIMPLE)), ("list", "int")] + ([("dict", self.key(), "int")] if self.has("dicts") else []) + ([("set", self.key())] if self.has("sets") else []))
    def part(self): return repr(self.r.choice(("a", "b", " ", ",", "ab", "x", "1", "", "aa", "-", "\n", self.word())))

    def e_bool(self, d):
        r = self.r; E = self.e; t = self.pick(("int", "int", "str", "bool")); c = lambda: self.pick("< <= > >= == !=".split())
        some = [lambda: f"{self.closed('int', d)} {c()} {self.closed('int', d)}"] * 3 + [lambda: f"({self.closed(t, d)} {c()} {self.closed(t, d)})", lambda: f"(not {self.closed('bool', d)})", lambda: f"({E('bool', d)} {self.pick(('and', 'or'))} {E('bool', d)})",
                lambda: f"{E('bool', d)} {self.pick(('and', 'or'))} not {E('bool', d)}", lambda: f"{self.closed('int', d)} % {r.randint(2, 4)} == {r.randint(0, 1)}", lambda: f"({self.closed('int', d)} {self.pick(('in', 'not in'))} {E(('list', 'int'), d)})", lambda: f"bool({E(self.pick((self.box(), 'str', 'int')), d)})"]
        if self.has("chains"): some += [lambda: f"({self.closed('int', d)} {c()} {self.closed('int', d)} {c()} {self.closed('int', d)})", lambda: f"({self.closed('int', d)} == {self.closed('int', d)} != {self.closed('int', d)})"]
        if self.has("texts"): some += [lambda: f"{E('str', d)}.{self.pick(('startswith', 'endswith'))}({self.part()})", lambda: f"{E('str', d)}.{self.pick(('isdigit', 'isalpha', 'isalnum', 'isupper', 'islower', 'isspace', *(('istitle', 'isidentifier') if self.loose else ())))}()", lambda: f"({self.part()} {self.pick(('in', 'not in'))} {self.closed('str', d)})"]
        if self.has("comps"): some += [lambda: self.over(self.pick(("any", "all")), "bool", d)]
        if self.has("more"): some += [lambda: (lambda t: f"({E(t, d)} {c()} {E(t, d)})")(self.pick((("list", "int"), ("list", "str")))), lambda: f"{self.pick(('any', 'all'))}({E(('list', 'bool'), d)})", lambda: f"({E(('list', 'int'), d)} == {E(('list', 'int'), d)})"]
        if self.has("dicts"): some += [lambda: (lambda k: f"({self.closed(k, d)} {self.pick(('in', 'not in'))} {E(('dict', k, 'int'), d)})")(self.key())]
        if self.has("sets"): some += [lambda: (lambda k: f"({E(('set', k), d)} {self.pick(('<=', '<', '>=', '==', '!='))} {E(('set', k), d)})")(self.key()), lambda: (lambda k: f"({self.closed(k, d)} in {E(('set', k), d)})")(self.key())]
        if self.has("maybe"): some += [lambda: f"({E(('maybe', 'int'), d)} is {self.pick(('', 'not '))}None)"]
        if self.has("patterns"): some += [lambda: f"bool(re.{self.pick(('match', 'search', 'fullmatch'))}({self.pattern()}, {E('str', d)}))"]
        if self.has("floats"): some += [lambda: f"({self.closed('float', d)} {c()} {self.closed(self.pick(('float', 'int')), d)})"]
        return self.pick(some)()

    def e_str(self, d):
        r = self.r; E = self.e; o = lambda: E("str", d)
        some = [lambda: f"({o()} + {o()})"] * 3 + [lambda: f"str({E(self.pick(SIMPLE), d)})", lambda: f"({o()} * {r.randint(0, 3)})", lambda: f"{self.pick(('', '-', ', ', 'ab'))!r}.join({E(('list', 'str'), d)})", lambda: f"({o()} or {o()})", lambda: self.shown_text(d)]
        if self.has("slices"): some += [lambda: f"{self.closed('str', d)}[{self.cut(d)}]"] * 3
        if self.has("texts"):
            some += [lambda: f"{o()}.{self.pick(('upper', 'lower', 'title', 'capitalize', 'swapcase' if self.loose else 'upper', 'strip', 'lstrip', 'rstrip'))}()", lambda: f"{o()}.{self.pick(('strip', 'lstrip', 'rstrip'))}({self.part()})", lambda: f"{o()}.replace({self.part()}, {self.part()}{self.pick(('', '', ', 1', ', 2', ', -1') if self.loose else ('',))})",
                     lambda: f"{o()}.{self.pick(('ljust', 'rjust', 'center'))}({r.randint(0, 12)}{self.pick(('', ', ' + repr(r.choice('*-0'))))})", lambda: f"{o()}.zfill({r.randint(0, 9)})", lambda: f"{o()}.{self.pick(('partition', 'rpartition'))}({repr(r.choice(('a', ',', ' ', 'ab')))})[{r.randint(0, 2)}]",
                     lambda: f"chr({r.randint(32, 126)})", lambda: f"{o()}.{self.pick(('removeprefix', 'removesuffix'))}({self.part()})", lambda: f"{o()}.expandtabs({r.randint(1, 8)})" if self.loose else o(), lambda: f"{self.pick(('min', 'max'))}({o()}, {o()})", lambda: f"''.join(reversed({o()}))", lambda: f"''.join(sorted({o()}))"]
        if self.has("formats"): some += [lambda: self.formatted(d)] * 3 + [lambda: f"{self.pick(('bin', 'hex', 'oct'))}({E('int', d)})", lambda: f"repr({E(self.pick(('str', ('list', self.pick(SIMPLE)), 'int')), d)})", lambda: f"format({E('int', d)}, {self.spec('int')!r})" if self.loose else o(), lambda: f"str({E(('list', self.pick(SIMPLE)), d)})"]
        if self.has("patterns"): some += [lambda: f"re.sub({self.pattern()}, {self.repl()}, {o()}{self.pick(('', '', ', count=1') if self.loose else ('',))})"] * 2 + [lambda: f"'|'.join(re.split({self.pattern(groups=False)}, {o()}))"]
        if self.has("comps"): some += [lambda: f"''.join({self.comp(('gen', 'str'), d)})", lambda: f"'/'.join({self.comp(('list', 'str'), d)})"]
        if self.has("libraries"): some += [lambda: f"json.dumps({E(self.pick((('list', 'int'), ('list', 'str'), ('dict', 'str', 'int') if self.has('dicts') else 'str', 'str')), d)})", lambda: f"''.join(k for k, g in itertools.groupby({o()}))"]
        if self.has("floats"): some += [lambda: f"str({E('float', d)})", lambda: f"format({E('float', d)}, {self.spec('float')!r})"]
        if self.has("mixed"): some += [lambda: f"type({E(self.type(1), d)}).__name__"]
        return self.pick(some)()

    def cut(self, d):
        n = lambda: self.pick(("", "", str(self.r.randint(-4, 5)), str(self.r.randint(0, 3)), self.e("int", d) if self.chance(0.3) else "1")); x = f"{n()}:{n()}"
        return x + self.pick(("", "", "", ":" if self.loose else "", ":2", ":-1", ":-2", ":3"))

    def spec(self, t):
        r = self.r; fill = self.pick(("", "", "", "*", "0", " ")); al = self.pick(("<", ">", "^") + (("=",) if t != "str" else ())); w = str(r.randint(1, 12))
        if t == "str": return self.pick((f"{fill}{al}{w}", w, f".{r.randint(0, 4)}", f"{al}{w}.{r.randint(0, 5)}", ""))
        if t == "int": return self.pick((f"{fill}{al}{w}", w, "0" + w, "+", ",", "_", " d", "x", "X", "b", "o", "#x", "#b", f"{al}+{w}", f"+0{w}", f"{al}{w},", f"0{w}x", "c" if False else "d", f"{al}{w}d", f"0{w}," if self.loose else "d"))
        return self.pick((f".{r.randint(0, 6)}f", f"{w}.{r.randint(0, 3)}f", ".2e", "g", f".{r.randint(1, 8)}g", "+.1f", ",.2f", ".0%", ".1%", f"0{w}.2f", f"{al}{w}.1f", ""))

    def formatted(self, d):
        """A text with values between braces."""
        r = self.r; out = ""
        for _ in range(r.randint(1, 3)):
            out += r.choice(("", "a", " ", "x=", ": ", "{{", "}}", "-")); t = self.pick(("int", "int", "str", "bool") + (("float",) if self.has("floats") else ())); x = self.pick(self.vars(t) or [None]) or self.plain(t)
            if t == "bool": out += "{" + x + "}"
            else: out += "{" + x + self.pick(("", "", "!r", "!s") if self.chance(0.5) else (":" + self.spec(t),)) + "}"
        return "f" + ('"' + out + '"')

    def plain(self, t):
        """An expression without quotes or braces, for the inside of a text."""
        return {"int": lambda: f"{self.r.randint(0, 99)} * {self.r.randint(0, 99)}", "str": lambda: "'" + self.r.choice(("a", "bc", "", "x y")) + "'", "bool": lambda: f"{self.r.randint(0, 5)} < {self.r.randint(0, 5)}", "float": lambda: f"{self.r.randint(0, 99)} / {self.r.randint(1, 9)}"}[t]()

    def shown_text(self, d):
        n = self.pick(self.vars("int") or ["7"]); s = self.pick(self.vars("str") or ["'q'"]); return self.pick((f'f"{{{n}}}{{{s}}}"', f'f"<{{{s}}}>"', f'f"{{{n}}}"') + ((f'("%s:%d" % ({s}, {n}))', f'("%05d|%-4s|%x" % ({n}, {s}, abs({n})))' if self.has("formats") else f'("%s" % {n})', f'"{{}}-{{}}".format({s}, {n})', f'"{{1}} {{0}}".format({n}, {s})') if self.loose else ()))

    def pattern(self, groups=True):
        """A pattern over few letters, so that it often matches, and often matches nothing."""
        r = self.r
        def atom(d):
            k = r.randint(0, 11)
            if k < 5 or d <= 0: return r.choice(("a", "b", "x", "1", " ", "a", "b", "-", ","))
            if k == 5: return r.choice(("[ab]", "[^a]", "[a-c]", "[0-9]", "[^ ,]", "[a-z0-9]", "[-a]"))
            if k == 6: return r.choice((r"\d", r"\w", r"\s", r"\W", ".", r"\S", r"\D"))
            if k == 7: return r.choice((r"\b", "^", "$", r"(?=a)", "(?!b)", r"\B", "(?<=a)", "(?<!a)"))
            if groups and k < 10: return "(" + alt(0) + ")"
            return "(?:" + alt(0) + ")"
        def piece(d):
            a = atom(d); q = r.choice(("", "", "", "", "*", "+", "?", "*?", "+?", "??", "{2}", "{1,2}", "{0,1}", "{2,}")); return a if a.startswith(("^", "$", "\\b", "\\B", "(?=", "(?!", "(?<")) else a + q
        def seq(d): return "".join(piece(d) for _ in range(r.randint(1, 3)))
        def alt(d): return "|".join(seq(d) for _ in range(r.choice((1, 1, 1, 2, 2, 3))))
        while True:
            p = alt(2)
            try: self.groups = re.compile(p).groups; return "r" + repr(p).replace("\\\\", "\\")
            except re.error: pass

    def repl(self):
        r = self.r; out = [repr(r.choice(("#", "", "<>", "a", "bb")))] * 2
        if self.groups: out += [r"r'<\1>'", r"r'\g<0>\1'"]
        if self.has("lambdas"): out += ["lambda m: m[0].upper() + '.'", "lambda m: str(len(m[0]))", "lambda m: f'{m.start()}{m.end()}'"]
        return self.pick(out)

    def key_of(self, t, d):
        """A function that gives the key by which elements of the type `t` are put in order."""
        x = self.name("k"); old = dict(self.scope); self.scope[x] = t; k = self.pick(("int", "int", "str") if t != "int" else ("int",)); body = self.e(k, max(1, d - 1)) if self.chance(0.7) else (f"({self.e('int', 1)}, {x})" if t in ("int", "str") else self.e("int", 1)); self.scope = old
        return f"lambda {x}: {body}"

    def source(self, d):
        """What a loop goes through: the text of it, and the names with their types."""
        r = self.r; E = self.e; x, y = self.name("x"), self.name("y"); t = self.pick(SIMPLE)
        some = [(f"range({r.randint(0, 6)})", [(x, "int")]), (f"range({self.small(d)})", [(x, "int")]), (f"range({r.randint(0, 3)}, {r.randint(2, 9)})", [(x, "int")]), (f"range({r.randint(2, 9)}, {r.randint(-2, 3)}, -{r.randint(1, 3)})", [(x, "int")]), (f"range({r.randint(0, 3)}, {self.small(d)}, {r.randint(1, 3)})", [(x, "int")]), (E(("list", t), d), [(x, t)]), (E(("list", "int"), d), [(x, "int")]), (E("str", d), [(x, "str")])]
        if self.has("loops"): some += [(f"enumerate({E(('list', t), d)}{self.pick(('', ', 1'))})", [(x, "int"), (y, t)]), (f"zip({E(('list', 'int'), d)}, {E(('list', t), d)})", [(x, "int"), (y, t)]), (f"zip({E('str', d)}, range({r.randint(1, 5)}))", [(x, "str"), (y, "int")]), (f"reversed({E(('list', t), d)})", [(x, t)]), (f"sorted({E(('list', t), d)})", [(x, t)])]
        if self.has("dicts"): k = self.key(); some += [(f"{E(('dict', k, t), d)}.items()", [(x, k), (y, t)]), (E(("dict", k, t), d), [(x, k)]), (f"{E(('dict', k, t), d)}.values()", [(x, t)])]
        if self.has("sets"): k = self.key(); some += [(f"sorted({E(('set', k), d)})", [(x, k)])]
        if self.has("tuples"): some += [(E(("list", ("tuple", "int", t)), d), [(x, "int"), (y, t)])]
        return self.pick(some)

    def small(self, d):
        """A small whole number, so that a loop ends soon."""
        return self.pick((f"{self.pick(self.vars('int') or ['4'])} % {self.r.randint(2, 7)}", f"len({self.e('str', min(d, 1))}) % 9", f"abs({self.e('int', min(d, 1))}) % {self.r.randint(2, 7)}", str(self.r.randint(0, 5))))

    def loops(self, d, more=False):
        """The `for` part of a comprehension; its names stay in the scope until the caller puts the old one back."""
        s, names = self.source(max(0, d)); self.scope.update(names); out = f"{', '.join(n for n, _ in names)} in {s if not re.search(r' (if|or|and) |lambda', s) else '(' + s + ')'}"
        if self.chance(0.35): out += f" if {self.closed('bool', max(0, d))}"
        return out

    def comp(self, t, d):
        """A comprehension that gives a value of the type `t`."""
        old = dict(self.scope); d = min(d, 2); a = f"for {self.loops(d)}" + (f" for {self.loops(d - 1)}" if self.chance(0.2) else ""); kind = t[0]
        if kind == "dict": out = "{" + f"{self.e(t[1], d)}: {self.e(t[2], d)} {a}" + "}"
        else: x = self.e(t[1], d); out = {"list": "[{} {}]", "gen": "{} {}", "set": "{{{} {}}}"}[kind].format(x, a)
        self.scope = old; return out

    def over(self, f, t, d, more=""):
        old = dict(self.scope); a = self.loops(min(d, 2)); x = self.e(t, d) if t else "1"; self.scope = old
        return f"{f}(({x} for {a}){more})" if more else f"{f}({x} for {a})"

    def e_list(self, t, d):
        r = self.r; E = self.e; x = t[1]; o = lambda: E(t, d)
        some = [lambda: "[" + ", ".join(E(x, d) for _ in range(r.randint(0, 4))) + "]"] * 3 + [lambda: f"({o()} + {o()})", lambda: f"list({o()})", lambda: f"({o()} or {o()})"]
        if x in SIMPLE or x == "float": some += [lambda: f"sorted({o()}{self.pick(('', ', reverse=True'))})"]
        if self.has("slices"): some += [lambda: f"{self.closed(t, d)}[{self.cut(d)}]"] * 3
        if self.has("comps"): some += [lambda: self.comp(t, d)] * 3
        if self.has("lambdas"): some += [lambda: f"sorted({o()}, key={self.key_of(x, d)}{self.pick(('', ', reverse=True'))})"] * 2 + [lambda: f"list(filter({self.pred(x, d)}, {o()}))"]
        if self.has("more"): some += [lambda: f"({o()} * {r.randint(0, 3)})" if x in SIMPLE else o(), lambda: f"list(reversed({o()}))", lambda: f"{o()}.copy()" if self.loose else f"{o()}[:]"]
        if x == "int": some += [lambda: f"list(range({r.randint(0, 7)}))", lambda: f"list(range({r.randint(-3, 9)}, {r.randint(-3, 9)}, {self.pick((1, 2, 3, -1, -2))}))"] + ([lambda: f"[int(c) for c in {E('str', d)} if c.isdigit()]"] if self.has("texts") else []) + ([lambda: f"list(map(len, {E(('list', 'str'), d)}))"] if self.has("lambdas") else [])
        if x == "str" and self.has("texts"): some += [lambda: f"{E('str', d)}.split({self.pick(('', '', repr(','), repr(' '), repr('a'), repr(', '), 'None, 1', repr(',') + ', 1'))})", lambda: f"list({E('str', d)})", lambda: f"{E('str', d)}.{self.pick(('splitlines()', 'rsplit(None, 1)', 'rsplit(' + repr(' ') + ', 1)'))}"]
        if x == "str" and self.has("patterns"): some += [lambda: self.found(d)] * 2 + [lambda: f"re.split({self.pattern(groups=False)}, {E('str', d)}{self.pick(('', '', ', maxsplit=1') if self.loose else ('',))})"]
        if self.has("dicts") and x in ("int", "str"): some += [lambda: f"list({E(('dict', x, 'int'), d)}{self.pick(('', '.keys()'))})", lambda: f"list({E(('dict', 'str', x), d)}.values())"]
        if self.has("sets") and x in ("int", "str"): some += [lambda: f"sorted({E(('set', x), d)})"]
        if isinstance(x, tuple) and x[0] == "tuple" and len(x) == 3 and self.has("loops"): some += [lambda: f"list(zip({E(('list', x[1]), d)}, {E(('list', x[2]), d)}))"] * 2 + ([lambda: f"list(enumerate({E(('list', x[2]), d)}))"] if x[1] == "int" else []) + ([lambda: f"{self.pick(('list', 'sorted') if x[2] in SIMPLE else ('list',))}({E(('dict', x[1], x[2]), d)}.items())"] * 2 if self.has("dicts") and x[1] in ("int", "str") else [])
        if self.has("libraries"): some += [lambda: f"list(itertools.chain({o()}, {o()}))", lambda: f"list(itertools.islice({o()}, {r.randint(0, 3)}))"] + ([lambda: f"list(itertools.accumulate({o()}))", lambda: f"heapq.{self.pick(('nsmallest', 'nlargest'))}({r.randint(0, 3)}, {o()})"] if x == "int" else []) + ([lambda: "[''.join(p) for p in itertools." + self.pick(("permutations", "combinations")) + f"({E('str', 0)}[:4], 2)]"] if x == "str" else [])
        return self.pick(some)()

    def found(self, d):
        p = self.pattern(groups=self.chance(0.5)); s = self.e("str", d)
        if self.groups < 2 and self.chance(0.6): return f"re.findall({p}, {s})"
        return f"[{self.pick(('m[0]', 'm.group()', 'str(m.start())', 'str(m.span())', 'str(m.groups())' if self.loose else 'm[0]', 'str(m[1])' if self.groups and self.loose else 'm[0]'))} for m in re.finditer({p}, {s})]"

    def pred(self, t, d): x = self.name("k"); old = dict(self.scope); self.scope[x] = t; b = self.e("bool", max(1, d - 1)); self.scope = old; return f"lambda {x}: {b}"

    def e_dict(self, t, d):
        r = self.r; E = self.e; _, k, v = t; o = lambda: E(t, d)
        some = [lambda: "{" + ", ".join(f"{E(k, d)}: {E(v, d)}" for _ in range(r.randint(0, 3))) + "}"] * 3 + [lambda: f"dict({o()})", lambda: f"{{**{o()}, **{o()}}}", lambda: f"({o()} or {o()})"]
        if self.has("comps"): some += [lambda: self.comp(t, d)] * 3
        if self.has("loops"): some += [lambda: f"dict(zip({E(('list', k), d)}, {E(('list', v), d)}))"]
        if self.has("more"): some += [lambda: f"({o()} | {o()})", lambda: f"dict({E(('list', ('tuple', k, v)), d)})"] + ([lambda: f"dict.fromkeys({E(('list', k), d)}, {E(v, 0)})"] if v in SIMPLE else [])
        if self.has("lambdas") and v in SIMPLE: some += [lambda: f"dict(sorted({o()}.items(), key=lambda p: ({self.pick(('p[1], p[0]', 'p[0], p[1]') + (('-p[1], p[0]',) if v == 'int' else ()))})))"]
        if self.has("libraries") and v == "int": some += [lambda: f"dict(collections.Counter({E(('list', k), d)}))"]
        return self.pick(some)()

    def e_set(self, t, d):
        E = self.e; k = t[1]; o = lambda: E(t, d)
        some = [lambda: "{" + ", ".join(E(k, d) for _ in range(self.r.randint(1, 4))) + "}", lambda: f"set({E(('list', k), d)})", lambda: f"({o()} {self.pick('| & - ^'.split())} {o()})", lambda: f"{o()}.{self.pick(('union', 'intersection', 'difference', 'symmetric_difference'))}({o()})"] + ([lambda: self.comp(t, d)] if self.has("comps") else []) + ([lambda: f"set({E(('dict', k, 'int'), d)})"] if self.has("dicts") else [])
        return self.pick(some)()

    def e_tuple(self, t, d):
        some = [lambda: "(" + ", ".join(self.e(x, d) for x in t[1:]) + ")"] * 4
        if len(t) == 3 and t[1] == t[2] == "int": some += [lambda: f"divmod({self.e('int', d)}, {self.divisor(d)})"]
        if len(t) == 3 and self.has("more"): some += [lambda: f"{self.e(('tuple', t[2], t[1]), d)}[::-1]"] if self.has("slices") else []
        return self.pick(some)()

    def e_maybe(self, t, d): return self.pick((lambda: "None", lambda: self.e(t[1], d), lambda: f"({self.e(t[1], d)} if {self.e('bool', d)} else None)", lambda: f"{self.e(('dict', 'str', t[1]), d)}.get({self.e('str', d)})" if self.has("dicts") else "None"))()

    def e_float(self, d):
        E = self.e; o = lambda: E("float", d); r = self.r
        some = [lambda: f"({o()} {self.pick('+ - *'.split())} {o()})", lambda: f"({o()} {self.pick('+ - *'.split())} {E('int', d)})", lambda: f"({E('int', d)} / {self.divisor(d)})", lambda: f"({o()} / {self.pick((o(), '3', '7.0'))})", lambda: f"float({E('int', d)})", lambda: f"round({o()}, {r.randint(0, 4)})", lambda: f"abs({o()})", lambda: f"-{self.closed('float', d)}", lambda: f"{self.pick(('min', 'max'))}({o()}, {o()})",
                lambda: f"({o()} {self.pick(('//', '%'))} {self.pick(('2.5', '-3', '0.1', '7'))})", lambda: f"float({repr(self.pick(('1.5', ' 2 ', '1e3', '-0.0', '.5', '7.')))})", lambda: f"({self.closed('float', d)} ** 2)"]
        if self.has("more"): some += [lambda: f"math.sqrt(abs({o()}))", lambda: f"math.{self.pick(('floor', 'ceil', 'trunc'))}({o()}) * 0.5", lambda: f"math.{self.pick(('sin', 'cos', 'atan', 'exp'))}({r.randint(-5, 5)} / 4)"]
        return self.pick(some)()

    # statements
    def put(self, line): self.lines.append("    " * self.deep + line)

    def block(self, n, deep=1):
        """`n` statements, one step further in. Names that are first given a value there are mostly forgotten behind it, because they may have none."""
        old = dict(self.scope); self.deep += deep; at = len(self.lines)
        for _ in range(n): self.statement()
        if len(self.lines) == at: self.put("pass")
        self.deep -= deep; new = {k: v for k, v in self.scope.items() if k not in old and self.chance(0.08)}; self.scope = {**{k: v for k, v in self.scope.items() if k in old}, **new}

    def new(self, t, x):
        """A name gets the value `x`: a new one, or one of the same type."""
        vs = [v for v in self.vars(t) if v not in self.fixed]; n = self.pick(vs) if vs and self.chance(0.45) else self.name(); self.put(f"{n} = {x}"); self.scope[n] = t; return n

    def statement(self):
        r = self.r; E = self.e; d = 2 if self.deep < 3 else 1; some = []; add = lambda w, f: some.extend([f] * w)
        add(6, lambda: (lambda t: self.new(t, E(t, d + 1)))(self.type()))
        add(5, self.change)
        if self.deep < 4: add(5, self.branch); add(5, self.for_loop)
        if self.deep < 4 and self.has("whiles"): add(4, self.while_loop)
        if self.loop: add(2, lambda: (self.put(f"if {E('bool', d)}:"), self.put("    " + self.pick(("break", "continue") if self.loop > 0 else ("break",)))))
        if not self.whole and (self.deep > 1 or self.chance(0.2)): add(1, lambda: self.put(f"return {E(self.ret, d)}") if self.deep > 1 else self.put(f"if {E('bool', d)}: return {E(self.ret, d)}"))
        if self.has("alias"): add(4, self.alias)
        if self.has("unpack"): add(3, self.unpack)
        if self.has("nested"): add(3, self.inner)
        if self.has("tries") and self.deep < 4: add(5, self.trying); add(1, lambda: self.put(f"raise {self.pick(('ValueError', 'KeyError', 'IndexError', 'RuntimeError', 'TypeError'))}({E('str', 1)})") if self.deep > 2 else self.put(f"assert {E('bool', d)}, {E('str', 1)}"))
        if self.has("closures") and self.deep < 3: add(3, self.closure)
        if self.has("prints"): add(3, lambda: self.put(f"print({', '.join(E(self.plain_type(), d) for _ in range(r.randint(1, 3)))}{self.pick(('', '', ', sep=' + repr('-'), ', end=' + repr('; ')))})"))
        if self.has("globals"): add(2, lambda: self.put("SEEN.append(" + E("int", d) + ")")); add(2, lambda: self.new("int", "len(SEEN) + COUNT"))
        if self.has("generators"): add(2, self.generator)
        if self.has("mixed"): add(2, self.mixed)
        if self.classes: add(7, self.object)
        self.pick(some)()

    def change(self):
        """A value that a name has is changed, in its place or by a new one."""
        r = self.r; E = self.e; names = [n for n in self.scope if n not in self.fixed]
        if not names: return self.new("int", E("int", 2))
        n = self.pick(names); t = self.scope[n]
        if t == "int": self.put(f"{n} {self.pick('+= -= += *= //= %= |= ^= &='.split() if self.has('words') else '+= -= += *='.split())} {self.divisor(1) if self.chance(0.3) else E('int', 2)}")
        elif t == "str": self.put(f"{n} += {E('str', 2)}")
        elif t == "bool": self.put(f"{n} = {E('bool', 2)}")
        elif t == "float": self.put(f"{n} {self.pick('+= -= *='.split())} {E(self.pick(('float', 'int')), 2)}")
        elif t[0] == "maybe": self.put(f"{n} = {E(t, 2)}")
        elif t[0] == "tuple": self.put(f"{n} = {E(t, 2)}")
        elif t[0] == "list":
            x = t[1]; v = lambda: E(x, 2); at = lambda: self.pick(("0", "-1", "1", str(r.randint(-3, 4)), f"{self.closed('int', 1)} % len({n})"))
            some = [f"{n}.append({v()})"] * 4 + [f"{n} += {E(t, 1)}", f"{n}.extend({E(t, 1)})", f"{n}.insert({at()}, {v()})", f"if {n}: {n}[{at()}] = {v()}", f"if {n}: {n}.pop({self.pick(('', '0', '-1'))})", f"{n}.reverse()", f"if {n}: {n}[0], {n}[-1] = {n}[-1], {n}[0]"]
            if x in SIMPLE: some += [f"{n}.sort({self.pick(('', 'reverse=True'))})"] + ([f"if {v()} in {n}: {n}.remove({v()})"] if self.chance(0.5) else [])
            if x == "int": some += [f"if {n}: {n}[{at()}] {self.pick(('+=', '-=', '*='))} {E('int', 1)}"]
            if self.has("slices") and self.loose: some += [f"{n}[{r.randint(0, 2)}:{r.randint(0, 4)}] = {E(t, 1)}", f"{n}[:] = {E(t, 1)}"] + [f"del {n}[{r.randint(0, 2)}:{self.pick(('', str(r.randint(1, 4))))}]"]
            if self.has("more"): some += [f"{n}.clear()", f"if {n}: del {n}[{at()}]"]
            if self.has("lambdas"): t = self.scope.pop(n); some += [f"{n}.sort(key={self.key_of(x, 2)})"]; self.scope[n] = t   # while a list is put in order, what it holds is CPython's own business
            self.put(self.pick(some))
        elif t[0] == "dict":
            k = lambda: E(t[1], 2); v = lambda: E(t[2], 2); x = k()
            some = [f"{n}[{x}] = {v()}"] * 4 + [f"{n}[{x}] = {n}.get({x}, {self.literal(t[2], 1)})", f"{n}.update({E(t, 1)})", f"{n}.setdefault({x}, {v()})", f"if {x} in {n}: del {n}[{x}]", f"{n}.pop({x}, None)"]
            if t[2] == "int": some += [f"{n}[{x}] = {n}.get({x}, 0) + {E('int', 1)}"] * 3 + [f"if {x} in {n}: {n}[{x}] += {E('int', 1)}"]
            if isinstance(t[2], tuple) and t[2][0] == "list": some += [f"{n}.setdefault({x}, []).append({E(t[2][1], 1)})"] * 3
            self.put(self.pick(some))
        elif t[0] == "set": self.put(self.pick((f"{n}.add({E(t[1], 2)})", f"{n}.add({E(t[1], 2)})", f"{n}.discard({E(t[1], 2)})", f"{n} {self.pick('|= &= -= ^='.split())} {E(t, 1)}", f"{n}.update({E(('list', t[1]), 1)})")))

    def branch(self):
        self.put(f"if {self.e('bool', 3)}:"); self.block(self.r.randint(1, 2))
        while self.chance(0.25): self.put(f"elif {self.e('bool', 2)}:"); self.block(self.r.randint(1, 2))
        if self.chance(0.5): self.put("else:"); self.block(self.r.randint(1, 2))

    def body(self, n, names=(), kind=1):
        old = self.loop; self.loop = kind; keep = dict(self.scope); self.scope.update(names); self.block(n); self.loop = old
        self.scope = {k: v for k, v in self.scope.items() if k in keep or dict(names).get(k) == v and self.chance(0.3)}

    def for_loop(self):
        s, names = self.source(2)
        if self.chance(0.15):   # a name that is there already is taken for the loop
            for i, (n, t) in enumerate(names):
                vs = [v for v in self.vars(t) if v not in self.fixed]
                if vs and self.chance(0.6): names = [*names[:i], (self.pick(vs), t), *names[i + 1:]]
            if len({n for n, _ in names}) < len(names): return
        self.put(f"for {', '.join(n for n, _ in names)} in {s}:"); self.body(self.r.randint(1, 3), names)
        if self.has("loops") and self.chance(0.15): self.put("else:"); self.block(1)

    def while_loop(self):
        """A loop with a condition. A counter that nothing else changes ends it."""
        c = self.name("n"); k = self.r.randint(0, 2)
        if k == 0: self.put(f"{c} = {self.small(1)}"); self.put(f"while {c} > 0:"); step = f"{c} -= {self.r.randint(1, 2)}"
        elif k == 1: self.put(f"{c} = 0"); self.put(f"while {c} < {self.r.randint(1, 6)}{self.pick(('', ' and ' + self.closed('bool', 1), ' and not ' + self.closed('bool', 1)))}:"); step = f"{c} += 1"
        else: self.put(f"{c} = 0"); self.put("while True:"); step = f"{c} += 1"
        self.scope[c] = "int"; self.fixed.add(c); first = self.chance(0.5) or k == 2
        if first: self.put(f"    {step}")
        if k == 2: self.put(f"    if {c} > {self.r.randint(1, 5)}: break")
        self.body(self.r.randint(1, 3), kind=1 if first else -1)
        if not first: self.put(f"    {step}")
        if self.has("loops") and k < 2 and self.chance(0.15): self.put("else:"); self.block(1)

    def alias(self):
        """A second name for a list or map, or for a part of one; then one of them changes."""
        boxes = [n for n, t in self.scope.items() if isinstance(t, tuple) and t[0] in ("list", "dict", "set")]
        if not boxes: return self.new(("list", "int"), self.e(("list", "int"), 2))
        n = self.pick(boxes); t = self.scope[n]; m = self.name(); inner = t[-1] if t[0] in ("list", "dict") else None
        if isinstance(inner, tuple) and inner[0] in ("list", "dict", "set") and self.chance(0.7):
            if t[0] == "list": self.put(f"for {m} in {n}: {self.grow(m, inner)}" if self.chance(0.5) else f"{m} = {n}[0] if {n} else {self.literal(inner, 1)}")
            else: self.put(f"for {m} in {n}.values(): {self.grow(m, inner)}" if self.chance(0.5) else f"{m} = {n}.setdefault({self.e(t[1], 1)}, {self.literal(inner, 1)})")
            if not self.lines[-1].lstrip().startswith("for"): self.scope[m] = inner; self.put(self.grow(m, inner))
            return
        if self.has("nested") and self.chance(0.3): self.put(f"{m} = [{n}, {self.pick((n, self.literal(t, 1)))}]"); self.scope[m] = ("list", t); self.put(self.grow(f"{m}[{self.pick((0, 1))}]", t)); return
        self.put(f"{m} = {n}"); self.scope[m] = t; self.put(self.grow(self.pick((m, n)), t))

    def grow(self, n, t):
        if t[0] == "list": return f"{n}.append({self.e(t[1], 1)})"
        if t[0] == "dict": return f"{n}[{self.e(t[1], 1)}] = {self.e(t[2], 1)}"
        return f"{n}.add({self.e(t[1], 1)})"

    def unpack(self):
        r = self.r; E = self.e; k = r.randint(0, 4); a, b, c = self.name(), self.name(), self.name()
        if k == 0: ns = [v for v in self.vars("int") if v not in self.fixed]; n, m = (self.pick(ns), self.pick(ns)) if ns else (a, b); self.put(f"{n}, {m} = {E('int', 2)}, {E('int', 2)}"); self.scope[n] = self.scope[m] = "int"
        elif k == 1: t = self.type(1); u = self.type(1); self.put(f"{a}, {b} = {E(('tuple', t, u), 2)}"); self.scope[a] = t; self.scope[b] = u
        elif k == 2 and self.loose: t = self.pick(SIMPLE); xs = E(("list", t), 1); self.put(self.pick((f"{a}, *{b} = {xs} or [{self.literal(t)}]", f"{a}, *{b} = [{E(t, 1)}] + {xs}", f"*{b}, {a} = {xs} + [{E(t, 1)}]"))); self.scope[a] = t; self.scope[b] = ("list", t)
        elif k == 3: t = self.pick(SIMPLE); self.put(f"{a} = {b} = {E(t, 2)}"); self.scope[a] = self.scope[b] = t
        elif self.loose: self.put(f"({a}, {b}), {c} = ({E('int', 1)}, {E('str', 1)}), {E('int', 1)}"); self.scope[a] = self.scope[c] = "int"; self.scope[b] = "str"

    def inner(self):
        """Lists in lists and maps, changed at a place inside."""
        r = self.r; a, i, j = self.name("g"), self.name("i"), self.name("j"); h, w = r.randint(1, 3), r.randint(1, 3)
        self.put(self.pick((f"{a} = [[0] * {w} for _ in range({h})]", f"{a} = [[{i} * {j} for {j} in range({w})] for {i} in range({h})]", f"{a} = [[0] * {w}] * {h}" if self.has("alias") else f"{a} = [[1] * {w} for _ in range({h})]"))); self.scope[a] = ("list", ("list", "int"))
        self.put(f"for {i} in range({h}):"); self.put(f"    for {j} in range({w}):"); self.put(f"        {self.pick(('if ' + f'({i} + {j}) % 2: ', '', ''))}{a}[{i}][{j}] {self.pick(('+=', '=', '-='))} {self.pick((i, j, f'{i} * {j}'))} + {self.e('int', 1)}")
        if self.loose and self.chance(0.4): b = self.name("g"); self.put(f"{b} = [list(row) for row in zip(*{a})]"); self.scope[b] = ("list", ("list", "int"))

    def trying(self):
        r = self.r; self.put("try:"); self.block(r.randint(1, 2))
        self.put(f"    {self.pick(('raise ValueError(' + self.e('str', 1) + ')', self.risk(), self.risk(), 'pass'))}"); old = dict(self.scope); kinds = "ValueError KeyError IndexError ZeroDivisionError TypeError RuntimeError (ValueError,KeyError) LookupError ArithmeticError Exception".split()
        for k in r.sample(kinds, r.randint(1, 3)):
            e = self.name("e"); self.put(f"except {k.replace(',', ', ')}" + (f" as {e}:" if self.chance(0.5) else ":")); self.block(1)
            if self.lines[-1] and f"as {e}:" in "\n".join(self.lines[-8:]) and self.chance(0.7): self.put(f"    {self.pick([v for v in self.vars('str') if v not in self.fixed] or ['s'])} = {self.pick((f'str({e})', f'type({e}).__name__', f'repr({e})', f'{e}.args[0] if isinstance({e}.args[0], str) else str({e})'))}")
        if self.chance(0.25): self.put("else:"); self.block(1)
        if self.chance(0.3): self.put("finally:"); self.block(1)

    def risk(self): E = self.e; return self.pick((f"[1, 2][{E('int', 1)}]", f"{E('int', 1)} // {E('int', 1)}", f"int({E('str', 1)})", "{'a': 1}[" + E("str", 1) + "]", f"{E('str', 1)} + {E('int', 1)}", f"{E(('list', 'int'), 1)}.index({E('int', 1)})", f"{E(('list', 'int'), 1)}.remove({E('int', 1)})", f"None.x", f"{E('int', 1)}[0]", f"len({E('int', 1)})", f"a, b = {E(('list', 'int'), 1)}"))

    def closure(self):
        """A function in a function, which reads or changes the names around it."""
        r = self.r; f = self.name("f"); x = self.name("x"); ints = [v for v in self.vars("int") if v not in self.fixed and "." not in v]; old = dict(self.scope)
        if ints and self.chance(0.4): n = self.pick(ints); self.put(f"def {f}({x}):"); self.put(f"    nonlocal {n}"); self.put(f"    {n} {self.pick(('+=', '-='))} {x}"); self.put(f"    return {n}")
        elif self.chance(0.3): self.put(f"def {f}({x}, seen=[]):"); self.put(f"    seen.append({x})"); self.put("    return len(seen)")
        elif self.chance(0.3): i = self.name("i"); self.put(f"{f}s = [lambda {x}: {x} + {i} for {i} in range(3)]"); self.put(f"{f} = {f}s[{r.randint(0, 2)}]")
        else: self.scope[x] = "int"; body = self.e("int", 2); self.scope = old; self.put(f"{f} = lambda {x}: {body}")
        self.new("int", f"{f}({self.e('int', 1)}) + {f}({r.randint(0, 5)})")
        if self.chance(0.4): self.new(("list", "int"), f"list(map({f}, {self.e(('list', 'int'), 1)}))")

    def generator(self):
        r = self.r; g = self.name("g"); x = self.name("x"); n = r.randint(1, 5)
        self.put(f"{g} = ({self.pick((f'{x} * {x}', f'({x}, str({x}))', f'{x} % 3'))} for {x} in range({n + 2}))"); self.new("str", f"str([{self.pick((f'next({g}), next({g})', f'v for v in {g}', f'next({g}, None)', f'sum(1 for _ in {g})'))}])")
        if self.chance(0.6): self.new("str", f"str(list({g}))")

    def mixed(self):
        """A name whose value changes its type, and a list with values of several types."""
        n = self.name("m"); a, b = self.plain_type(), self.plain_type(); self.put(f"{n} = {self.e(a, 1)}"); self.put(f"if {self.e('bool', 1)}: {n} = {self.e(b, 1)}"); self.new("str", f"str({n})")
        if self.chance(0.5): self.new("str", f"repr([{self.e('int', 1)}, {self.e('str', 1)}, None, {self.e('bool', 1)}, ({self.e('int', 1)},)])")

    def function(self):
        r = self.r; f = self.name("f"); ps = []; self.lines = []; self.deep = 1; self.fixed = set(self.constants); self.scope = {}; self.loop = 0; self.whole = self.chance(0.5)
        for i in range(r.randint(1, 4)): t = self.type(); ps.append((self.name("p"), t, None))
        if self.has("calls") and self.chance(0.3): t = self.pick(SIMPLE); ps.append((self.name("p"), t, self.literal(t)))
        if self.has("cached") and all(t in SIMPLE or t[0] == "tuple" and all(x in SIMPLE for x in t[1:]) for _, t, _ in ps): self.top.append(self.pick(("@functools.lru_cache(maxsize=None)", "@functools.cache", "@functools.lru_cache", *(("@functools.lru_cache(maxsize=2)",) if self.loose else ()))))
        self.scope = {**self.constants, **{n: t for n, t, _ in ps}}; self.ret = self.type(); self.top.append(f"def {f}({', '.join(n + (f'={v}' if v is not None else '') for n, _, v in ps)}):")
        if self.has("globals") and self.chance(0.5): self.put("global COUNT"); self.put(f"COUNT += {r.randint(1, 3)}")
        for _ in range(r.randint(2, 6)): self.statement()
        if self.has("bare") and self.chance(0.4): self.put(self.e(self.ret, 2))   # the last line gives nothing without its return
        elif self.whole: self.put(f"return ({', '.join([*map(self.seen, list(self.scope)[-8:]), '0'])})")   # what every name holds at the end, so that no difference stays inside
        else: self.put(f"return {self.e(self.ret, 3)}"); self.fns.append((f, ps, self.ret))
        self.top += self.lines
        for _ in range(r.randint(3, 5)): self.calls.append(f"{f}({', '.join(self.literal(t) for _, t, v in ps if v is None or self.chance(0.4))})")

    # classes: a type ("obj", C) stands for an object of the class C
    def klass(self):
        """A class: its fields, methods that read and change them and that a class below takes over, and the methods behind signs such as == and []."""
        r = self.r; c = self.name("C"); free = [n for n, k in self.classes.items() if not k["data"]]; up = self.pick(free) if free and self.chance(0.5) else None
        b = self.classes[up] if up else dict(fields=[], methods=[], signs={}, ps=[], makers=[]); data = "" if up else self.pick(("", "", "", "()", "(order=True)", "(frozen=True)", "(eq=False)"))
        own = [(self.name("a"), self.pick(SIMPLE) if data == "(order=True)" or self.chance(0.4) else self.pick((self.type(1), ("list", "int"), ("list", "str")))) for _ in range(r.randint(1, 3))]
        k = self.classes[c] = dict(fields=b["fields"] + own, methods=list(b["methods"]), signs=dict(b["signs"]), ps=list(b["ps"]), makers=[], data=data); given = False
        self.top += ([f"@dataclasses.dataclass{'' if data == '()' else data}"] if data else []) + [f"class {c}({up}):" if up else f"class {c}:"]; inside = {**self.constants, **{f"self.{n}": t for n, t in k["fields"]}, "self": ("obj", c)}
        if data:
            for n, t in own:
                given = given or self.chance(0.3); v = self.literal(t, 1) if t in SIMPLE or t[0] in ("tuple", "maybe") else f"dataclasses.field(default_factory=lambda: {self.literal(t, 1)})"
                k["ps"].append((n, t, v if given else None)); self.top.append(f"    {n}: {t if t in SIMPLE else 'object' if t[0] == 'maybe' else t if t == 'float' else t[0]}" + (f" = {v}" if given else ""))
            k["signs"].update(repr=1, **({} if data == "(eq=False)" else {"eq": 1}), **({"lt": 1} if "order" in data else {}))
        else:
            n = self.name("n") if self.chance(0.3) else ""; k["ps"] += [(self.name("p"), t, None) for _, t in own[:-1]] + [(self.name("p"), own[-1][1], self.literal(own[-1][1], 1) if own[-1][1] in SIMPLE and self.chance(0.4) else None)]
            if up and any(v is not None for _, _, v in b["ps"]): k["ps"] = [(p, t, None) for p, t, _ in k["ps"]]
            if n: self.top.append(f"    {n} = {r.randint(0, 3)}"); k["fields"] = k["fields"] + [(n, "int")]; inside[f"self.{n}"] = "int"
            self.top.append(f"    def __init__(self, {', '.join(p + (f'={v}' if v is not None else '') for p, _, v in k['ps'])}):")
            if up: self.top.append(f"        super().__init__({', '.join(p for p, _, _ in k['ps'][:len(b['ps'])])})")
            for (a, _), (p, _, _) in zip(own, k["ps"][len(b["ps"]):]): self.top.append(f"        self.{a} = {p}")
            if n: self.top.append(f"        {self.pick((c, 'self'))}.{n} += 1")
        fixed = {*self.constants, "self", *([f"self.{n}" for n, _ in own] if "frozen" in data else [])}
        for _ in range(r.randint(1, 3)):
            old = [m for m in b["methods"] if m[3] == ""] if up and self.chance(0.5) else []
            m, ps, ret, how = self.pick(old) if old else (self.name("m"), [(self.name("p"), self.type(1), None) for _ in range(r.randint(0, 2))], self.type(1), self.pick(("", "", "", "", "property", "staticmethod")))
            if how == "property": ps = []
            scope = {**({n: t for n, t in inside.items() if n in self.constants} if how == "staticmethod" else inside), **{p: t for p, t, _ in ps}}
            self.method(f"def {m}({', '.join((['self'] if how != 'staticmethod' else []) + [p for p, _, _ in ps])}):", scope, ret, fixed, how, f"super().{m}({', '.join(p for p, _, _ in ps)})" if old else ""); k["methods"] = [x for x in k["methods"] if x[0] != m] + [(m, ps, ret, how)]
        if self.chance(0.3): m = self.name("m"); p = self.name("p"); self.scope = {p: "int"}; self.top += ["    @classmethod", f"    def {m}(cls, {p}):", f"        return cls({', '.join(self.e(t, 1) for _, t, v in k['ps'] if v is None or self.chance(0.5))})"]; k["makers"] = [(m, [(p, "int", None)])]
        self.signs(c, k, inside, fixed)

    def method(self, head, scope, ret, fixed, how="", above=""):
        self.lines = []; self.deep = 2; self.fixed = set(fixed); self.scope = dict(scope); self.loop = 0; self.whole = False; self.ret = ret
        if above: v = self.name(); self.put(f"{v} = {above}"); self.scope[v] = ret
        for _ in range(self.r.choice((0, 0, 1, 2, 3))): self.statement()
        self.top += ([f"    @{how}"] if how else []) + ["    " + head, *self.lines, f"        return {self.e(ret, 2)}"]

    def signs(self, c, k, inside, fixed):
        """The methods with two lines around their name. `k["signs"]` holds for each the type of what it gives."""
        s = k["signs"]; data = k["data"]; boxes = [(n, t) for n, t in k["fields"] if isinstance(t, tuple) and t[0] in ("list", "tuple", "dict", "set")]; lists = [(n, t) for n, t in boxes if t[0] == "list"]; plain = [n for n, t in k["fields"] if t in SIMPLE]; add = lambda head, line: self.top.extend((f"    def {head}:", f"        {line}"))
        if not data and self.chance(0.4): f = [f"self.{n}" for n, _ in k["fields"][:2]]; add("__eq__(self, o)", f"return isinstance(o, {c}) and ({', '.join(f)},) == ({', '.join(x.replace('self', 'o') for x in f)},)"); s["eq"] = 1; self.chance(0.4) and plain and add("__hash__(self)", f"return hash(self.{plain[0]})")
        if "order" not in data and plain and self.chance(0.3): n = self.pick(plain); add("__lt__(self, o)", f"return self.{n} < o.{n}"); s["lt"] = 1
        if not data and self.chance(0.4): add(f"{self.pick(('__repr__', '__str__', '__repr__'))}(self)", f"return f'{c}({', '.join('{self.%s!r}' % n if self.chance(0.5) else '{self.%s}' % n for n, _ in k['fields'][:3])})'"); s["str"] = 1; s["repr"] = s.get("repr", 0) or self.top[-2].count("__repr__")
        if boxes and self.chance(0.4): add("__len__(self)", f"return len(self.{self.pick(boxes)[0]})"); s["len"] = 1
        if self.chance(0.2): self.method("def __bool__(self):", inside, "bool", fixed)
        if lists and self.chance(0.5): n, t = self.pick(lists); add("__getitem__(self, i)", f"return self.{n}[i]"); s["item"] = t[1]
        if lists and self.chance(0.4): n, t = self.pick(lists); add("__iter__(self)", self.pick((f"return iter(self.{n})", f"yield from self.{n}", f"for x in self.{n}: yield x"))); s["iter"] = t[1]
        if lists and self.chance(0.3): n, t = self.pick(lists); add("__contains__(self, x)", f"return x in self.{n}"); s["in"] = t[1]
        if self.chance(0.3): p = self.name("p"); self.method(f"def {self.pick(('__add__', '__add__', '__sub__', '__mul__', '__call__'))}(self, {p}):", {**inside, p: "int"}, "int", fixed); s[re.search(r"__(\w+)__\(self, " + p, "\n".join(self.top))[1]] = 1

    def of(self, t, d):
        """An expression of the type `t` that asks an object, or None."""
        r = self.r; E = self.e; some = []; mine = [(o, x) for o, x in self.scope.items() if isinstance(x, tuple) and x[0] == "obj"]
        for o, x in mine:
            c = x[1]; k = self.classes[c]; s = k["signs"]; p = self.pick([n for n, y in mine if y == x])
            if o != "self": some += [lambda n=n, o=o: f"{o}.{n}" for n, u in k["fields"] if u == t] * 2
            some += [lambda m=m, o=o: f"{o}.{m[0]}" if m[3] == "property" else self.call((f"{o}.{m[0]}", m[1]), d) for m in k["methods"] if m[2] == t] * 3
            if t == "bool": some += [lambda a=a: a for a in (f"({o} == {p})", f"({o} != {p})", f"({o} is {p})", f"isinstance({o}, {self.pick(list(self.classes))})", f"bool({o})", f"(not {o})", f"({o} in [{p}])", *((f"({o} < {p})", f"({o} > {p})", f"(min({o}, {p}) is {o})") if "lt" in s else ()))]
            if t == "bool" and "in" in s: some.append(lambda o=o, u=s["in"]: f"({self.closed(u, d)} in {o})")
            if t == "int": some += [lambda a=a: a for a in ([f"len({o})"] if "len" in s else []) + [f"len({{{o}, {p}}})", f"[{p}, {o}].index({o})"]] + [lambda o=o, q=q: f"({o} {q} {self.closed('int', d)})" for n, q in (("add", "+"), ("sub", "-"), ("mul", "*")) if n in s] + ([lambda o=o: f"{o}({E('int', d)})"] if "call" in s else [])
            if t == "str": some += [lambda a=a: a for a in ([f"str({o})", f"f'<{{{o}}}>'", f"'%s' % {o}"] if s.get("str") or s.get("repr") else []) + ([f"repr({o})", f"str([{o}])", f"f'{{{o}!r:>12}}'"] if s.get("repr") else []) + [f"type({o}).__name__"]]
            if s.get("item") == t: some += [lambda o=o: f"{o}[{self.place(d)}]"] * 2
            if t == ("list", s.get("item")): some += [lambda o=o: f"{o}[{self.cut(d)}]"]
            if t == ("list", s.get("iter")): some += [lambda a=a: a for a in (f"list({o})", f"[*{o}]", f"[x for x in {o}]")]
        return self.pick(some)() if some else None

    def object(self):
        """A new object, a second name for one, a field changed from outside, a method called for what it changes, or a loop over several objects."""
        r = self.r; c = self.pick(list(self.classes)); k = self.classes[c]; there = [n for n, t in self.scope.items() if t == ("obj", c) and n != "self"]; j = r.randint(0, 6); o = self.name("o"); in_method = "self" in self.scope
        def make(): m = self.pick(k["makers"] + [("", k["ps"])] * 2); return self.call((c + ("." + m[0] if m[0] else ""), m[1]), 1)
        if j < 2 and not in_method or not there: self.put(f"{o} = {make()}"); self.scope[o] = ("obj", c)
        elif j < 3: self.put(f"{o} = {self.pick(there)}"); self.scope[o] = ("obj", c)
        elif j == 3: n, t = self.pick(k["fields"]); self.put(f"{self.pick(there)}.{n} {self.pick(('=', '=', '+=')) if t in ('int', 'str') else '='} {self.e(t, 2)}")
        elif j == 4 and k["methods"]: m = self.pick(k["methods"]); a = self.pick(there); self.put(f"{a}.{m[0]}" if m[3] == "property" else self.call((f"{a}.{m[0]}", m[1]), 2))
        elif j == 5 and "lt" in k["signs"]: n = self.pick(k["fields"])[0]; self.new("str", f"str([{o}.{n} for {o} in {self.pick(('sorted(%s)', 'sorted(%s, reverse=True)', '[max(%s)]'))} ])".replace("%s", f"[{self.pick(there)}, {make()}, {make()}]").replace(" ]", "]")) if "set" not in str(dict(k["fields"])[n]) else None
        else: self.put(f"for {o} in [{self.pick(there)}, {make()}]:"); self.body(r.randint(1, 2), [(o, ("obj", c))])

    def seen(self, n):
        """What can be shown of the value of a name: of an object its text or a field."""
        t = self.scope[n]
        if not (isinstance(t, tuple) and t[0] == "obj"): return n
        k = self.classes[t[1]]; return f"str({n})" if k["signs"].get("str") or k["signs"].get("repr") else f"{n}.{k['fields'][0][0]}"


# ---------------------------------------------------------------- answers
def shown(v):
    """A value as the short form shows it."""
    if v is None: return "none"
    if v is True or v is False: return str(v).lower()
    if isinstance(v, (int, float)): return repr(v)
    if isinstance(v, str): return quoted(v)
    if isinstance(v, list): return "[" + " ".join(map(shown, v)) + "]"
    if isinstance(v, tuple): return "(" + " ".join(map(shown, v)) + ")"
    if isinstance(v, dict): return "{" + " ".join(f"{shown(k)}: {shown(x)}" for k, x in v.items()) + "}"
    if isinstance(v, (set, frozenset)): return "set([" + " ".join(map(shown, sorted(v))) + "])"
    return repr(v)


def quoted(s):
    def one(c):
        if c in '"\\': return "\\" + c
        if c in "\n\r\t": return {"\n": "\\n", "\r": "\\r", "\t": "\\t"}[c]
        if c.isprintable(): return c
        n = ord(c); return f"\\x{n:02x}" if n < 256 else f"\\u{n:04x}" if n < 65536 else f"\\U{n:08x}"
    return '"' + "".join(map(one, s)) + '"'


class Late(BaseException): pass
MARK = "== the end of call "


def ordered_fields(namespace, text):
    """Only in a second Python run, show integer sets in generated fields in ascending order."""
    import dataclasses, inspect

    class Ascending(set):
        def __repr__(self):
            return "{" + ", ".join(map(str, sorted(self))) + "}"

    def display(native, names):
        def render(obj):
            # Format a copy. Never replace the set used by the program, or edit brace-shaped text.
            fields = vars(obj)
            changes = {n: Ascending(v) for n in names if type(v := fields.get(n)) is set and len(v) > 1
                       and all(type(x) is int for x in v)}
            if not changes: return native(obj)
            copy = object.__new__(type(obj))
            vars(copy).update(fields, **changes)
            return native(copy)
        return render

    for cls in namespace.values():
        if type(cls) is not type or cls.__module__ != "p" or not dataclasses.is_dataclass(cls): continue
        names = [f.name for f in dataclasses.fields(cls) if f.repr and f.type is set]
        native = cls.__dict__.get("__repr__")
        # CPython creates the default repr with exec. Leave user methods alone.
        if names and inspect.isfunction(native) and inspect.unwrap(native).__code__.co_filename == "<string>":
            cls.__repr__ = display(native, names)

    # Program.signs also prints fields in plain classes. Only wrap its single
    # return f'C1({self.a2!r}, {self.a3})' shape. Never parse rendered text.
    for node in ast.parse(text).body:
        if not isinstance(node, ast.ClassDef) or not re.fullmatch(r"C\d+", node.name): continue
        cls = namespace.get(node.name)
        if type(cls) is not type or cls.__module__ != "p" or dataclasses.is_dataclass(cls): continue
        for fn in node.body:
            if not isinstance(fn, ast.FunctionDef) or fn.name not in ("__str__", "__repr__"): continue
            if fn.decorator_list or ast.unparse(fn.args) != "self" or len(fn.body) != 1 or not isinstance(fn.body[0], ast.Return): continue
            value = fn.body[0].value
            if not isinstance(value, ast.JoinedStr): continue
            fields = value.values[1::2]
            if not 1 <= len(fields) <= 3: continue
            literals = [node.name + "(", *([", "] * (len(fields) - 1)), ")"]
            if [getattr(v, "value", None) for v in value.values[::2]] != literals: continue
            if not all(isinstance(v, ast.FormattedValue) and v.conversion in (-1, ord("r")) and v.format_spec is None
                       and isinstance(v.value, ast.Attribute) and isinstance(v.value.value, ast.Name)
                       and v.value.value.id == "self" and re.fullmatch(r"[an]\d+", v.value.attr) for v in fields): continue
            native = cls.__dict__.get(fn.name)
            if inspect.isfunction(native) and native.__code__.co_firstlineno == fn.lineno:
                setattr(cls, fn.name, display(native, [v.value.attr for v in fields]))


def python(text, calls, seconds=2, *, ascending=False):
    """What Python prints: a line for each call, `fails: KIND: TEXT` for a failure, and what the functions print themselves. None if it takes too long."""
    out = io.StringIO(); g = {"__name__": "p"}
    def late(*_): raise Late()
    old = signal.signal(signal.SIGALRM, late); signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        with contextlib.redirect_stdout(out):
            exec(compile(text, "p.b", "exec"), g)
            if ascending: ordered_fields(g, text)
            for i, c in enumerate(calls):
                try: print(shown(eval(c, g)))
                except RecursionError: return None
                except Exception as e: print(f"fails: {type(e).__name__}: {e}")
                print(quoted(f"{MARK}{i}"))
    except (Late, MemoryError): return None
    finally: signal.setitimer(signal.ITIMER_REAL, 0); signal.signal(signal.SIGALRM, old)
    return out.getvalue()


def run(cmd, seconds=60, **more):
    try: p = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, timeout=seconds, **more)
    except subprocess.TimeoutExpired: return 124, "", "no end"
    return p.returncode, p.stdout.decode(errors="replace"), p.stderr.decode(errors="replace")


def shows(calls, marks=False):
    return "".join(f"show {c}\n" + (f'show "{MARK}{i}"\n' if marks else "") for i, c in enumerate(calls))


def source(text, calls, marks=False):
    # A sheet of bare show lines reads unprefixed braces in the short spelling.
    # Put the spelling declaration last so typed refusals still name the same calls.
    spelling = "" if re.search(r"^def\s", text, re.M) else "def _python_sheet(): return 0\n"
    return text + shows(calls, marks) + spelling


def free(d, text, calls, seconds=20):
    f = d / "p.b"; f.write_text(source(text, calls, True)); code, out, err = run([SHORT, "run", str(f)], seconds)
    return code, (out or err).replace(f"{f}: ", "")


UNUSED = re.compile(r"^no test or show reaches: .*\n", re.M)   # what is said about a function or constant that has no types because nothing uses it
def typed(d, text, calls):
    """The program compiled with types: ("refused", why), ("defect", why) or ("ran", what it prints)."""
    f, s, b, x = (d / n for n in ("p.b", "p.bfc", "p.bf", "p")); f.write_text(source(text, calls, True)); code, out, err = run([SHORT, LIB, str(f), str(s)])
    if code: return "refused", (out + err).replace(f"{f}: ", "").strip()
    env = {**os.environ, "BAIFAI_COMPILER": os.environ.get("BAIFAI_COMPILER", str(ROOT / "target/baifai/rebuilt.bf"))}; code, out, err = run([COMMAND, "assemble", str(s), str(b)], env=env)
    if code: return "refused" if "E_MODULE_SIZE" in out + err else "defect", (out + err).strip()[:400]   # one that is too large runs without types
    code, out, err = run([NATIVE, str(b), RUNTIME, str(x)])
    if code: return "defect", (out + err).strip()[:400]
    x.chmod(0o755); code, out, err = run([str(x)]); out = UNUSED.sub("", out); return "ran", out if code in (0, 1) else f"{out}ended with {code}: {err.strip()[:200]}"


WORDS = (3, 11) <= sys.version_info < (3, 14)   # the texts of failures are those of these versions
REFUSED = re.compile(r"^line \d+: (?!fails)")


FAILS = re.compile(r"(.*?)\bfails: (?:line \d+: )?(?:((?:[A-Z]\w*(?:Error|Exception|Interrupt|Exit)|StopIteration)(?=: |$))(?:: )?)?(.*)", re.S)


def kind(text):
    """The kind of the failure with which a call ends, "" for an answer."""
    m = FAILS.fullmatch(text); return m[2] or "failure" if m else ""


LIBRARY = re.compile(r"math\.(a?(sin|cos|tan)h?|atan2|exp|expm1|log|log2|log10|log1p|pow|cbrt|hypot|dist|e?gamma|erfc?)\b|geometric_mean"); NUMBER = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?(?:e[-+]?\d+)?(?![\w.])")
def close(a, b):
    """The same but for the last digit of some fractions: what sin and exp give is up to the system's library, and the short form rounds them rightly."""
    return NUMBER.sub("_", a) == NUMBER.sub("_", b) and all(x == y or abs(float(x) - float(y)) <= 2 * math.ulp(float(x)) for x, y in zip(NUMBER.findall(a), NUMBER.findall(b)))


TEXTS = re.compile(r"\{('(?:[^'\\]|\\.)*'(?:, '(?:[^'\\]|\\.)*')+)\}"); GOT = re.compile(r"(too many values to unpack \(expected \d+), got \d+\)")
def evened(t):
    """Without what differs from run to run or between versions of Python: the order of a set's texts, and since 3.14 how many values there were to unpack."""
    return GOT.sub(r"\1)", TEXTS.sub(lambda m: "{" + ", ".join(sorted(re.findall(r"'(?:[^'\\]|\\.)*'", m[1]))) + "}", t))


def alike(want, got, way, text=""):
    """What a call gives in the short form says what Python's says. Of a failure that the program raises itself only the text is there."""
    want, got = evened(want), evened(got)
    if want == got or LIBRARY.search(text) and close(want, got): return True
    w, g = FAILS.fullmatch(want), FAILS.fullmatch(got)
    if not g: return False
    if LIMIT.search(g[3]) and (way == "typed" or "too large to work with" in g[3]): return True
    if way == "typed": return bool(w)
    if not w or w[1] != g[1]: return False
    if g[2] is None: return not WORDS or g[3].strip("'\"") == w[3].strip("'\"")
    return g[2] == w[2] and (g[3] == w[3] or not WORDS) or w[2] in ("UnboundLocalError", "NameError") and g[2] == "NameError"


def caught_failure(d, text, calls, i, before_python, before_short, w, g):
    """A bare message can look like a class. Require the exact original bytes and independent class and text."""
    name = "_check_raised_call"
    if name in text or any(name in c for c in calls): return False
    prefix, kind, message = w.groups()
    if not kind or g != prefix + "fails: " + message: return False
    # Repeat the prefix, including all its effects. A normal return cannot supply the pair.
    probe = text + f"""
def {name}():
    try:
        _answer = ({calls[i]})
    except Exception as _error:
        return type(_error).__name__, str(_error)
    return None
"""
    checked = calls[:i] + [name + "()"]
    suffix = prefix + shown((kind, message)) + f'\n"{MARK}{i}"\n'
    code, actual = free(d, probe, checked)
    if code or actual != before_short + suffix: return False
    return python(probe, checked) == before_python + suffix


def first_other(want, got, calls, way, text="", ordered=None, *, d=None):
    """The first call that gives something else, with what Python gives and what it gave, or None; and the known limits that were met on the way."""
    whole_want, whole_got = want, got
    met = []
    for i, c in enumerate(calls):
        pw, pg = len(whole_want) - len(want), len(whole_got) - len(got)
        mark = f'"{MARK}{i}"\n'; w, _, want = want.partition(mark); g, there, got = got.partition(mark)
        if ordered is not None:
            exact, end, ordered = ordered.partition(mark)
            if not end: raise AssertionError(("missing ascending set reference", i))
            if exact != w:
                if not there or exact != g: return (i, exact, g), met
                met.append("ascending integer set in a generated field")
                continue
        if way == "free" and d is not None and "fails: " in w:
            a, b = FAILS.fullmatch(w.removesuffix("\n")), FAILS.fullmatch(g.removesuffix("\n"))
            # Neither a missing type nor a prefix in the program's text can decide this comparison.
            if a and (FAILS.fullmatch("fails: " + a[3])[2] or b and b[2] and g.startswith(b[1] + "fails: " + b[2])):
                if (there and w.endswith("\n") and g.endswith("\n") and
                        caught_failure(d, text, calls, i, whole_want[:pw], whole_got[:pg], a, g[:-1])): continue
                return (i, w, g), met
        w = w.rstrip("\n"); g = g.rstrip("\n")
        if there and alike(w, g, way, text + c): continue
        why = known(way, w, g, text + c)
        if not why: return (i, w, g), met
        met.append(why)
        if not there: break
    return None, met


def reason(t):
    """A refusal without its own names and numbers, so that the same ones can be counted."""
    t = re.sub(r"^line \d+: ", "", t.split("\n")[0]); t = re.sub(r"'[^']*'|\"[^\"]*\"|`[^`]*`", "_", t); return re.sub(r"\b(v|p|x|y|f|g|k|m|n|e|i|j)?\d+\b", "_", t)[:110]


# the stated limits of the short form, always met with a failure and never with another answer: (way, what it says, what the program holds, why)
KNOWN = [(w, re.compile(a), re.compile(b), c) for w, a, b, c in (
    ("typed", r"no key|a key is missing", r"\b(defaultdict|Counter)\b", "a map with values of its own for missing keys: the program runs again without types"),
    ("", r"E_HEAP_LIMIT", r"", "one text of more than 256 MiB"),
    ("", r"^[^\n]*\d{4301}", r"", "Python refuses to write a number of more than 4,300 digits"),
    ("", r"NotImplementedError: isidentifier\(\) knows only", r"isidentifier", "isidentifier of other letters than those of ASCII is refused"),
    ("", r"" if sys.version_info < (3, 14) else r"(?!)", r"\\B[^\n]*, ''\)", "\\B is in an empty text since Python 3.14"))]


def known(way, want, got, text): return next((c for w, a, b, c in KNOWN if w in ("", way) and a.search(got) and b.search(text)), "")


def judge(d, text, calls, ways=("free", "typed"), sheet=False):
    """The faults of a program, and what became of it in each way. From a sheet the expressions that have no types are taken out for the run with types."""
    want = python(text, calls); faults, became = [], {}
    if want is None or len(want) > 200000: return [], {"free": "too long"}
    if "free" in ways:
        # Both Program.klass and Program.signs can render an integer set.
        ordered = None
        if ("@dataclasses.dataclass" in text and ": set" in text) or "def __repr__(" in text or "def __str__(" in text:
            ordered = python(text, calls, ascending=True)
            if ordered is None: raise AssertionError("ascending set reference did not finish")
        code, got = free(d, text, calls)
        if REFUSED.match(got) and not want.startswith(got[:20]) and "\n" not in got.strip(): became["free"] = "refused: " + reason(got)
        else:
            became["free"] = "ran"; x, met = first_other(want, got, calls, "free", text, ordered, d=d); became.update({f"free limit {i}": m for i, m in enumerate(met)})
            if x and x[2].startswith("no end"): became["free"] = "no end"
            elif x: faults.append(("free", *x))
    if "typed" in ways:
        how, got = typed(d, text, calls)
        if sheet and how == "refused":
            left = list(calls); first = len(text.split("\n")) - 1
            while how == "refused" and (m := re.match(r"line (\d+): ", got)) and int(m[1]) > first and len(left) > 1:
                del left[(int(m[1]) - first - 1) // 2]; how, got = typed(d, text, left)
            if how != "refused": calls = left; want = python(text, calls); became["typed calls"] = f"{len(calls) // 10}x of 40 on a sheet"
        became["typed"] = "ran" if how == "ran" else f"{how}: {reason(got)}"
        if how == "defect": faults.append(("defect", 0, "", got))
        elif how == "ran":
            x, met = first_other(want, got, calls, "typed", text); became.update({f"typed limit {i}": m for i, m in enumerate(met)})
            if x: faults.append(("typed", *x))
    return faults, became


# ---------------------------------------------------------------- smaller programs
class Cut(ast.NodeTransformer):
    """The program with its place number `at` made smaller: a statement left out, a block in the place of its statement, a part in the place of an expression."""
    def __init__(self, at): self.at = at; self.i = -1; self.done = False
    def turn(self): self.i += 1; return self.i == self.at
    def generic_visit(self, node):
        for field, old in ast.iter_fields(node):
            if isinstance(old, list) and old and isinstance(old[0], ast.stmt):
                new = []
                for s in old:
                    if self.turn(): self.done = True; continue
                    if isinstance(s, (ast.If, ast.For, ast.While, ast.Try, ast.With)) and self.turn(): self.done = True; new += s.body; continue
                    if isinstance(s, (ast.If, ast.For, ast.While, ast.Try)) and s.orelse and self.turn(): self.done = True; new += s.orelse; continue
                    new.append(self.visit(s))
                setattr(node, field, new or [ast.Pass()])
            elif isinstance(old, list): setattr(node, field, [self.visit(x) if isinstance(x, ast.AST) else x for x in old])
            elif isinstance(old, ast.AST): setattr(node, field, self.visit(old))
        return node
    def visit(self, node):
        if isinstance(node, ast.expr) and not isinstance(getattr(node, "ctx", None), (ast.Store, ast.Del)) and not isinstance(node, (ast.Name, ast.JoinedStr, ast.FormattedValue)):
            if isinstance(node, ast.Constant):
                small = {int: 1, str: "a", float: 0.5}.get(type(node.value))
                if small is not None and node.value != small and self.turn(): self.done = True; return ast.Constant(small)
                if isinstance(node.value, str) and len(node.value) > 1:
                    h = len(node.value) // 2
                    if self.turn(): self.done = True; return ast.Constant(node.value[:h])
                    if self.turn(): self.done = True; return ast.Constant(node.value[h:])
                if type(node.value) is int and abs(node.value) > 9 and self.turn(): self.done = True; return ast.Constant(node.value // 10)
                return node
            for c in ast.iter_child_nodes(node):
                if isinstance(node, ast.Call) and c is node.func: c = getattr(c, "value", None)   # a call never becomes the function that it calls
                if isinstance(c, ast.expr) and self.turn(): self.done = True; return c
            if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
                for i in range(len(node.elts)):
                    if self.turn(): self.done = True; node.elts.pop(i); return node
            if isinstance(node, ast.Dict):
                for i in range(len(node.keys)):
                    if self.turn(): self.done = True; node.keys.pop(i); node.values.pop(i); return node
            if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
                for g in node.generators:
                    if g.ifs and self.turn(): self.done = True; g.ifs = []; return node
        return self.generic_visit(node)


def n_first(text): return "def " not in text
THING = re.compile(r"<(?:function|built-in|module|class|bound|generator|[\w.]+ object|\w+\.\w+)\b")   # what has no text of its own that both could write


def smaller(d, text, calls, fault, seconds=60):
    """The smallest program found that still differs in this way: an answer in place of a failure stays one, and a failure keeps its kind."""
    end = time.time() + seconds; way = fault[0]; ways = ("free",) if way == "free" else ("typed",); sort = lambda f: (f[0], kind(f[2]), kind(f[3])) if f[0] != "defect" else (f[0], reason(f[3]))
    def bad(t, cs):
        try: compile(t, "p.b", "exec"); [compile(c, "p.b", "eval") for c in cs]
        except (SyntaxError, ValueError, OverflowError): return False
        try: return any(sort(f) == sort(fault) and not THING.search(f[2]) for f in judge(d, t, cs, ways)[0])
        except Exception: return False
    for c in calls if n_first(text) else [calls[min(fault[1], len(calls) - 1)]]:
        if bad(text, [c]): calls = [c]; break
    whole = lambda: text + "\n# calls\n" + "\n".join(calls)
    def parts(t):
        a, _, b = t.partition("\n# calls\n"); return a + "\n", [l for l in b.split("\n") if l]
    tree = text + "".join(f"({c})\n" for c in calls); n = len(calls)
    def split(src):
        m = ast.parse(src); k = [ast.unparse(s) for s in m.body[-n:]]; return "\n".join(ast.unparse(s) for s in m.body[:-n]) + "\n", k
    changed = True
    while changed and time.time() < end:
        changed = False; at = 0
        while time.time() < end:
            m = ast.parse(tree); c = Cut(at); m = c.visit(m)
            if not c.done: break
            try: new = ast.unparse(ast.fix_missing_locations(m)) + "\n"; t, cs = split(new)
            except Exception: at += 1; continue
            if len(new) < len(tree) and len(cs) == n and bad(t, cs): tree = new; changed = True
            else: at += 1
    t, cs = split(tree) if bad(*split(tree)) else (text, calls)
    return t, cs


# ---------------------------------------------------------------- the check
def one(job):
    seed, i, ways, cut = job; p = Program(f"{seed}/{i}")
    with tempfile.TemporaryDirectory() as t:
        d = Path(t); ways = ways if not p.loose else tuple(w for w in ways if w == "free")
        try: compile(p.text, "p.b", "exec")
        except SyntaxError as e: return i, [("harness", 0, str(e), p.text)], {}, len(p.calls), None
        faults, became = judge(d, p.text, p.calls, ways, p.sheet); small = None
        if faults and cut: small = smaller(d, p.text, p.calls, faults[0], cut)
    return i, faults, became, len(p.calls), small


def list_index_failures():
    """041d04b099/120. A handled miss must use the fixed CPython 3.14 text without rendering the value."""
    src = """seen = []
class Item:
    def __repr__(self):
        seen.append(1)
        return 'item'
def missing(xs, x):
    try:
        return xs.index(x)
    except ValueError as e:
        return type(e).__name__, str(e), len(seen)
def direct():
    try:
        raise ValueError('30 is not in list')
    except ValueError as e:
        return str(e)
"""
    calls = ["missing([], 30)", "missing([1], 'x')", "missing([], [])",
             "missing((), 3)", "missing([3], 3)", "direct()", "missing([], Item())"]
    expected = (['("ValueError" "list.index(x): x not in list" 0)'] * 3 +
                ['("ValueError" "tuple.index(x): x not in tuple" 0)', "0",
                 '"30 is not in list"', '("ValueError" "list.index(x): x not in list" 0)'])
    want = "".join(f'{value}\n"{MARK}{i}"\n' for i, value in enumerate(expected))
    if sys.version_info[:2] == (3, 14) and python(src, calls) != want:
        raise AssertionError(("list.index reference", python(src, calls), want))
    with tempfile.TemporaryDirectory() as td:
        code, got = free(Path(td), src, calls)
        if code or got != want:
            raise AssertionError(("list.index", code, got, want))
    print(f"{len(calls)} list lookups and handled failures checked")


def failure_rendering():
    """c60c6b05a5/124 and other messages that look like a different exception."""
    text = """steps = []
def f(m):
    steps.append(m)
    print(len(steps))
    if m == 'seed':
        return 1
    try:
        raise ValueError('a')
    except ValueError as e:
        if m == 'double':
            m = type(e).__name__ * 2
    finally:
        pass
    raise ValueError(m)
"""
    calls = [f"f({m!r})" for m in ("seed", "double", "TypeError", "ValueError", "TypeError: bad", "ValueError: bad", "line 9: TypeError: wrong", "", "seed")]
    want = python(text, calls)
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        code, got = free(d, text, calls)
        if code or not want or not first_other(want, got, calls, "free")[0]:
            raise AssertionError(("expected ambiguous bare message", code, got))
        def check(src, actual, where):
            fault, _ = first_other(want, actual, calls, "free", src, d=d)
            if (fault[0] if fault else None) != where:
                raise AssertionError(("exception replay", where, fault, actual))
        check(text, got, None)
        check(text.replace("raise ValueError(m)", "raise TypeError(m)"), got, 1)
        check(text.replace("raise ValueError(m)", "return ('ValueError', m)"), got, 1)
        check(text.replace("raise ValueError(m)", "raise ValueError('other')"), got, 1)
        check(text.replace("print(len(steps))", "print(3)"), got, 1)
        check(text, got.replace("ValueErrorValueError", "ValueError"), 1)
        check(text, got.replace("TypeError: bad", "ValueError: bad"), 4)
        check(text, got.replace("ValueError: bad", "ValueError: wrong"), 5)
        check(text, got.replace('9\n1\n', '9\n9\n'), 8)
        check(text, got.replace("ValueErrorValueError", "ValueError: ValueErrorValueError"), 1)
        check(text, got.replace("line 9: TypeError: wrong", "line 9: TypeError: other"), 6)
        check(text, got.replace("ValueErrorValueError", "oops"), 1)
        check(text, got.replace("line 9: TypeError: wrong", "line 9: ValueError: other"), 6)
    print("9 calls with ambiguous messages and 12 wrong answers checked")


def set_rendering():
    """Seed 9d6d9d6f34/20 and the former negative-number exception. Keep plain strings exact."""
    text = "import dataclasses\n@dataclasses.dataclass\nclass C1:\n    a2: set\n    a3: int\n"
    calls = ["str(C1(set([100, 1, 1000000000000000]), 5))", "repr(C1({-7, 1, 1000}, 9))",
             "str(C1(set(), 2))", "'{1000, 1}'"]
    expected = ["C1(a2={1, 100, 1000000000000000}, a3=5)", "C1(a2={-7, 1, 1000}, a3=9)",
                "C1(a2=set(), a3=2)", "{1000, 1}"]
    exact = "".join(f'{quoted(s)}\n"{MARK}{i}"\n' for i, s in enumerate(expected))
    raw = python(text, calls)
    if raw is None or python(text, calls, ascending=True) != exact:
        raise AssertionError(("integer set reference", raw, exact))
    with tempfile.TemporaryDirectory() as td:
        code, got = free(Path(td), text, calls + ["str(set([1, 1000]))"])
    if code or got != exact + f'"{{1, 1000}}"\n"{MARK}{len(calls)}"\n':
        raise AssertionError(("set display", code, got))
    if first_other(raw, exact, calls, "free", text, exact)[0]:
        raise AssertionError("ascending set rejected")
    for a, b in [("1, 100,", "100, 1,"), ("1, 100,", "1, 1, 100,"), ("1, 100,", "1, 101,"),
                 ("a3=5", "a3=6"), ("a3=9", "a3=8"), ('"{1000, 1}"', '"{1, 1000}"')]:
        if not first_other(raw, exact.replace(a, b, 1), calls, "free", text, exact)[0]:
            raise AssertionError(("accepted wrong set display", a, b))
    print("5 set displays and 6 wrong answers checked")


def class_set_rendering():
    """f42c3d3bc4/151. A generated method can display an integer set inherited from an ordinary class."""
    text = """class C3:
    def __init__(self, p):
        self.a4 = p
class C27(C3):
    def __repr__(self):
        return f'C27({self.a4!r}, {self.a4})'
    def __str__(self):
        return f'C27({self.a4})'
"""
    calls = ["repr(C27({x for x in [12, 4722366482869645213697]}))", "str(C27({1, -7, 1000}))",
             "repr(C27('{1000, 1}'))", "str(C27([5, 0]))"]
    pair = "{12, 4722366482869645213697}"
    expected = [f"C27({pair}, {pair})", "C27({-7, 1, 1000})", "C27('{1000, 1}', {1000, 1})", "C27([5, 0])"]
    exact = "".join(f'{quoted(s)}\n"{MARK}{i}"\n' for i, s in enumerate(expected))
    raw = python(text, calls)
    with tempfile.TemporaryDirectory() as td:
        code, got = free(Path(td), text, calls)
    if not raw or python(text, calls, ascending=True) != exact or code or got != exact:
        raise AssertionError(("class set display", raw, code, got, exact))
    for before, after in [(pair, "{4722366482869645213697, 12}"), (pair, "{12}"), (pair, "{12, 12}"),
                          (pair, "{12, 13}"), ("[5, 0]", "[0, 5]"), ("{1000, 1}", "{1, 1000}")]:
        if not first_other(raw, exact.replace(before, after, 1), calls, "free", text, exact)[0]:
            raise AssertionError(("accepted wrong class display", before, after))
    # A method doing work must still see the original set, even in the second run.
    custom = text.replace("return f'C27({self.a4})'", "return type(self.a4).__name__")
    if python(custom, ["str(C27({1, 1000}))"], ascending=True) != f'"set"\n"{MARK}0"\n':
        raise AssertionError("changed a custom method")
    print("4 class displays, a custom method and 6 wrong answers checked")


def decode_and_bisect():
    """99820bccae. Preserve exception order even when two arguments are invalid."""
    src = """import bisect
def decoded(b, name, errors='strict'):
    try:
        return b.decode(name, errors), b
    except Exception as e:
        return type(e).__name__
def search(a, x, lo, hi=None):
    try:
        return bisect.bisect_right(a, x, lo, hi)
    except Exception as e:
        return type(e).__name__
def insert(a, x, lo):
    try:
        bisect.insort_left(a, x, lo=lo)
        return a
    except Exception as e:
        return type(e).__name__
"""
    calls = ["b''.decode('a,b,,c')", "bytearray().decode('missing')",
             "decoded(b'x', 'a,b,,c')", "decoded(b'x', 'utf-8')",
             "decoded(b'', None)", "decoded(b'', 'x', False)",
             r"decoded(b'', 'bad\x00name')", r"decoded(b'', 'utf-8', 'bad\x00err')",
             "search({1, 2}, 'é', -2**63)", "search({}, 1, -1)",
             "search(1, 2, -1)", "search(1, 2, 0, 0)", "search({1}, 2, 0, 0)",
             "search([1, 2], 2, 0)", "search([1], 2, 1, 2**63-1)",
             "insert({1}, 2, -1)", "insert([1, 3], 2, 0)"]
    want = python(src, calls)
    with tempfile.TemporaryDirectory() as td:
        code, got = free(Path(td), src, calls)
        if not want or code or got != want:
            raise AssertionError(("decode and bisect", code, want, got))
    print(f"{len(calls)} codec and sequence boundary calls checked")


def empty_wide_ranges():
    """67e168517d. Direction must be decided before narrowing any argument."""
    src = """def describe(r):
    return r.start, r.stop, r.step, repr(r), len(r), list(r), bool(r), r == range(0)
def sliced(r, step):
    return describe(r[::step])
def construct(x, y, s):
    try:
        return describe(range(x, y, s))
    except Exception as e:
        return type(e).__name__
"""
    calls = ["list(range(255577498328323693956078763928809039121500432, 3228447))",
             "describe(range(-2**80))", "describe(range(2**80, 1))",
             "describe(range(-2**80, 4, -1))", "describe(range(7, 7, 2**80))",
             "describe(range(2**80+1, 2**80))", "sliced(range(2**80, 1), -1)",
             "sliced(range(7, 7, 2**80), -3)", "sliced(range(2**80, 1), 2**80)",
             "describe(range(4, -1, -2))", "construct(2**80, 0, 0)",
             "construct(0, 0, 0)", "construct(2**80, None, 1)"]
    want = python(src, calls)
    with tempfile.TemporaryDirectory() as td:
        code, got = free(Path(td), src, calls)
        if not want or code or got != want:
            raise AssertionError(("empty wide ranges", code, want, got))
        # Never materialize a large reference range. Nonempty wide ranges
        # are still outside this interpreter's signed iteration domain.
        for expr in ["range(2**80)", "range(2**80, 2**80+1)", "range(1, 0, -2**80)"]:
            code, got = free(Path(td), src, [expr])
            why = "a range of whole numbers with more than 64 bits isn't there yet"
            if code or not re.fullmatch(r'fails: line \d+: OverflowError: ' + re.escape(why + f'\n"{MARK}0"\n'), got):
                raise AssertionError(("wide range refusal", expr, code, got))
    print(f"{len(calls)} range comparisons and three wide refusals checked")


def json_quoting():
    """A top-level string needs quoting before any attempt to expand indent."""
    # 1c54b156b4, python_calls. Keep the original size, signs and surrounding failures.
    large = "187525063145160756953418530284332514941346527618280836433"
    text = """import json
def checked(o, i, sep=None):
    try:
        return json.dumps(o, indent=i, separators=sep)
    except Exception as e:
        return type(e).__name__
"""
    calls = [f"json.dumps((''), indent=({large}))", f"json.dumps('x', indent=-{large})",
             "json.dumps('a\\x7fb', indent=0.5)", "json.dumps(['\\x7f', '⌘'])",
             "json.dumps('⌘', ensure_ascii=False, indent=[])",
             "json.dumps(['x', ['y']], indent=2)", "json.dumps({'7': [1]}, indent='.')",
             "json.dumps([0, 1], separators=(',', ':'))", "json.dumps('\\\\\\n\\t\"', indent={})",
             f"checked(0, {large})", f"checked([1], -{large})", "checked({}, 0.5)",
             "checked(None, [])", "checked('x', 0.5, [])", "checked('x', 0.5, ['x'])",
             "checked('x', 0.5, False)", "checked('x', 0.5, [1, 2])"]
    want = python(text, calls)
    with tempfile.TemporaryDirectory() as td:
        code, got = free(Path(td), text, calls)
        if not want or code or got != want:
            raise AssertionError(("json.dumps", code, want, got))
    print(f"{len(calls)} JSON calls checked with text, separators and invalid indents")



def sheet_spelling(check_types):
    """Keep the two meanings of the same unprefixed text distinct."""
    # Seed 2a9ba3e1a2, program 193, call 13. Keep the expression independent of generator changes.
    text = "import re, math, itertools, functools, collections, heapq, bisect, json, string\n"
    calls = ["(lambda x, y=2: x * y - len('-'.join(['90:b .z ', '!c-', '!-aa,', 'x=1;y=2', '{x}'])))(int(False))",
             "(lambda x: '{x}')(0)", "(lambda x: f'{x}')(0)", "(lambda x: r'{x}')(0)",
             "'{x}'", "['{x}' for x in [0]]"]
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        f = d / "p.b"
        f.write_text(text + shows(calls))
        code, out, err = run([SHORT, "run", str(f)])
        if code or err or out != '-28\n"0"\n"0"\n"{x}"\n"{x}"\n["0"]\n':
            raise AssertionError(("short sheet", code, out, err))
        want = python(text, calls)
        code, got = free(d, text, calls)
        if code or got != want or not got.startswith("-30\n"):
            raise AssertionError(("Python sheet", code, want, got))
        if check_types:
            # Direct calls of anonymous functions cannot be lowered with types.
            comprehensions = ["['{x}' for x in [0]]", "[f'{x}' for x in [0]]", "[r'{x}' for x in [0]]"]
            want = python("", comprehensions)
            how, got = typed(d, "", comprehensions)
            if how != "ran" or got != want:
                raise AssertionError(("typed Python sheet", how, want, got))
    print(f"{len(calls)} sheet expressions checked in both spellings")


def late_locals():
    """A missing binding must fail. A bound optional value must round-trip, even when empty."""
    text = """def branch(p):
    if p == 9:
        pass
    else:
        y = None
    return (p, y)
def lookup(p):
    if p: y = {1: 7}.get(p)
    return y
def loop(p):
    for i in range(p):
        y, z = (None, i)
    return y
def repeat(p):
    while p > 0:
        y = None
        p -= 1
    return y
def shadow(p):
    if p: y = 1
    if p: return y
    for y in [7]: return y
    return 0
def before(p):
    if p: y = 1
    if p: return y
    for y in [y]: return y
    return 0
def names(p, true, none):
    if p: x = 3
    return x
def after(p):
    for x in range(p): pass
    return sum(x for i in range(3))
def pick(p):
    if p: y = 7
    return [0, 7].index(p and y)
def later(p):
    if p: y = 1
    for i in range(p):
        if i: return y
        y = None
    return y
def update(p):
    if p: y = 1
    if p > 1: y = None
    return y
def bindtext(p):
    for x in p: pass
    return {x: 1}.get(x)
def carry(p):
    i = 0
    while i < p:
        i += 1
        if i == 1:
            y = 7
            continue
        return -y
    return y
def empty(p):
    while p > 0:
        p -= 1
        if p == 0: return y
        y = None
    return y
def change(p):
    if p: y = [4]
    y.append(p)
    return y
def _given(a, b): return 42
"""
    calls = ["branch(8)", "branch(9)", "lookup(1)", "lookup(2)", "lookup(0)",
             "loop(2)", "loop(0)", "repeat(2)", "repeat(0)", "shadow(0)", "shadow(1)",
             "after(2)", "after(0)", "pick(1)", "pick(0)", "later(2)", "later(1)", "later(0)",
             "update(0)", "update(1)", "update(2)", "bindtext('a')", "bindtext('')",
             "carry(2)", "carry(1)", "carry(0)", "empty(2)", "empty(1)", "change(1)", "change(0)",
             "before(0)", "before(1)", "names(1, None, 4)", "names(0, None, 4)", "_given(1, 2)"]
    want = python(text, calls)
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        _, direct = free(d, text, calls)
        how, compiled = typed(d, text, calls)
        if how != "ran": raise AssertionError((how, compiled))
    for way, got in (("free", direct), ("typed", compiled)):
        rest = want
        for i, call in enumerate(calls):
            mark = f'"{MARK}{i}"\n'
            w, expected, rest = rest.partition(mark)
            g, there, got = got.partition(mark)
            absent = w.startswith("fails: UnboundLocalError:") or (
                call == "after(0)" and w.startswith("fails: NameError:") and "'x'" in w)
            error = r"the value is none" if way == "typed" else r"NameError: name '[xy]' is not defined"
            if not expected or not there or not (w == g or
                    absent and re.fullmatch(r"fails: line \d+: " + error + r"\n", g)):
                raise AssertionError((way, call, w, g))
        if got or rest: raise AssertionError((way, rest, got))
    print(f"{len(calls)} reads of conditional locals agree with Python in both modes")


def main():
    import argparse, subprocess as sp
    if sys.version_info < (3, 13): sys.exit("this asks Python 3.13 or newer, because the short form answers as these do: make pythons-check finds one")
    a = argparse.ArgumentParser(); a.add_argument("-n", type=int, default=300); a.add_argument("-s", default=None); a.add_argument("--only", type=int); a.add_argument("--free", action="store_true"); a.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 2)); a.add_argument("--show", type=int, default=5); a.add_argument("--reasons", type=int, default=0); a.add_argument("--cut", type=int, default=30); a.add_argument("--print", action="store_true")
    o = a.parse_args(); seed = o.s or sp.run(["git", "rev-parse", "--short=10", "HEAD^{tree}"], cwd=ROOT, capture_output=True, text=True).stdout.strip() or "0"
    which = [o.only] if o.only is not None else range(o.n); ways = ("free",) if o.free else ("free", "typed")
    if o.print:
        for i in which: p = Program(f"{seed}/{i}"); print(source(p.text, p.calls))
        return 0
    set_rendering()
    class_set_rendering()
    failure_rendering()
    list_index_failures()
    decode_and_bisect()
    empty_wide_ranges()
    json_quoting()
    sheet_spelling(not o.free and o.only is None)
    if not o.free and o.only is None: late_locals()
    count = collections.Counter(); bad = []; calls = 0
    with cf.ProcessPoolExecutor(o.jobs) as pool:
        for i, faults, became, n, small in pool.map(one, [(seed, i, ways, o.cut) for i in which]):
            calls += n; count.update(f"{w}: {b}" for w, b in became.items())
            if faults: bad.append((i, faults, small))
    for i, faults, small in bad[:o.show]:
        print(f"program {i} of {seed}:")
        for way, line, want, got in faults: print(f"  {way}, call {line + 1}:\n    Python {want[:300]}\n    short  {got[:600]}")
        if small: print("  made smaller:\n" + "".join(f"    {l}\n" for l in source(*small).rstrip("\n").split("\n")))
    ran = lambda w: count[f"{w}: ran"]; tried = lambda w: sum(v for k, v in count.items() if k.startswith(w + ": ") and "too long" not in k)
    if o.reasons:
        for k, v in count.most_common(o.reasons): print(f"  {v:5} {k}")
    print(f"{len(list(which))} programs of {seed} with {calls} calls: {ran('free')} of {tried('free')} ran without types and {ran('typed')} of {tried('typed')} with types; {len(bad)} answer something else than Python")
    return int(bool(bad))


if __name__ == "__main__": sys.exit(main())
