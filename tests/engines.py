#!/usr/bin/env python3
"""Random programs, run by everything that runs BAIFAI, against answers that are worked out here.

    python3 -B tests/engines.py [-n PROGRAMS] [-s SEED] [--only N] [--linux] [--jobs J] [--show]

Most programs have up to 20 functions over numbers, texts, bytes, lists, maps, tuples and sums: conditions, loops, folds, contracts, up to 14 parameters,
and numbers from the edges. One of seven puts single operators through all their edges, one acts on files, the clock, other programs and the network. This
file knows what every operator means and never asks BAIFAI for it, so a fault that all engines share is seen too.
- Both commands must give the same replies, and write a module back as source that has the same id. For one program in four they must also build the same
  bytes, say the same about it and about its holes, and make of a random edit what the changed source gives.
- One in four is written in the prefix form too, with records, pipes, names bound again and few brackets: the ids and the answers must stay the same.
- Both interpreters and the native code for this system must give the answers, and stop where they have to stop, with the right code.
- So must the JavaScript that `bindgen` writes, and for one program in eight its C and Go, wherever node, cc and go are there.
- Three of seven programs are for the prover. tests/judge.py judges each function that it accepts for every input, and it is tried with a few hundred inputs
  here. One that stops for an input, or whose promise fails, is a false proof. What the last command in Rust accepted must be accepted too; more is welcome.
- With --linux the programs are built on a Mac for Linux on x86-64, and run in one container without network. Nothing else is looked at then.
The same seed gives the same programs. Without one every committed state of the repository has programs of its own, and always the same ones, so each change
meets new programs. With --only N one of them is made again, and cut down to the smallest one that still fails.
A test harness, not part of the product.
"""
import argparse, collections, concurrent.futures as cf, itertools, json, os, pathlib, random, re, shutil, subprocess, sys, tempfile, threading, time

import gate

ROOT = pathlib.Path(__file__).resolve().parent.parent
FREE = ROOT / "target/cli/baifai"
# The last command written in Rust, built from the tag v2.2.0 outside this repository (`make cross`)
RUST = pathlib.Path(os.environ.get("CROSS_DIR") or pathlib.Path.home() / ".cache/baifai-cross/v2.2.0") / "target/release/baifai"
HERE = [ROOT / "target/linux/native", ROOT / "target/linux/native_linux.bf"] if sys.platform == "linux" else [ROOT / "target/dripstone/native", ROOT / "target/dripstone/native_rt.bf"]
AWAY = [ROOT / "target/cli/linux-x86_64/native_x86", ROOT / "target/cli/linux-x86_64/native_linux.bf"]   # makes programs for Linux on a Mac
MIN, MAX, WORD = -2**63, 2**63 - 1, 2**64 - 1
STEPS, LONG = 20000, 3000   # a call that takes more of either is left out
Inj = collections.namedtuple("Inj", "i v")


class Trap(Exception): pass
class Long(Exception): pass


# ---- what the operators mean ----
def wrap(x): x &= WORD; return x - 2**64 if x > MAX else x
def fit(x): return max(MIN, min(MAX, x))
def bit(b): return b & 63


def exact(x):
    if not MIN <= x <= MAX: raise Trap("E_OVERFLOW")
    return x


def div(a, b):
    if b == 0: raise Trap("E_DIV_ZERO")
    q = abs(a) // abs(b); return exact(q if (a < 0) == (b < 0) else -q)


def mod(a, b): return a - b * div(a, b)
def least(x, lo, hi): return lo if x < lo else hi if x > hi else x
def rank(v): return v.encode() if isinstance(v, str) else tuple(map(rank, v)) if isinstance(v, tuple) else 0 if v is None else v
def short(v):
    if len(v) > LONG: raise Long
    return v


def cut(v, a, b): return v[a:b] if 0 <= a <= b <= len(v) else None
def text(b):
    try: return Inj(1, b.decode())
    except UnicodeDecodeError: return Inj(0, None)


def part(s, a, b): v = cut(s.encode(), a, b); return Inj(0, None) if v is None or cut_in_two(s.encode(), a) or cut_in_two(s.encode(), b) else text(v)
def cut_in_two(b, i): return i < len(b) and b[i] & 0xC0 == 0x80
def maybe(v): return Inj(0, None) if v is None else Inj(1, v)
def put(m, k, v): return short(tuple(sorted([(a, b) for a, b in m if a != k] + [(k, v)], key=lambda p: rank(p[0]))))
def at(xs, i): return Inj(1, xs[i]) if 0 <= i < len(xs) else Inj(0, None)
def look(m, k): return next((Inj(1, v) for a, v in m if a == k), Inj(0, None))
def field(w, o, n): return (w & WORD) >> o & (1 << n) - 1
def scale(a, b, k): return fit(a * b >> k)


STRICT = {
    "+": lambda a, b: exact(a + b), "-": lambda a, b: exact(a - b), "*": lambda a, b: exact(a * b), "/": div, "%": mod, "neg": lambda a: exact(-a),
    "w+": lambda a, b: wrap(a + b), "w-": lambda a, b: wrap(a - b), "w*": lambda a, b: wrap(a * b),
    "sadd": lambda a, b: fit(a + b), "ssub": lambda a, b: fit(a - b), "smul": lambda a, b: fit(a * b),
    "band": lambda a, b: a & b, "bor": lambda a, b: a | b, "bxor": lambda a, b: a ^ b,
    "<<": lambda a, b: wrap(a << bit(b)), ">>": lambda a, b: a >> bit(b), ">>>": lambda a, b: wrap((a & WORD) >> bit(b)),
    "sdiv_or": lambda a, b, c: c if b == 0 or (a, b) == (MIN, -1) else div(a, b), "smod_or": lambda a, b, c: c if b == 0 or (a, b) == (MIN, -1) else mod(a, b),
    "clamp": least, "b2i": int, "sel": lambda c, a, b: a if c else b, "bits": field, "mul_shr": scale,
    "putbits": lambda w, o, n, v: wrap((w & WORD) & ~((1 << n) - 1 << o) | field(v, 0, n) << o),
    "<": lambda a, b: a < b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b, "==": lambda a, b: a == b, "!=": lambda a, b: a != b,
    "&": lambda a, b: a and b, "|": lambda a, b: a or b, "!": lambda a: not a,
    "i64_to_str": str, "str_concat": lambda a, b: short(a + b), "str_len": lambda a: len(a.encode()), "str_slice": part, "str_to_bytes": str.encode,
    "bytes_concat": lambda a, b: short(a + b), "bytes_len": len, "bytes_slice": lambda b, i, j: maybe(cut(b, i, j)), "byte_at": at, "bytes_to_str": text,
    "u8_list_to_bytes": lambda xs: bytes(x & 255 for x in xs),
    "tup": lambda *v: v, "list": lambda *v: v, "list_new": lambda: (), "list_len": len, "list_push": lambda xs, x: short(xs + (x,)), "list_get": at,
    "list_set": lambda xs, i, x: Inj(1, xs[:i] + (x,) + xs[i + 1:]) if 0 <= i < len(xs) else Inj(0, None),
    "map_new": lambda: (), "map_put": put, "map_del": lambda m, k: tuple(p for p in m if p[0] != k), "map_len": len, "map_get": look, "map_keys": lambda m: tuple(k for k, _ in m),
}


# ---- effects, and the world that they find ----
EFFECT = {"emit": "io.out", "fs_read": "fs.read", "clock_now": "clock", "rand_i64": "rand", "net_call": "net", "fs_write": "fs.write", "fs_rename": "fs.write", "fs_remove": "fs.write"}
ALL = list(dict.fromkeys(EFFECT.values()))
PATHS = ["a", "b", "log", "one", "2"]
ECHO, TOUCH = "@proc:/bin/echo\tone", "@proc:/usr/bin/touch\tmark"


class World:
    """Files, the answers of others, the clock and random numbers in their order, and what was printed. The same call finds the same world."""
    def __init__(self, f, args, others=("api", ECHO, TOUCH)):
        r = random.Random(f"{f.name} {args!r}"); some = lambda: r.choice((b"", b"x", b"0123", "\u00e9".encode(), b"\xff\x80", b"one\n")); self.out, self.marked = [], False
        self.files = {p: some() for p in r.sample(PATHS, r.randint(1, 3))}; self.replies = {k: v for k, v in (("api", some()), (ECHO, b"one\n"), (TOUCH, b"")) if k in others}
        self.clock, self.rand = ([r.choice(EDGES) for _ in range(r.randint(1, 5))] for _ in range(2))

    def do(self, op, v):
        if op == "emit": self.out.append(v[0]); return None
        if op == "net_call": self.marked |= v[0] == TOUCH and v[0] in self.replies; return Inj(1, self.replies[v[0]]) if v[0] in self.replies else Inj(0, "")
        if op in ("clock_now", "rand_i64"):
            if not (left := self.clock if op == "clock_now" else self.rand): raise Trap("E_CAPABILITY")
            return left.pop(0)
        if any(len(x.encode()) > 200 for x in v if isinstance(x, str)): raise Long   # a disk takes no such name
        a, b = v[0], v[1] if op == "fs_rename" else "-"
        if op == "fs_read": return maybe(self.files.get(a))
        if not a or not b: return Inj(0, "")
        if op == "fs_remove": return Inj(1, self.files.pop(a, None) is not None)
        if op == "fs_rename":
            if a not in self.files or b in self.files: return Inj(0, "") if a in self.files else Inj(1, False)
            self.files[b] = self.files.pop(a); return Inj(1, True)
        if a in self.files and not v[2]: return Inj(1, False)
        self.files[a] = v[1]; return Inj(1, True)

    def mocks(self):
        both_ = lambda d: " ".join(f"({lit('S', k)} {lit('Y', v)})" for k, v in d.items()); return f"mocks((fs {both_(self.files)}) (net {both_(self.replies)}) (clock {' '.join(map(str, self.clock))}) (rand {' '.join(map(str, self.rand))}))"


# ---- types and values, and how they are written ----
def ty(t):
    if isinstance(t, str): return {"Y": "Bytes"}.get(t, t)
    return f"[{ty(t[1])}]" if t[0] == "[" else f"{{{ty(t[1])} {ty(t[2])}}}" if t[0] == "{" else f"({t[0]} {' '.join(map(ty, t[1:]))})"


def lit(t, v):
    if t == "U": return "()"
    if t == "B": return "true" if v else "false"
    if t == "I":
        if not MIN <= v <= MAX: raise ValueError(f"generated integer literal outside i64: {v}")
        return str(v)
    if t == "S": return '"' + v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t") + '"'
    if t == "Y": return f'b"{v.hex()}"'
    if t[0] == "*": return f"(tup {' '.join(map(lit, t[1:], v))})"
    if t[0] == "+": return f"(inj {v.i} {ty(t)} {lit(t[1 + v.i], v.v)})"
    if t[0] == "[": return f"(list {ty(t[1])}{''.join(' ' + lit(t[1], x) for x in v)})" if v else f"(list_new {ty(t[1])})"
    out = f"(map_new {ty(t[1])} {ty(t[2])})"
    for k, x in v: out = f"(map_put {out} {lit(t[1], k)} {lit(t[2], x)})"
    return out


def shown(t, v):
    """The text that the program itself makes of a value, by the functions of `shower`."""
    if t in ("U", "B", "I"): return "u" if t == "U" else str(v) if t == "I" else "t" if v else "f"
    if t == "S": return f"{len(v.encode())}:{v}"
    if t == "Y": return "x" + "".join(f"{b}." for b in v)
    if t[0] == "*": return "(" + "".join(shown(a, x) + "," for a, x in zip(t[1:], v)) + ")"
    if t[0] == "+": return f"{v.i}<{shown(t[1 + v.i], v.v)}>"
    if t[0] == "[": return "[" + "".join(shown(t[1], x) + "," for x in v) + "]"
    return "{" + "".join(f"{shown(t[1], k)}={shown(t[2], x)}," for k, x in v) + "}"


def shower(t, made):
    """The name of the function that makes a text of a value of this type. `made` holds the ones there are."""
    if t in made: return made[t][0]
    made[t] = (name := f"s{len(made)}", ""); inner = [shower(x, made) for x in (t[1:] if not isinstance(t, str) else ())]
    add = lambda *parts: parts[0] if len(parts) == 1 else f"(str_concat {parts[0]} {add(*parts[1:])})"
    if isinstance(t, str): body = {"U": '"u"', "B": '(if $0 "t" "f")', "I": "(i64_to_str $0)", "S": add("(i64_to_str (str_len $0))", '":"', "$0"), "Y": f'(fold $0 "x" @{name}e)'}[t]
    elif t[0] == "*": body = add('"("', *(x for i, s in enumerate(inner) for x in (f"(@{s} (.{i} $0))", '","')), '")"')
    elif t[0] == "+": body = "(match $0 " + " ".join(f"((v) {add(chr(34) + str(i) + '<' + chr(34), f'(@{s} v)', chr(34) + '>' + chr(34))})" for i, s in enumerate(inner)) + ")"
    elif t[0] == "[": body = add(f'(fold $0 "[" @{name}e)', '"]"')
    else: body = add(f'(fold (map_keys $0) "{{" @{name}e $0)', '"}"')
    each = {"Y": f'fn {name}e(S I)->S:{add("$0", "(i64_to_str $1)", chr(34) + "." + chr(34))}\n'}.get(t, "")
    if t[0] == "[": each = f'fn {name}e(S {ty(t[1])})->S:{add("$0", f"(@{inner[0]} $1)", chr(34) + "," + chr(34))}\n'
    if t[0] == "{": each = f'fn {name}e(S {ty(t[1])} {ty(t)})->S:{add("$0", f"(@{inner[0]} $1)", chr(34) + "=" + chr(34), f"""(match (map_get $2 $1) ((_) "?") ((v) (@{inner[1]} v)))""", chr(34) + "," + chr(34))}\n'
    made[t] = (name, f"{each}fn {name}({ty(t)})->S:{body}\n"); return name


# ---- expressions ----
class Node:
    """One expression: what it is, its type, the parts, and what else belongs to it (a name, a value, a function, the head it is written with)."""
    __slots__ = "op", "t", "k", "a"
    def __init__(self, op, t, k=(), a=None): self.op, self.t, self.k, self.a = op, t, list(k), a


class Fn:
    def __init__(self, name, params, ret): self.name, self.params, self.ret, self.body, self.pre, self.post, self.dec, self.top, self.eff = name, params, ret, None, None, None, None, None, frozenset()


LOOPS = ("fold", "foldi", "scan", "map", "filter", "tabulate")


def heads(n): words = [[lit(n.k[0].t, v) for v in values] for values in n.a]; return [*(w[0] if len(w) == 1 else f"({' '.join(w)})" for w in words), "_"]


def write(n):
    op, k, a = n.op, [write(x) for x in n.k], n.a
    if op == "var": return a
    if op == "const": return lit(n.t, a)
    if op == "let": return f"(let (({a} {k[0]})) {k[1]})"
    if op == "match": return f"(match {k[0]} {' '.join(f'(({v}) {x})' for v, x in zip(a, k[1:]))})"
    if op == "case": return f"(case {k[0]} {' '.join(f'({w} {x})' for w, x in zip(heads(n), k[1:]))})"
    if op == "upd": return f"(let ((u {k[0]}) {' '.join(f'(u{i} {x})' for i, x in zip(a, k[1:]))}) (tup {' '.join(f'u{i}' if i in a else f'(.{i} u)' for i in range(len(n.t) - 1))}))"
    if op == "call": return f"(@{' '.join([a.name, *k])})"
    if op in LOOPS: first = 1 + (op in ("fold", "foldi", "scan")); return f"({' '.join([op, *k[:first], '@' + a.name, *k[first:]])})"
    return f"({' '.join([a or op, *k])})"


class Run:
    """Works out calls, and counts the steps."""
    def __init__(self, world=None): self.steps, self.world, self.deep = 0, world, 0

    def call(self, f, args, last=None):
        """What the function gives for these arguments. `last` is the measure of the round before, if it calls itself."""
        self.steps += 5
        if self.steps > STEPS: raise Long
        e = {f"${i}": v for i, v in enumerate(args)}; e["@"] = f
        if f.pre and not self.ev(f.pre, e): raise Trap("E_PRECONDITION")
        if f.dec:
            e["~"] = left = self.ev(f.dec, e)
            if last is not None and (left < 0 or left >= last): raise Trap("E_DEC_NEGATIVE" if left < 0 else "E_DEC_NOT_DECREASING")
        self.deep += 1
        if self.deep > 900: raise Long   # both interpreters stop at 1,000 calls inside one another
        value = self.ev(f.body, e); self.deep -= 1
        if f.post:
            e["$ret"] = value
            if not self.ev(f.post, e): raise Trap("E_POSTCONDITION")
        return value

    def ev(self, n, e):
        self.steps += 1; op, k = n.op, n.k
        if op == "var": return e[n.a]
        if op == "const": return n.a
        if op == "if": return self.ev(k[1] if self.ev(k[0], e) else k[2], e)
        if op == "let": e[n.a] = self.ev(k[0], e); return self.ev(k[1], e)
        if op == "part": return self.ev(k[0], e)[int(n.a[1:])]
        if op == "inj": return Inj(int(n.a.split()[1]), self.ev(k[0], e))
        if op == "match":
            v = self.ev(k[0], e)
            if n.a[v.i] != "_": e[n.a[v.i]] = v.v
            return self.ev(k[1 + v.i], e)
        if op == "case":
            v = self.ev(k[0], e); return self.ev(k[1 + next((i for i, vs in enumerate(n.a) if v in vs), len(n.a))], e)
        if op == "get_or":
            xs, i = self.ev(k[0], e), self.ev(k[1], e); found = look(xs, i) if k[0].t[0] == "{" else at(xs, i); return found.v if found.i else self.ev(k[2], e)
        v = [self.ev(x, e) for x in k]
        if op == "upd": new = dict(zip(n.a, v[1:])); return tuple(new.get(i, x) for i, x in enumerate(v[0]))
        if op == "call": return self.call(n.a, v, e["~"] if n.a is e["@"] else None)
        if op == "range": return tuple(wrap(v[0] + i) for i in range(min(max(v[1], 0), LONG)))
        if op in LOOPS: return self.loop(op, n.a, v)
        if op in EFFECT: return self.world.do(op, v)
        return STRICT[op](*v)

    def loop(self, op, f, v):
        if op == "tabulate": return tuple(self.call(f, (i, *v[1:])) for i in range(max(v[0], 0)))
        if op == "map": return tuple(self.call(f, (x, *v[1:])) for x in v[0])
        if op == "filter": return tuple(x for x in v[0] if self.call(f, (x, *v[1:])))
        acc, kept = v[1], []
        for i, x in enumerate(v[0]): acc = self.call(f, (acc, i, x, *v[2:]) if op == "foldi" else (acc, x, *v[2:])); kept.append(acc)
        return tuple(kept) if op == "scan" else acc


# ---- the programs ----
EDGES = [0, 1, -1, 2, 3, -3, 5, 7, 8, 10, 31, 32, 63, 64, 65, 100, 127, 128, 255, 256, 1000, 4095, 4096, 65535, 65536, 2**31 - 1, 2**31, -2**31, -2**31 - 1, 2**32 - 1, 2**32, 2**32 + 1,
         3 * 2**31, 5 * 2**33, -3 * 2**32, 10**12, 2**53, 2**62 - 1, 2**62, 2**62 + 1, -2**62, MAX, MAX - 1, MIN, MIN + 1, 0x0123456789abcdef, 0x5555555555555555, -0x5555555555555556]
TEXTS = ["", "a", "b", "ab", "abc", "0", "-1", "é", "日本", "🙂", "aé日🙂", 'q"\\\n', "one", "two", "three", "a longer text of forty-two bytes, or so...."]
TWO = ("+", "-", "*", "/", "%", "w+", "w-", "w*", "band", "bor", "bxor", "<<", ">>", ">>>", "sadd", "ssub", "smul")
KEYS = ("I", "S", "I", "S", "Y", "B")


class Make:
    """One random program: `fns` in the order in which they were made, so that each calls only earlier ones and itself."""
    byte_lists = frozenset()  # local names on the way to a byte conversion, unique within a program
    loops, pure = .3, False   # `pure`: what is written now must have no effect
    def __init__(self, seed):
        self.r, self.fns, self.names, self.left, self.style = random.Random(seed), [], 0, 0, "any"
        for _ in range(self.r.randint(2, 6)): self.function()
        for _ in range(self.r.randint(1, 3)): self.pieces()
        many = [self.r.randint(3, 6) for _ in self.fns]; spun = [self.spin() for _ in range(self.r.randint(6, 12))]; self.fns += spun
        self.calls = [(f, tuple(self.count() if f.top and not i else self.value(t) for i, t in enumerate(f.params))) for f, n in zip(self.fns, many + [2] * len(spun)) for _ in range(n)]

    def some(self, *pairs): return self.r.choices([p[0] for p in pairs], [p[1] for p in pairs])[0]
    def new(self): self.names += 1; return f"v{self.names}"
    def count(self): return self.r.choice((0, 1, 2, 3, 5, 9, 14, -1))

    def type(self, d=2):
        if self.style == "words": return self.some(("I", 9), ("B", 1), (("*", "I", "I"), 1))
        kind = self.some(("I", 10), ("B", 2), ("S", 4), ("Y", 2), ("*", 2), ("+", 2), ("[", 3), ("{", 2), ("U", .2)) if d else self.some(("I", 5), ("S", 2), ("B", 1))
        if kind in ("*", "+"): return (kind, *(self.type(d - 1) for _ in range(self.r.choice((2, 2, 3)))))
        return ("[", self.type(d - 1)) if kind == "[" else ("{", self.r.choice(KEYS), self.type(d - 1)) if kind == "{" else kind

    def number(self):
        r = self.r; way = r.random()
        if way < .6: return r.choice(EDGES)
        if way < .8: return r.randint(-20, 300)
        return wrap(r.getrandbits(64)) if way < .9 else wrap(r.randint(-9, 9) << r.randint(0, 63))

    def value(self, t, d=3):
        r, many = self.r, range(self.r.choice((0, 1, 1, 2, 3, 5)) if d else 0)
        if t == "I": return self.number()
        if t in ("U", "B"): return None if t == "U" else r.random() < .5
        if t == "S": return r.choice(TEXTS)
        if t == "Y": return r.choice((b"", b"\0", b"a", b"\xff\x80", "é".encode(), b"0123456789", bytes(r.getrandbits(8) for _ in many)))
        if t[0] == "*": return tuple(self.value(x, d) for x in t[1:])
        if t[0] == "+": i = r.randrange(len(t) - 1); return Inj(i, self.value(t[1 + i], d))
        if t[0] == "[": return tuple(self.value(t[1], d - 1) for _ in many)
        m = ()
        for _ in many: m = put(m, self.value(t[1], 0), self.value(t[2], d - 1))
        return m

    # ---- functions ----
    def function(self, ret=None, params=None, size=None, loop=None):
        """A new function, with everything it calls made before it is listed itself."""
        r, before = self.r, (self.left, self.style); self.style = r.choice(("words", "any", "any")) if params is None else self.style
        ret = ret or self.type(); loop = r.random() < self.loops if loop is None else loop
        if params is None: params = [self.type() for _ in range(r.choice((1, 2, 2, 3, 3, 4, 5, 6, 8, 9, 10, 11, 12, 14)))]
        if loop: params = ["I", *params]
        f = Fn("", params, ret); f.top = loop; f.dec = Node("clamp", "I", [Node("var", "I", a="$0"), Node("const", "I", a=0), Node("const", "I", a=MAX)]) if loop else None; scope = [(f"${i}", t) for i, t in enumerate(params)]; self.left = size or r.choice((8, 20, 40, 70))
        if loop:
            base = self.expr(ret, 2, scope); again = lambda: Node("call", ret, [Node("-", "I", [Node("var", "I", a="$0"), Node("const", "I", a=1)]), *(self.expr(t, 2, scope) for t in params[1:])], f)
            way = r.random(); rest = again() if way < .5 else Node("if", ret, [self.expr("B", 2, scope), again(), again()]) if way < .8 else None
            if not rest: v = self.new(); rest = Node("let", ret, [again(), self.expr(ret, 2, [*scope, (v, ret), (v, ret)])], v)
            f.body = Node("if", ret, [Node("<=", "B", [Node("var", "I", a="$0"), Node("const", "I", a=0)]), base, rest])
        else: f.body = self.expr(ret, r.choice((2, 3, 4, 5, 6)), scope)
        self.left = 6; own, self.pure = self.pure, True
        if r.random() < .08: f.pre = self.expr("B", 2, scope)
        if r.random() < .08: f.post = self.expr("B", 2, [*scope, ("$ret", ret), ("$ret", ret)])
        self.pure = own; self.left, self.style = before; return self.keep(f)

    def keep(self, f): f.name = f"f{len(self.fns)}"; f.eff = frozenset(effects(f.body, f)); self.fns.append(f); return f

    def spin(self):
        """A loop that calls nothing else and works out its arguments for the next round from each other, few of them or all: every register has its turn."""
        r = self.r; mixed = r.choice((0, 0, 1)); params = ["I", *(self.some(("I", 12), (("*", "I", "I"), 1.5 * mixed), ("B", mixed), ("Y", .5 * mixed), (("[", "I"), .5 * mixed)) for _ in range(r.choice((1, 2, 2, 3, 4, *range(5, 14)))))]; words = [(f"${i}", t) for i, t in enumerate(params)][1:]
        busy, own = r.choice((.15, .5, 1)), r.choice((.3, .6, .9))
        def word(d, me=None):
            """A number: this parameter itself, another one, a part of one, a written one, or an operation on two."""
            pairs = [Node("part", "I", [Node("var", t, a=v)], f".{r.randrange(2)}") for v, t in words if t[0] == "*"]; way = r.random()
            if me and r.random() < own: return var(me)
            if pairs and way < .15: return r.choice(pairs)
            if way < .25: return num(self.number())
            return do(r.choice(("w+", "w-", "w-", "w*", "band", "bor", "bxor", "<<", ">>", ">>>", "ssub", "sadd", "+", "-")), word(d - 1, me), word(d - 1, me)) if d and way < .7 else self.leaf("I", words)
        def other(me, t):
            """What this parameter is in the next round."""
            if r.random() > busy: return Node("var", t, a=me)
            if t == "I": a, b = word(0, me), word(r.choice((0, 0, 1))); return do(r.choice(("w-", "w-", "-", "w+", "bxor", "w*", "ssub", "sadd", "<<", ">>", ">>>", "band", "bor", "+")), *((a, b) if r.random() < .5 else (b, a)))
            if t == "B": return do(r.choice(("<", ">=", "==")), word(0), word(0)) if r.random() < .5 else self.leaf(t, words)
            return Node("tup", t, [word(1), word(0)]) if t[0] == "*" and r.random() < .3 else self.leaf(t, words)
        f = Fn(f"f{len(self.fns) + self.names}s", params, "I"); self.names += 1; f.top = True; f.dec = Node("clamp", "I", [var("$0"), num(0), num(MAX)])
        again = lambda: Node("call", "I", [do("-", var("$0"), num(1)), *(other(f"${i}", t) for i, t in enumerate(params) if i)], f); way = r.random()
        if way < .4: turn = again()
        elif way < .6: turn = Node("if", "I", [do(r.choice(("<", "<=", "==", "!=")), word(1), word(0)), again(), again()])
        else:   # a value that has to outlive a branch
            v = self.new(); first = word(2); words += [(v, "I")] * r.choice((1, 3)); turn = Node("let", "I", [first, Node("if", "I", [do(r.choice((">", "<=")), var(v), word(0)), again(), again()])], v); words = [w for w in words if w[0] != v]
        end = num(0)
        for v, t in words: end = do("w+", do("w*", end, num(31)), var(v) if t == "I" else Node("part", "I", [Node("var", t, a=v)], ".1") if t[0] == "*" else Node({"B": "b2i", "Y": "bytes_len"}.get(t, "list_len"), "I", [Node("var", t, a=v)]))
        f.body = Node("if", "I", [do("<=", var("$0"), num(0)), end, turn]); return f

    def pieces(self):
        """Replaces parts of a tuple and reads them, step by step."""
        r = self.r; t = ("*", *(self.some(("I", 7), ("S", 1), ("B", 1), (("*", "I", "I"), 1)) for _ in range(r.randint(2, 5)))); params = [t, "I", r.choice((t, "I"))]; scope = [(f"${i}", x) for i, x in enumerate(params)]; self.left = 40
        def changed(d):
            """The tuple, with new values in some places and in any order."""
            on = changed(d - 1) if d and r.random() < .3 else var(r.choice([v for v, x in scope if x == t])); on.t = t; places = r.sample(range(len(t) - 1), r.randint(1, len(t) - 1))
            return Node("upd", t, [on, *(self.new_part(t[1 + i], 1, scope) for i in places)], places)
        steps = []
        for _ in range(r.randint(1, 4)): v = self.new(); steps.append((v, changed(2))); scope.append((v, t))
        ret = r.choice((t, "I")); f = Fn("", params, ret); f.body = changed(2) if ret == t else self.expr("I", 2, scope)
        for v, e in reversed(steps): f.body = Node("let", ret, [e, f.body], v)
        return self.keep(f)

    def step(self, ret, params):
        """A function for a loop over a list: one that fits, or a new one. What it needs besides comes as further arguments."""
        found = [f for f in self.fns if f.ret == ret and f.params[:len(params)] == params and not f.top and not f.eff]
        if found and self.r.random() < .4: return self.r.choice(found)
        before, self.pure = self.pure, True; f = self.function(ret, [*params, *(self.type(1) for _ in range(self.r.choice((0, 0, 1, 2))))], self.r.choice((5, 10)), False); self.pure = before; return f

    # ---- expressions ----
    def leaf(self, t, scope):
        found = [v for v, x in scope if x == t]
        return Node("var", t, a=self.r.choice(found)) if found and self.r.random() < .8 else Node("const", t, a=self.value(t))

    def expr(self, t, d, scope):
        self.left -= 1
        if d <= 0 or self.left <= 0 or self.r.random() < .1: return self.leaf(t, scope)
        kind = t if isinstance(t, str) else t[0]; ways = [(self.own, 6 if kind in "IBSY" else 4), (self.choice, 2), (self.let, 2.5), (self.open, 1.5), (self.pick, 1.5), (self.call, 1.5), (self.loop, 1)]
        if self.style == "words": ways = ways[:3] + [(self.pick, 1), (self.call, .3)]
        return self.some(*ways)(t, d - 1, scope)

    def let(self, t, d, scope):
        v, x = self.new(), self.type()
        value = self.expr(x, d, scope)
        body = self.expr(t, d + 1, [*scope, (v, x), (v, x)])
        if x == ("[", "I") and v in self.byte_lists: self.low(value)
        return Node("let", t, [value, body], v)

    def choice(self, t, d, scope):
        way = self.r.random()
        if way < .6: return Node("if", t, [self.expr("B", d, scope), self.expr(t, d, scope), self.expr(t, d, scope)])
        if way < .7: return Node("sel", t, [self.expr("B", d, scope), self.expr(t, d, scope), self.expr(t, d, scope)])
        on = self.r.choice("IIS"); values = list(dict.fromkeys(self.value(on) for _ in range(self.r.randint(1, 5)))); arms = []
        while values: n = self.r.choice((1, 1, 2)); arms.append(values[:n]); values = values[n:]
        return Node("case", t, [self.expr(on, d, scope), *(self.expr(t, d, scope) for _ in range(len(arms) + 1))], arms)

    def open(self, t, d, scope):
        """Takes a sum apart: one that is there, or one that an operator gives."""
        found = [(v, x) for v, x in scope if x[0] == "+"]
        if found and self.r.random() < .5: v, x = self.r.choice(found); on = Node("var", x, a=v)
        else: x = self.r.choice([("+", "U", "I"), ("+", "U", "S"), ("+", "U", "Y"), ("+", "U", self.type(1)), self.type(1)]); on = self.expr(x, d, scope) if x[0] == "+" else self.expr(x := ("+", "U", x), d, scope)
        names = [self.new() if y != "U" and self.r.random() < .8 else "_" for y in x[1:]]
        return Node("match", t, [on, *(self.expr(t, d, [*scope, (v, y), (v, y)] if v != "_" else scope) for v, y in zip(names, x[1:]))], names)

    def pick(self, t, d, scope):
        """A part of a tuple, or an element of a list or a map."""
        found = [Node("part", t, [Node("var", x, a=v)], f".{i}") for v, x in scope if x[0] == "*" for i, y in enumerate(x[1:]) if y == t]
        if found and self.r.random() < .6: return self.r.choice(found)
        if self.style == "words" or self.r.random() < .3:
            whole = [t, *(self.type(0) for _ in range(self.r.choice((1, 2))))]; self.r.shuffle(whole); return Node("part", t, [self.expr(("*", *whole), d, scope)], f".{whole.index(t)}")
        if self.r.random() < .6: return Node("get_or", t, [self.expr(("[", t), d, scope), self.small(d, scope), self.expr(t, d, scope)])
        k = self.r.choice(KEYS); return Node("get_or", t, [self.expr(("{", k, t), d, scope), self.expr(k, d, scope), self.expr(t, d, scope)])

    def small(self, d, scope, low=-3):
        """A small number: a place, or how many. A written one is never negative, since that would be refused."""
        if self.r.random() < .5: return num(self.r.randint(0, 5))
        n = do("band", self.expr("I", d, scope), num(self.r.choice((3, 7)))); return n if low == 0 or self.r.random() < .8 else do("+", n, num(low))

    def low(self, n):
        """Numbers for bytes: a written one above 255 is refused, of a computed one the low 8 bits count."""
        for i, k in enumerate(n.k):
            if k.t == "I" and n.op in ("list", "list_push"):
                if k.op == "const": k.a &= 255
                # The parser follows a local name to a written integer. Keep the
                # complete value for its other uses, including the initial fold.
                elif k.op == "let" or (k.op == "var" and k.a.startswith("v")): n.k[i] = do("w+", k, num(0))
            if k.t == n.t: self.low(k)
        if n.op == "const": n.a = tuple(x & 255 for x in n.a)
        if n.op == "var" and n.a.startswith("v"): self.byte_lists |= {n.a}
        return n

    def ends(self, d, scope):
        """From where to where: an end that is written before the start is refused."""
        a, b = self.small(d, scope), self.small(d, scope); return (b, a) if a.op == b.op == "const" and a.a > b.a else (a, b)

    def call(self, t, d, scope):
        found = [f for f in self.fns if f.ret == t and not (self.pure and f.eff)]
        if not found or len(self.fns) < 14 and self.r.random() < .3: f = self.function(t, size=self.r.choice((5, 10, 20)))
        else: f = self.r.choice(found)
        return Node("call", t, [self.small(d, scope) if f.top and not i else self.expr(x, d, scope) for i, x in enumerate(f.params)], f)

    def items(self, x, d, scope):
        """A list with elements of this type, or bytes."""
        if x == "I" and self.r.random() < .6: return self.expr("Y", d, scope) if self.r.random() < .3 else Node("range", ("[", "I"), [self.expr("I", d, scope), self.small(d, scope, 0)])
        return self.expr(("[", x), d, scope)

    def loop(self, t, d, scope):
        if len(self.fns) > 14: return self.own(t, d, scope)
        x = self.type(1); more = lambda f, n: [self.expr(y, d, scope) for y in f.params[n:]]
        if t[0] == "[" and self.r.random() < .6:
            way = self.r.choice(("map", "filter", "scan", "tabulate"))
            if way == "map": f = self.step(t[1], [x]); return Node("map", t, [self.items(x, d, scope), *more(f, 1)], f)
            if way == "filter": f = self.step("B", [t[1]]); return Node("filter", t, [self.items(t[1], d, scope), *more(f, 1)], f)
            if way == "scan": f = self.step(t[1], [t[1], x]); return Node("scan", t, [self.items(x, d, scope), self.expr(t[1], d, scope), *more(f, 2)], f)
            f = self.step(t[1], ["I"]); return Node("tabulate", t, [self.small(d, scope, 0), *more(f, 1)], f)
        f = self.step(t, [t, x]); return Node("fold", t, [self.items(x, d, scope), self.expr(t, d, scope), *more(f, 2)], f)

    def new_part(self, t, d, scope):
        """A new value for a part of a tuple: often one that stops, so that it shows which of them comes first."""
        if t != "I" or self.r.random() < .5: return self.expr(t, d, scope)
        return Node(*self.r.choice((("+", "I", [num(MAX), num(self.r.randint(0, 3))]), ("/", "I", [self.leaf("I", scope), num(self.r.randint(0, 1))] if self.r.random() < .5 else [num(7), self.leaf("I", scope)]), ("neg", "I", [self.leaf("I", scope)]))))

    def own(self, t, d, scope):
        """An operator that gives just this type."""
        r, E = self.r, lambda x: self.expr(x, d, scope); op = lambda name, *kids, head=None: Node(name, t, kids, head); number = lambda v: Node("const", "I", a=v)
        if t == "U": return self.leaf(t, scope)
        if t == "I":
            way = self.some(("two", 12), ("one", 1), ("three", 2), ("len", 0 if self.style == "words" else 1.5), ("bits", 1.5))
            if way == "two": a, b = E("I"), number(self.number()) if r.random() < .35 else E("I"); name = r.choice(TWO); return op(name, *((a, b) if r.random() < .8 else (b, a)))
            if way == "one": return op("neg", E("I")) if r.random() < .5 else op("b2i", E("B"))
            if way == "three":
                if r.random() < .5: return op(r.choice(("sdiv_or", "smod_or")), E("I"), E("I"), E("I"))
                lo, hi = sorted((self.number(), self.number())); return op("clamp", E("I"), number(lo), number(hi))
            if way == "len": return r.choice((lambda: op("str_len", E("S")), lambda: op("bytes_len", E("Y")), lambda: op("list_len", E(("[", self.type(1)))), lambda: op("map_len", E(("{", r.choice(KEYS), self.type(1))))))()
            if r.random() < .3: return op("mul_shr", E("I"), E("I"), number(r.randint(1, 30)))
            low = r.randint(0, 62); wide = r.randint(1, 63 - low); old = E("I")
            if r.random() < .5: return op("bits", old, number(low), number(wide))
            new = E("I")
            if new.op == "const": new.a &= (1 << wide) - 1   # a written number that doesn't fit is refused, also behind a `let`
            elif new.op == "let": new = op("band", new, number((1 << wide) - 1))
            elif new.op == "var" and new.a.startswith("v"): new = op("w+", new, number(0))   # and behind a name; of a computed one the low bits count
            return op("putbits", old, number(low), number(wide), new)
        if t == "B":
            way = r.random()
            if way < .6: return op(r.choice(("<", "<=", ">", ">=", "==", "!=")), E("I"), number(self.number()) if r.random() < .3 else E("I"))
            if way < .75: x = self.type(); return op(r.choice(("==", "!=")), E(x), E(x))
            return op(r.choice("&|"), E("B"), E("B")) if way < .92 else op("!", E("B"))
        if t == "S": return op("str_concat", E("S"), E("S")) if r.random() < .65 else op("i64_to_str", E("I"))
        if t == "Y": return r.choice((lambda: op("bytes_concat", E("Y"), E("Y")), lambda: op("str_to_bytes", E("S")), lambda: op("u8_list_to_bytes", self.low(E(("[", "I"))))))()
        if t[0] == "*":
            if r.random() < .6: return op("tup", *map(E, t[1:]))
            places = r.sample(range(len(t) - 1), r.randint(1, len(t) - 1)); return Node("upd", t, [E(t), *(self.new_part(t[1 + i], d, scope) for i in places)], places)
        if t[0] == "[":
            if t[1] in KEYS and r.random() < .15: return op("map_keys", E(("{", t[1], self.type(1))))
            return op("list_push", E(t), E(t[1])) if r.random() < .6 else op("list", *(E(t[1]) for _ in range(r.randint(1, 4))), head=f"list {ty(t[1])}")
        if t[0] == "{": return op("map_put", E(t), E(t[1]), E(t[2])) if r.random() < .75 else op("map_del", E(t), E(t[1])) if r.random() < .8 else op("map_new", head=f"map_new {ty(t[1])} {ty(t[2])}")
        ways = [lambda i=i: op("inj", E(t[1 + i]), head=f"inj {i} {ty(t)}") for i in range(len(t) - 1)]
        if t[1:2] == ("U",) and len(t) == 3:
            x = t[2]; ways += [lambda: op("list_get", E(("[", x)), self.small(d, scope)), lambda: op("map_get", E(("{", "I", x)), E("I")), lambda: op("map_get", E(("{", "S", x)), E("S"))]
            if x == "S": ways += [lambda: op("str_slice", E("S"), *self.ends(d, scope)), lambda: op("bytes_to_str", E("Y"))] * 2
            if x == "Y": ways += [lambda: op("bytes_slice", E("Y"), *self.ends(d, scope))] * 3
            if x == "I": ways += [lambda: op("byte_at", E("Y"), self.small(d, scope))] * 3
            if x[0] == "[": ways += [lambda: op("list_set", E(x), self.small(d, scope), E(x[1]))] * 4
        return r.choice(ways)()


class Acts(Make):
    """Programs that act: on files, the clock, random numbers, other programs and the output."""
    loops = .15
    def __init__(self, seed):
        self.r, self.fns, self.names, self.left, self.style = random.Random(seed), [], 0, 0, "any"
        for _ in range(2): self.pieces()
        while sum(bool(f.eff) for f in self.fns) < 7: self.function(params=[self.type(1) for _ in range(self.r.choice((1, 1, 2, 3)))], size=self.r.choice((8, 12, 20)))
        self.calls = list(dict.fromkeys((f, tuple(self.count() if f.top and not i else self.value(t) for i, t in enumerate(f.params))) for f in self.fns if f.eff for _ in range(3)))

    def type(self, d=2): return self.some(("I", 6), ("B", 2), ("Y", 4), ("S", 2), (("+", "U", "Y"), 3), (("*", "I", "Y"), 1), (("*", "I", "Y", "I", "B"), 1.5), (("[", "I"), .5))
    def number(self): return self.r.choice((0, 1, 2, 3, 7, 10, 64, 255, -1, self.r.choice(EDGES)))
    def value(self, t, d=3): return self.r.choice(PATHS) if t == "S" else super().value(t, d)
    def function(self, *a, **k):
        f = super().function(*a, **k)
        if self.r.random() < .7: f.pre = f.post = None
        return f

    def new_part(self, t, d, scope):
        """A new value for a part of a tuple: one that prints, so that it shows which of them comes first."""
        return super().new_part(t, d, scope) if self.pure or self.r.random() < .2 else Node("let", t, [Node("emit", "U", [Node("const", "S", a=self.r.choice(TEXTS))]), super().new_part(t, d, scope)], "_")

    def own(self, t, d, scope):
        r, E = self.r, lambda x: self.expr(x, d, scope)
        if self.pure or t not in ("I", "B", "Y", ("+", "U", "Y")) or r.random() < .2: return super().own(t, d, scope)
        path = lambda: Node("const", "S", a=r.choice(PATHS)) if r.random() < .7 else E("S"); act = lambda name, ret, *kids: Node(name, ret, kids)
        def found(on, gives):   # what it gives, or something else after an error, whose text is no part of the language
            v = self.new(); return Node("match", t, [on, self.leaf(t, scope), gives(Node("var", on.t[2], a=v))], ["_", v])
        change = r.choice((lambda: act("fs_write", ("+", "S", "B"), path(), E("Y"), E("B")), lambda: act("fs_rename", ("+", "S", "B"), path(), path()), lambda: act("fs_remove", ("+", "S", "B"), path())))
        ask = lambda: act("net_call", ("+", "S", "Y"), Node("const", "S", a=r.choice(("api", "none", ECHO, TOUCH))), E("Y")); read = lambda: act("fs_read", ("+", "U", "Y"), path())
        if t == "B": return found(change(), lambda v: v)
        if t == "Y": return found(r.choice((ask, read))(), lambda v: v)
        if t != "I": return read()
        return r.choice((lambda: found(change(), lambda v: Node("b2i", "I", [v])), lambda: Node(r.choice(("clock_now", "rand_i64")), "I"), lambda: found(ask(), lambda v: Node("bytes_len", "I", [v])), lambda: Node("let", "I", [act("emit", "U", E("S")), E("I")], "_")))()


def effects(n, f, called=True):
    """The effects of an expression in f: its own ones, and those of what it calls if `called`."""
    todo, out = [n], set()
    while todo:
        n = todo.pop(); todo += n.k
        if n.op in EFFECT: out.add(EFFECT[n.op])
        elif called and n.op == "call" and n.a is not f: out |= n.a.eff
    return out


def num(v): return Node("const", "I", a=v)
def var(name): return Node("var", "I", a=name)
def do(name, *kids): return Node(name, "B" if name in ("<", "<=", ">", ">=", "==", "!=", "&", "|", "!") else "I", kids)


class Edge(Make):
    """Small functions for the provers: each has a limit that is just kept, or just not, and they lean on each other's promises."""
    loops = 0
    def __init__(self, seed):
        self.r, self.fns, self.names, self.left, self.style, self.kept = random.Random(seed), [], 0, 0, "any", []
        for _ in range(2): self.function(self.r.choice(("I", "I", "B")), [self.type(1) for _ in range(self.r.choice((1, 1, 2)))], 8, False)
        for _ in range(self.r.randint(4, 7)): self.r.choice((self.plain, self.plain, self.asks, self.promises, self.twins, self.folds, self.turns, self.turns))()
        self.calls = [(f, tuple(self.number() if t == "I" and self.r.random() < .5 else self.value(t) for t in f.params)) for f in self.fns for _ in range(4)]

    def add(self, params, body, pre=None, post=None, dec=None):
        f = Fn("", params, body.t); f.body, f.pre, f.post, f.dec = body, pre, post, dec; return self.keep(f)

    def bounded(self, scope, d=2):
        """An expression, and the least and the largest value that it can have."""
        r, x = self.r, self.leaf("I", scope)
        if d and r.random() < .4:
            (a, lo, hi), (b, low, high) = self.bounded(scope, d - 1), self.bounded(scope, d - 1); name = r.choice("+-*")
            ends = sorted({"+": (lo + low, hi + high), "-": (lo - high, hi - low), "*": (lo * low, lo * high, hi * low, hi * high)}[name])
            return (do(name, a, b), ends[0], ends[-1]) if MIN <= ends[0] and ends[-1] <= MAX else (a, lo, hi)
        if self.kept and r.random() < .3: f, lo, hi = r.choice(self.kept); return Node("call", "I", [self.leaf(t, scope) for t in f.params], f), lo, hi
        way, k = r.choice(("clamp", "clamp", "band", "%", "bits", "b2i", "byte", ">>", ">>>", "const", "least", "most")), r.randint(1, 62)
        if way == "clamp": lo, hi = sorted((self.number(), self.number())); return do(way, x, num(lo), num(hi)), lo, hi
        if way == "band": m = r.choice((1, 7, 255, 65535, (1 << k) - 1, k)); return do(way, x, num(m)), 0, m
        if way == "%": m = r.choice((2, 3, 10, 1000, 1 << k)); return do(way, x, num(m)), 1 - m, m - 1
        if way == "bits": low = r.randint(0, 63 - k); return do(way, x, num(low), num(k)), 0, (1 << k) - 1
        if way == "b2i": return do(way, self.expr("B", 1, scope)), 0, 1
        if way == "byte": v = self.new(); return Node("match", "I", [Node("byte_at", ("+", "U", "I"), [self.leaf("Y", scope), num(3) if x.op == "const" else x]), num(0), var(v)], ["_", v]), 0, 255
        if way == ">>": return do(way, x, num(k)), -(1 << 63 - k), (1 << 63 - k) - 1
        if way == ">>>": return do(way, x, num(k)), 0, (1 << 64 - k) - 1
        c = self.number()
        if way == "const": return num(c), c, c
        least_ = way == "least"; return Node("if", "I", [do(r.choice(("<", "<=") if least_ else (">", ">=")), x, num(c)), num(c), x]), *((c, MAX) if least_ else (MIN, c))

    def near(self, n, lo, hi, scope):
        """An operation on something between `lo` and `hi` that goes wrong for one value too many, or just doesn't."""
        r, off, way = self.r, self.r.choice((-1, 0, 0, 1)), self.r.random()
        if way < .3: k = num(fit(MAX - hi + off)); return do("+", *((n, k) if r.random() < .7 else (k, n)))
        if way < .5: return do("-", n, num(fit(lo - MIN + off)))
        if way < .6: k = num(fit(MAX // max(abs(lo), abs(hi), 1) + off)); return do("*", *((n, k) if r.random() < .7 else (k, n)))
        if way < .65: return do("neg", n)
        c = r.choice((lo - 1, lo, hi, hi + 1, (lo + hi) // 2, 0)); top = self.leaf("I", scope) if r.random() < .5 else num(r.choice((1, 100, MIN)))
        return do(r.choice("/%"), top, do("w-" if r.random() < .3 else "-", n, num(fit(c))) if c or r.random() < .3 else n)

    def range(self, x):
        """A condition on x, and what it leaves: (condition, least, largest)."""
        r = self.r; lo, hi = sorted((self.number(), self.number())); lo, hi = r.choice(((lo, hi), (lo, hi), (MIN, hi), (lo, MAX)))
        def side(low):
            c, more, less = (lo, ">", "<") if low else (hi, "<", ">"); ways = [do(more + "=", x(), num(c)), do(less + "=", num(c), x()), do("!", do(less, x(), num(c)))]
            if MIN < c < MAX: k = c - 1 if low else c + 1; ways += [do(more, x(), num(k)), do(less, num(k), x())]
            return r.choice(ways)
        if lo == hi and r.random() < .5: return do("==", x(), num(lo)), lo, hi
        parts = [side(low) for low in (True, False) if (lo != MIN if low else hi != MAX)]; r.shuffle(parts)
        return (do("&", *parts) if len(parts) == 2 else parts[0] if parts else Node("const", "B", a=True)), lo, hi

    def guarded(self, scope):
        r = self.r; name = r.choice([v for v, t in scope if t == "I"]); x = lambda: var(name); cond, lo, hi = self.range(x); body, other = self.near(x(), lo, hi, scope), self.leaf("I", scope); way = r.random()
        if way < .15: c = self.number(); return Node("case", "I", [x(), num(5), self.near(x(), c, c, scope) if r.random() < .5 else do("/", num(100), do("w-", x(), num(c)))], [[c]])
        if way < .3 and cond.op == "&": return Node("if", "I", [cond.k[0], Node("if", "I", [cond.k[1], body, other]), num(1)])
        if way < .45: return Node("if", "I", [do("!", cond), other, body])
        if way < .6: v = self.new(); return Node("let", "I", [cond, Node("if", "I", [Node("var", "B", a=v), body, other])], v)
        if way < .7: v, w = self.new(), self.new(); return Node("let", "I", [x(), Node("if", "I", [cond, rename(body, name, v), other])], v)
        return Node("if", "I", [cond, body, other])

    def words(self): params = ["I", *(self.r.choice(("I", "I", "Y", "B")) for _ in range(self.r.choice((0, 1, 1, 2))))]; return params, [(f"${i}", t) for i, t in enumerate(params)]
    def plain(self): params, scope = self.words(); self.add(params, self.guarded(scope) if self.r.random() < .5 else self.near(*self.bounded(scope), scope))

    def asks(self):
        """A function with a precondition, and one that calls it with something that is in the range, or just isn't."""
        params, scope = self.words(); cond, lo, hi = self.range(lambda: var("$0")); f = self.add(params, self.near(var("$0"), lo, hi, scope), pre=cond)
        params, scope = self.words(); n, low, high = self.bounded(scope); off = self.r.choice((0, 0, 1, -1))
        if self.r.random() < .5: n = do("clamp", n, num(fit(lo - off)), num(fit(hi + off))) if lo - off <= hi + off else n
        self.add(params, Node("call", "I", [n, *(self.leaf(t, scope) for t in f.params[1:])], f))

    def promises(self):
        params, scope = self.words(); n, lo, hi = self.bounded(scope); off = self.r.choice((0, 0, 0, -1, 1)); lo, hi = (lo, hi + off) if self.r.random() < .5 else (lo - off, hi); ret = lambda: var("$ret")
        if not MIN <= lo <= hi <= MAX: return
        parts = [p for p, need in ((do(">=", ret(), num(lo)), lo > MIN), (do("<=", ret(), num(hi)), hi < MAX)) if need]
        if parts: self.kept.append((self.add(params, n, post=do("&", *parts) if len(parts) == 2 else parts[0]), lo, hi))

    def twins(self):
        """Two calls of one function whose arguments are the same, or differ in one place."""
        r = self.r; params, scope = self.words(); leaf = lambda t: self.leaf(t, scope)
        if r.random() < .5: f = r.choice([f for f in self.fns if f.ret == "I" and not f.pre] or [f for f in self.fns if f.ret in ("I", "B")]); a = [self.expr(t, 2, scope) for t in f.params]
        else:   # a loop over something that is written out in both calls: what the loop gives, no prover can work out
            s = self.add(["I", "I"], do(r.choice(("sadd", "w+", "bxor", "smul")), var("$0"), var("$1"))); x = r.choice(("I", "I", ("*", "I", "I"), ("+", "U", "I"))); n = r.choice((1, 2, 2, 3))
            if x != "I": s = self.add(["I", x], do("w+", var("$0"), Node("part", "I", [Node("var", x, a="$1")], f".{r.randrange(2)}") if x[0] == "*" else Node("match", "I", [Node("var", x, a="$1"), num(7), var("v0")], ["_", "v0"])))
            item = lambda: leaf("I") if x == "I" else Node("tup", x, [leaf("I"), leaf("I")]) if x[0] == "*" else Node("inj", x, [leaf("I")], f"inj 1 {ty(x)}")
            f = self.add([("[", x)], Node("fold", "I", [Node("var", ("[", x), a="$0"), num(0)], s)); a = [Node("list", ("[", x), [item() for _ in range(n)], f"list {ty(x)}")]
        b = [copy(x) for x in a]
        if self.r.random() < .6:
            leaves, todo = [], [(b, i) for i in range(len(b))]
            while todo: k, i = todo.pop(); leaves += [(k, i)] if k[i].op in ("const", "var") else []; todo += [(k[i].k, j) for j in range(len(k[i].k))]
            k, i = self.r.choice(leaves or [(b, 0)]); k[i] = self.leaf(k[i].t, scope)
        x, y = Node("call", f.ret, a, f), Node("call", f.ret, b, f)
        if f.ret != "I": x, y = do("b2i", x), do("b2i", y)
        self.add(params, self.r.choice((do("-", x, y), do("/", num(9), do("+", num(1), do("-", x, y))), Node("if", "I", [do("==", x, y), num(1), do("/", num(7), do("w-", x, y))]))))

    def folds(self):
        """A fold whose step asks something of the accumulator, which has to hold at the start and after every step."""
        r = self.r; top = r.choice((10, 255, 1000, 2**31, MAX - 255, MAX - 1, MAX)); off = r.choice((-1, 0, 0, 1)); x, more = var("$0"), do("band", var("$1"), num(r.choice((1, 7, 255)))); way = r.random()
        if way < .3: body = Node("if", "I", [do(r.choice(("<", "<=", "!=")), x, num(top)), do("+", x, num(1)), x])
        elif way < .6: body = do("clamp", do("+", x, more), num(0), num(fit(top + off)))
        elif way < .8: body = Node("if", "I", [do(r.choice(("<=", "<")), x, num(fit(top - more.k[1].a + off))), do("+", x, more), x])
        else: body = do(r.choice(("band", "+", "bxor")), x, more)
        s = self.add(["I", "I"], body, pre=do("&", do(">=", x, num(0)), do("<=", x, num(top))))
        self.add([("[", "I")], Node("fold", "I", [Node("var", ("[", "I"), a="$0"), num(r.choice((0, 0, 0, 1, top, fit(top + 1), -1)))], s))

    def turns(self):
        """A recursion whose measure and precondition have to hold for the next round."""
        r = self.r; n, x = lambda: var("$0"), lambda: var("$1"); cond, lo, hi = self.range(x); scope = [("$0", "I"), ("$1", "I")]; f = Fn("", ["I", "I"], "I")
        inner, low, high = self.bounded(scope); off = r.choice((0, 0, 1)); after = r.choice((x(), do("clamp", inner, num(lo), num(fit(hi + off))), do("clamp", do("w+", x(), num(1)), num(fit(lo - off)), num(hi))))
        end = r.choice((8, 100, 65536)); way = r.random()
        if way < .5: by = r.choice((1, 1, 1, 2, 3)); stop, less, dec, start = do(r.choice(("<=", "<=", "<", "==")), n(), num(r.choice((0, 0, by - 1, by)))), do("-", n(), num(by)), n(), do(">=", n(), num(0))
        elif way < .75: stop, less, dec, start = do(r.choice((">=", ">=", ">", "==")), n(), num(end)), do("+", n(), num(r.choice((1, 1, 2)))), do("-", num(end), n()), do("&", do(">=", n(), num(0)), do("<=", n(), num(end)))
        else: stop, less, dec, start = do(r.choice(("<=", "<", "==")), n(), num(r.choice((0, 0, 1)))), do(r.choice(("/", ">>")), n(), num(r.choice((2, 10)) if r.random() < .8 else 1)), n(), do(">=", n(), num(0))
        f.body = Node("if", "I", [stop, self.near(x(), lo, hi, scope), Node("call", "I", [less, after], f)]); f.pre, f.dec = do("&", start, cond), dec; self.keep(f)
        if r.random() < .5: f.pre = start if r.random() < .5 else f.pre


class Chance(Edge):
    """The same with values that nobody can foresee: the time and random numbers. No sample hides a false proof of these."""
    def leaf(self, t, scope): return Node(self.r.choice(("clock_now", "rand_i64")), "I") if t == "I" and not self.pure and self.r.random() < .3 else super().leaf(t, scope)


PLACES = [b"\x80", b"\xc3", b"\xc0\x80", b"\xe0\x80\x80", b"\xe2\x82", b"\xed\xa0\x80", b"\xf0\x9f\x99\x82", b"\xf4\x90\x80\x80", b"\xf8\x88\x80\x80\x80", b"a\xff", b"\0\0"]   # bytes that are no text, but nearly
EACH = [   # operators, what they give, and what they take: I an edge, p a place in the first argument or just beside it, a digit how far the numbers go that only a program can have there
    (("w+", "w-", "w*", "band", "bor", "bxor", "<<", ">>", ">>>", "sadd", "ssub", "smul", "+", "-", "*", "/", "%"), "I", "II"), (("<", "<=", ">", ">=", "==", "!="), "B", "II"), (("sdiv_or", "smod_or"), "I", "III"),
    (("neg", "i64_to_str"), "", "I"), (("==", "!="), "B", "SS"), (("==", "!="), "B", "YY"), (("str_len", "str_to_bytes"), "", "S"), (("bytes_to_str",), ("+", "U", "S"), "Y"), (("str_slice",), ("+", "U", "S"), "Spp"),
    (("bytes_slice",), ("+", "U", "Y"), "Ypp"), (("byte_at",), ("+", "U", "I"), "Yp"), (("list_get",), ("+", "U", "I"), "Lp"), (("list_set",), ("+", "U", ("[", "I")), "LpI"), (("bits",), "I", "I#"), (("putbits",), "I", "I#I"), (("mul_shr",), "I", "II1")]


class Sweep(Make):
    """Single operators, each with every kind of edge that its arguments have: the numbers come as arguments, or some of them stand in the program."""
    def __init__(self, seed):
        self.r, self.fns, self.calls = random.Random(seed), [], []; r = self.r
        for op, ret, takes in r.sample([(op, ret, takes) for names, ret, takes in EACH for op in names], 16):
            ret = ret or {"neg": "I", "i64_to_str": "S", "str_len": "I", "str_to_bytes": "Y"}[op]; low = r.randint(0, 62); wide = r.randint(1, 63 - low)
            kinds = [("[", "I") if c == "L" else "I" if c in "pI" else c for c in takes if c in "ILSYp"]; given = {i: self.number() for i, c in enumerate(takes) if c == "I" and op != "putbits" and r.random() < .35}
            if len(given) == len(kinds): given.popitem()
            params = [k for i, k in enumerate(kinds) if i not in given]; names = iter(range(len(params))); k = [num(given[i]) if i in given else Node("var", x, a=f"${next(names)}") for i, x in enumerate(kinds)]
            if "#" in takes: k[1:1] = [num(low), num(wide)]
            if takes == "II1": k.append(num(r.randint(1, 30)))
            f = self.add(params, Node(op, ret, k)); good, stops = [], []
            for _ in range(150):
                args = [r.choice(TEXTS) if x == "S" else r.choice([*PLACES, *(s.encode() for s in TEXTS)]) if x == "Y" else self.value(x) for x in kinds]; size = len(args[0].encode() if takes[0] == "S" else args[0]) if "p" in takes else 0
                args = [args[i] if c != "p" else r.randint(-1, size + 1) if r.random() < .6 else args[i - 1] if i > 1 else r.randint(0, size) for i, c in enumerate(c for c in takes if c in "ILSYp")]
                args = tuple(x for i, x in enumerate(args) if i not in given)
                try: Run().call(f, args); good.append(args)
                except Trap: stops.append(args)
            pair = ("*", *params); each = f if len(params) == 1 else self.add([pair], Node("call", ret, [Node("part", x, [Node("var", pair, a="$0")], f".{i}") for i, x in enumerate(params)], f))
            many = self.add([("[", each.params[0])], Node("map", ("[", ret), [Node("var", ("[", each.params[0]), a="$0")], each)); self.calls += [(many, (tuple(a[0] if len(params) == 1 else a for a in good),)), *((f, a) for a in stops[:2])]

    def add(self, params, body): f = Fn("", params, body.t); f.body = body; return self.keep(f)


def copy(n): return Node(n.op, n.t, [copy(k) for k in n.k], n.a)
def rename(n, a, b): return Node(n.op, n.t, [rename(k, a, b) for k in n.k], b if n.op == "var" and n.a == a else n.a)


def nodes(f):
    """Every expression in a function."""
    todo = [n for n in (f.body, f.pre, f.post, f.dec) if n]
    while todo: n = todo.pop(); todo += n.k; yield n


def functions(calls):
    """Every function that these calls need, called ones first."""
    out = []
    def visit(f):
        if f in out: return
        todo = [f.body, *filter(None, (f.pre, f.post, f.dec))]
        while todo:
            n = todo.pop(); todo += n.k
            if (n.op == "call" or n.op in LOOPS) and n.a is not f: visit(n.a)
        out.append(f)
    for f, _ in calls: visit(f)
    return out


def eff(all_): return f" eff({' '.join(e for e in ALL if e in all_)})" if all_ else ""
def declare(f):
    return (f"fn {f.name}({' '.join(map(ty, f.params))})->{ty(f.ret)}{eff(f.eff)}" + (f" ~ {write(f.dec)}" if f.dec else "") + (f" ? {write(f.pre)}" if f.pre else "")
            + (f" ! {write(f.post)}" if f.post else "") + ":" + write(f.body))


def work_out(calls):
    """What each call gives: (function, arguments, text, None), or with the code of the trap in the last place. Calls that take too long are left out."""
    out = []
    for f, args in calls:
        try: out.append((f, args, shown(f.ret, Run().call(f, args)), None))
        except Trap as e: out.append((f, args, None, str(e)))
        except Long: pass
    return out


def program(tried, whole=True):
    """The source: each call is a function of its own, `one` makes a call by its number, `all` those that don't stop. `whole` adds the program and its tests."""
    made = {}; rows = [f"fn r{i}()->S:(@{shower(f.ret, made)} (@{' '.join([f.name, *map(lit, f.params, args)])}))" for i, (f, args, _, _) in enumerate(tried)]
    good = [str(i) for i, t in enumerate(tried) if t[3] is None]
    return "\n".join(["!bf2 engines", "type FW = (* S Bytes)", *map(declare, functions([t[:2] for t in tried])), "".join(text for _, text in made.values()) + "\n".join(rows),
        f"fn one(I)->S:(case $0 {' '.join(f'({i} (@r{i}))' for i in range(len(tried)))} (_ \"\"))", 'fn line(S I)->S:(str_concat $0 (str_concat (@one $1) "\\n"))',
        f"fn all()->S:(fold {'(list I ' + ' '.join(good) + ')' if good else '(list_new I)'} \"\" @line)",
        *(['fn cli_main([S])->(* I [FW] Bytes Bytes):(tup 0 (list_new FW) (str_to_bytes (if (== (list_len $0) 1) (@all) (@one (- (str_len (get_or $0 1 "")) 1)))) b"")',
        "test go eff(io.out):(emit (@all))", *(f"test t{i}:(let ((_ (@one {i}))) ())" for i, t in enumerate(tried) if t[3])] if whole else [])]) + "\n"


# ---- everything that runs BAIFAI ----
class Wrong(Exception): pass


def sh(args, here, seconds=60):
    env = {**os.environ, "BAIFAI_COMPILER": os.environ.get("BAIFAI_COMPILER") or str(ROOT / "target/baifai/rebuilt.bf")}
    try: return subprocess.run([str(a) for a in args], cwd=here, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=seconds)
    except subprocess.TimeoutExpired: raise Wrong(f"{pathlib.Path(args[0]).parent.name} {args[1] if len(args) > 1 else ''}: no end after {seconds} seconds")


def reply(command, *args, here, seconds=60):
    done = sh([command, *args, "--json", *(["--full"] if command == FREE else [])], here, seconds)
    try: return json.loads(done.stdout or done.stderr)
    except ValueError: raise Wrong(f"{command.parent.name} {args[0]}: no reply, exit {done.returncode}: {(done.stdout + done.stderr)[-300:]}")


def plain(said):
    if isinstance(said, dict): return {k: plain(v) for k, v in said.items() if k not in ("compile_steps", "contract_steps")}
    return [plain(v) for v in said] if isinstance(said, list) else said


def differ(a, b, path=""):
    """The first place where two replies differ."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(a.keys() | b.keys()):
            if a.get(k, a) != b.get(k, b): return differ(a.get(k), b.get(k), f"{path}.{k}")
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            if x != y: return differ(x, y, f"{path}[{i}]")
    if isinstance(a, str) and isinstance(b, str): i = max(0, len(os.path.commonprefix([a, b])) - 40); a, b = a[i:], b[i:]
    return f"{path}: BAIFAI {json.dumps(a)[:300]}, Rust {json.dumps(b)[:300]}"


def both(*args, here, out=None):
    """The same command in BAIFAI and in Rust: the same words, and the same file."""
    a, b = (plain(reply(c, *(f"{side}.{x[2:]}" if x.startswith("@.") else x for x in args), here=here)) for side, c in (("a", FREE), ("b", RUST)))
    a, b = (json.loads(json.dumps(said).replace(f'"{side}.', '"')) for side, said in (("a", a), ("b", b)))
    if a != b: raise Wrong(f"{args[0]}: the two commands differ at {differ(a, b)}")
    if out and (here / f"a.{out}").exists() and (here / f"a.{out}").read_bytes() != (here / f"b.{out}").read_bytes(): raise Wrong(f"{args[0]}: the two commands write different files")
    return a


def inputs(seed): rnd = Make.__new__(Make); rnd.r = random.Random(seed); return rnd


FORKS = {"if": 1, "match": 1, "get_or": 2, "sadd": 2, "ssub": 2, "smul": 5, "clamp": 2, "sdiv_or": 2, "smod_or": 2, "sel": 1, "fold": 1, "foldi": 1, "scan": 1, "map": 1, "filter": 2, "tabulate": 1}
def forks(f):
    """How often the way through this function forks, with all that it calls."""
    todo, n = [*filter(None, (f.body, f.pre, f.post))], 0
    while todo: x = todo.pop(); todo += x.k; n += len(x.a) if x.op == "case" else FORKS.get(x.op, 0); n += forks(x.a) if (x.op == "call" or x.op in LOOPS) and x.a is not f else 0
    return n


def quick(f, seed):
    """Whether the provers will be done with this function soon. They follow every way through it, and try 1,024 inputs on what they can't prove."""
    if forks(f) > 12: return False
    rnd = inputs(seed); run = Run()
    for _ in range(8):
        args = tuple(map(rnd.value, f.params)); run.world = World(f, args) if f.eff else None
        try: run.call(f, args)
        except Trap: pass
        except Long: return False
    return run.steps < 2000


def refute(f, seed, tries=400):
    """Inputs for which a proven function stops, if so many tries find some."""
    rnd = inputs(seed); near, todo = [], [x for g in functions([(f, ())]) for x in (g.body, g.pre, g.post) if x]
    while todo:
        n = todo.pop(); todo += n.k
        if n.op == "const" and n.t == "I": near += [wrap(x + y) for x in (n.a, -n.a, MAX - n.a, MIN + n.a) for y in (-1, 0, 1)]
    for _ in range(tries):
        args = tuple(rnd.r.choice(near) if near and t == "I" and rnd.r.random() < .5 else rnd.value(t) for t in f.params)
        try:
            if f.pre and not Run().ev(f.pre, {"@": f, **{f"${i}": v for i, v in enumerate(args)}}): continue
        except (Trap, Long): continue
        world = World(f, args) if f.eff else None
        if world: world.clock, world.rand = ([rnd.r.choice(near) if near and rnd.r.random() < .5 else rnd.number() for _ in range(9)] for _ in range(2))
        try: Run(world).call(f, args)
        except Long: pass
        except Trap as e:
            if str(e) != "E_CAPABILITY": return args, str(e)
    return None


def built(tools, here, name):
    """The program a.bf as native code."""
    if done := sh([tools[0], "a.bf", tools[1], name], here).returncode: raise Wrong(f"native build: exit {done}")
    (here / name).chmod(0o755)


def check(calls, here, seed, proofs, linux):
    """Everything about one program. Raises Wrong, or returns what was counted."""
    tried = work_out(calls); count = collections.Counter(programs=1, calls=len(tried), traps=sum(t[3] is not None for t in tried)); (here / "p.bfc").write_text(program(tried))
    fourth = not linux and int(seed.split("/")[1]) % 4 == 0   # Rust runs the compiler in its interpreter, which takes longer than all else together
    made = both("assemble", "p.bfc", "@.bf", here=here, out="bf") if fourth else reply(FREE, "assemble", "p.bfc", "a.bf", here=here)
    if not (here / "a.bf").exists(): count["refused"] = 1; count["said " + (made["diagnostics"][0]["code"] if made.get("diagnostics") else str(made)[:80])] = 1; return count
    wanted = "".join(t[2] + "\n" for t in tried if t[3] is None); stops = [(i, t) for i, t in enumerate(tried) if t[3]]
    if linux: built(AWAY, here, "linux"); (here / "wanted").write_text(wanted); (here / "ask").write_text(script(stops)); return count
    if not fourth: shutil.copy(here / "a.bf", here / "b.bf")
    ran = {t["name"]: t for t in both("run", "@.bf", "--allow-io", "--max-steps", "100000000", here=here)["tests"]}
    if ran["go"]["output"] != wanted + "\n": raise Wrong(f"both interpreters: {line(ran['go'].get('output') or json.dumps(ran['go']), wanted, tried)}")
    for i, t in stops:
        if (code := ran[f"t{i}"].get("diagnostic", {}).get("code")) != t[3]: raise Wrong(f"both interpreters: call {i}, {told(t)}: {code or 'no trap'} instead of {t[3]}")
    if int(seed.split("/")[1]) % 4 == 2: count += spelled(program(tried), functions(calls), seed, here, ran)
    built(HERE, here, "own"); run = sh(["./own"], here)
    if run.stdout.decode(errors="replace") != wanted: raise Wrong(f"native: exit {run.returncode} {run.stderr[-200:].decode(errors='replace')} {line(run.stdout.decode(errors='replace'), wanted, tried)}")
    for i, t in stops:
        run = sh(["./own", "x" * (i + 1)], here); said = run.stderr.decode(errors="replace").split(":")[0]
        if (said, run.returncode) != (t[3], 3): raise Wrong(f"native: call {i}, {told(t)}: exit {run.returncode}, {said or run.stdout[:200]} instead of {t[3]}")
    count += elsewhere(tried, wanted, stops, here, int(seed.split("/")[1]) % 8 == 3)
    back = both("compact", "@.bf", "--out", "@.bfc", here=here, out="bfc"); again = both("assemble", "@.bfc", "@.2.bf", here=here) if fourth else reply(FREE, "assemble", "a.bfc", "a.2.bf", here=here)
    if again.get("program_id", made) != made["program_id"]: raise Wrong(f"compact: written back it is another program, or none: {json.dumps(again)[:300]}")
    if fourth: count += asked(calls, tried, here, random.Random(seed))
    fns = functions(calls); count["functions"] = len(fns); return count + in_time([f for f in fns if quick(f, seed)], here, seed) if proofs else count


# ---- the same program in another spelling ----
FIELDS, POOL = ["x", "y", "z", "w", "n"], ["%a", "%b", "%c", "%x", "%1", "v", "w", "%longer"]
SOFT = {"sadd": 2, "ssub": 2, "smul": 2, "sdiv_or": 3, "smod_or": 3, "clamp": 3}   # functions of the module in prefix form
CLOSED = {"list", "list_new", "map_new", "inj"}                                      # always in brackets there
NOTHING = None, []


class Prefix:
    """Writes functions in prefix form, everything in a way that is drawn by lot: with brackets or without, step by step or in one, with names that are
    bound again, and with records in the place of tuples. What is known of a value is None, or (its record or None, what is known of its parts)."""
    def __init__(self, seed): self.r, self.recs, self.sigs, self.seen, self.steps_ = random.Random(seed), {}, {}, {}, 0

    def lot(self, share): return self.r.random() < share

    def free(self, n):
        """The names that an expression takes from outside."""
        if id(n) not in self.seen:
            inner = [self.free(k) for k in n.k]
            if n.op == "let": inner[1] = inner[1] - {n.a}
            if n.op == "match": inner[1:] = [names - {v} for v, names in zip(n.a, inner[1:])]
            self.seen[id(n)] = n, frozenset({n.a} if n.op == "var" else ()).union(*inner)
        return self.seen[id(n)][1]

    def word(self, t):
        """A type, with records in the place of most tuples, and what is known of a value that has it."""
        if isinstance(t, str): return "Bytes" if t == "Y" and self.lot(.5) else t, NOTHING
        if t[0] == "*" and self.lot(.8): name = self.record(t); return name, (name, self.recs[name][2])
        inner = [self.word(x) for x in t[1:]]; words = [w for w, _ in inner]; known = None, [k for _, k in inner]
        if t[0] == "+" and len(t) == 3 and self.lot(.4) and all(w.isalnum() for w in words): return f"O<{words[1]}>" if t[1] == "U" else f"R<{words[0]},{words[1]}>", known
        return f"[{words[0]}]" if t[0] == "[" else f"{{{' '.join(words)}}}" if t[0] == "{" else f"({' '.join([t[0], *words])})", known

    def record(self, t):
        """A record for such a tuple: one that is there, or a new one that has fields of the same names at other places."""
        found = [name for name, rec in self.recs.items() if rec[0] == t]
        if found and (len(found) > 2 or self.lot(.6)): return self.r.choice(found)
        inner = [self.word(x) for x in t[1:]]; name = f"R{len(self.recs)}"
        self.recs[name] = t, self.r.sample(FIELDS[:len(t)], len(t) - 1), [known for _, known in inner], [w for w, _ in inner]; return name

    def name(self, v, needed, names, top=False):
        """What a value is called: a name from a small pool, taken again as soon as nobody asks for its old value."""
        if v not in needed and self.lot(.7): return "%_" if top else "_"
        taken = {names[w][0] for w in needed if w != v and w in names}; left = [w for w in POOL if w not in taken and (w[0] == "%" or not top)]; return self.r.choice(left) if left else f"%{v}"

    def way(self, head, values, piped=True):
        """An operator or a function before its values: brackets make no difference."""
        if values and piped and self.lot(.04): return f"(|> {values[0]} ({' '.join([head, *values[1:]])}))"
        return f"({' '.join([head, *values])})" if self.lot(.5) else " ".join([head, *values])

    def part(self, n, names):
        """A part of a tuple: by its place, or by the name that it has in a record."""
        i, (value, known) = int(n.a[1:]), self.text(n.k[0], names); is_name = value[0] in "$%" and " " not in value; gives = known[1][i] if known and known[1] else None
        ways = [f".{i} {value}", f"(.{i} {value})"] + [f"{value}.{i}"] * is_name
        if known and known[0]: x = self.recs[known[0]][1][i]; ways += [f".{x} {value}", f"(.{x} {value})"] * 2 + [f"{value}.{x}"] * 6 * is_name
        elif self.lot(.6): rec = self.record(n.k[0].t); x = self.recs[rec][1][i]; ways, gives = [f"(getf {rec} {x} {value})", f".{rec}.{x} {value}"], self.recs[rec][2][i]
        return self.r.choice(ways), gives

    def text(self, n, names):
        """An expression, and what is known of its value."""
        op, k, t = n.op, n.k, lambda x: self.text(x, names); same = lambda a, b: a if a == b else None
        if op == "var": return names[n.a]
        if op == "const":
            if n.t == "I" and n.a >= 0 and self.lot(.05): return hex(n.a), NOTHING
            if n.t == "S" and n.a and '"' not in (n.a[0], n.a[-1]) and self.lot(.1): return f'"""{n.a}"""', NOTHING
            return lit(n.t, n.a), NOTHING if isinstance(n.t, str) else None
        if op == "let":
            (e, known), new = t(k[0]), self.name(n.a, self.free(k[1]), names); body, gives = self.text(k[1], {**names, n.a: (new, known)})
            return (f"(do {e} {body})" if new == "_" and k[0].t == "U" and self.lot(.5) else f"(let (({new} {e})) {body})"), gives
        if op == "match":
            on, known = t(k[0]); arms = []
            for i, (v, x) in enumerate(zip(n.a, k[1:])): new = "_" if v == "_" else self.name(v, self.free(x), names); arms.append(f"(({new}) {self.text(x, {**names, v: (new, known[1][i] if known and known[1] else None)})[0]})")
            return f"(match {on} {' '.join(arms)})", None
        if op == "case": return f"(case {t(k[0])[0]} {' '.join(f'({w} {t(x)[0]})' for w, x in zip(heads(n), k[1:]))})", None
        if op == "part": return self.part(n, names)
        if op == "upd":
            base, known = t(k[0]); own = known and known[0] and self.lot(.6); rec = known[0] if own else self.record(n.t)
            return f"(upd {'' if own else rec + ' '}{base} {' '.join(f'{self.recs[rec][1][i]} {t(x)[0]}' for i, x in zip(n.a, k[1:]))})", (rec, self.recs[rec][2])
        values, known = map(list, zip(*map(t, k))) if k else ([], []); item = lambda i: known[i][1][-1] if known[i] and known[i][1] else None
        if op == "call": return self.way("@" + n.a.name, values), self.sigs[n.a][1][1]
        if op in LOOPS: first = 1 + (op in ("fold", "foldi", "scan")); return f"({' '.join([op, *values[:first], '@' + n.a.name, *values[first:]])})", None
        if op == "tup":
            if self.lot(.6): rec = self.record(n.t); return f"(mk {rec} {' '.join(values)})", (rec, self.recs[rec][2])
            return f"(tup {' '.join(values)})" if self.lot(.6) else f"tup{len(k)} {' '.join(values)}", (None, known)
        if op == "inj" and n.t[1:2] == ("U",) and len(n.t) == 3 and self.lot(.5):
            if n.a.split()[1] == "1": return f"(some {self.word(n.t)[0]} {values[0]})", None
            if k[0].op == "const": return f"(none {self.word(n.t)[0]})", None
        head = {"list": lambda: f"list {self.word(n.t[1])[0]}", "list_new": lambda: f"list_new {self.word(n.t[1])[0]}", "map_new": lambda: f"map_new {self.word(n.t[1])[0]} {self.word(n.t[2])[0]}",
                "inj": lambda: f"inj {n.a.split()[1]} {self.word(n.t)[0]}", "sel": lambda: self.r.choice(("sel", "?"))}.get(op, lambda: n.a or op)()
        if op in ("mul_shr", "bits", "putbits"): values = [str(x.a) if i and x.op == "const" else v for i, (x, v) in enumerate(zip(k, values))]   # these take no 0x7
        gives = {"if": lambda: same(known[1], known[2]), "sel": lambda: same(known[1], known[2]), "get_or": lambda: same(item(0), known[2]), "list_push": lambda: known[0], "map_put": lambda: known[0], "map_del": lambda: known[0],
                 "list_get": lambda: (None, [NOTHING, item(0)]), "map_get": lambda: (None, [NOTHING, item(0)]), "list_set": lambda: (None, [NOTHING, known[0]])}.get(op, lambda: None)()
        return f"({' '.join([head, *values])})" if op in CLOSED else self.way(head, values, op not in SOFT and head != "?"), gives

    def steps(self, n, names, lines, later=frozenset()):
        """The first values that an expression needs, each on a line of its own, in the order in which they are computed anyway: gives what is left of it, and
        the names. Those in `later` are needed after the expression."""
        while n.op == "let" and self.lot(.9): names = self.line(n.a, n.k[0], self.free(n.k[1]) | later, names, lines); n = n.k[1]
        for i in range({"if": 1, "match": 1, "case": 1, "get_or": 2, "let": 1}.get(n.op, len(n.k))):
            if n.k[i].op == "var" or n.k[i].op == "const" and n.k[i].t in ("I", "B", "U"): continue
            if self.lot(.5): break
            self.steps_ += 1; v = f"s{self.steps_}"; value = n.k[i]; n = Node(n.op, n.t, [*n.k[:i], Node("var", value.t, a=v), *n.k[i + 1:]], n.a); names = self.line(v, value, self.free(n) | later, names, lines)
        return n, names

    def line(self, v, value, needed, names, lines):
        if self.lot(.3): value, names = self.steps(value, names, lines, needed - {v})
        e, known = self.text(value, names); new = self.name(v, needed, names, True); lines.append(e if new == "%_" and value.t == "U" and self.lot(.5) else f"{new} = {e}"); return {**names, v: (new, known)}

    def function(self, f):
        params, (ret, gives) = self.sigs[f]; names = {f"${i}": (f"${i}", known) for i, (_, known) in enumerate(params)}; lines = []
        said = [f"{word} {self.text(n, {**names, '$ret': ('$ret', gives)})[0]}" for word, n in (("pre", f.pre), ("post", f.post), ("~", f.dec)) if n]
        self.r.shuffle(said); n, names = self.steps(f.body, names, lines); body = self.text(n, names)[0]; lines.append(body if body[0] == "(" and self.lot(.3) else f"ret {body}")
        return f"!fn {f.name}({' '.join(w for w, _ in params)})->{ret}{eff(f.eff)}{''.join(' ' + x for x in said)}\n" + "".join(f"  {x}{' ; a note' * self.lot(.03)}\n" for x in lines)

    def module(self, fns, helpers):
        """A whole program. `helpers` is the rest of it, line by line in the strict form, which has the same words."""
        for f in fns: self.sigs[f] = [self.word(t) for t in f.params], self.word(f.ret)
        text = "\n".join(map(self.function, fns)); rest = "\n".join(re.sub(r'^(fn|test) ((?:"(?:\\.|[^"\\])*"|[^":])*):(.*)$', r"!\1 \2\n  \3\n", x) for x in helpers)
        return "!bf2p engines\n" + "".join(f"!rec {name}({' '.join(f'{x}:{w}' for x, w in zip(rec[1], rec[3]))})\n" for name, rec in self.recs.items()) + f"\n{text}\n{rest}\n"


def spelled(source, fns, seed, here, ran):
    """The same program in prefix form: every function has the id that it has in the strict form, and every test ends as there.
    What `upd` is made of depends on how it is written, so functions with one are only run. `ran` holds the tests of the strict form."""
    helpers = [x for x in source.split("\n") if x and not re.match(r"!bf2|type |fn f\d|fn cli_main", x)]; (here / "s.bfp").write_text(Prefix(seed).module(fns, helpers))
    updated = {f.name: max((len(n.a) for g in functions([(f, ())]) for n in nodes(g) if n.op == "upd"), default=0) for f in fns}
    # The last Rust command works the new values of one `upd` out in the order of the fields, and the command in BAIFAI as they are written: other ids.
    made = both("assemble", "s.bfp", "@.s.bf", here=here, out="s.bf") if max(updated.values(), default=0) < 2 else reply(FREE, "assemble", "s.bfp", "a.s.bf", here=here)
    if "program_id" not in made: raise Wrong(f"prefix: refused: {json.dumps(made.get('diagnostics', made))[:600]}")
    soft = [f"fn q_{x}({' '.join('I' * n)})->I:({x} {' '.join(f'${i}' for i in range(n))})" for x, n in SOFT.items()]
    (here / "s.bfc").write_text("\n".join(["!bf2 engines", *(re.sub(rf"\(({'|'.join(SOFT)}) ", r"(@q_\1 ", declare(f)) for f in fns), *soft]) + "\n")
    if "program_id" not in (said := reply(FREE, "assemble", "s.bfc", "c.s.bf", here=here)): raise Wrong(f"prefix: the strict form with functions for {', '.join(SOFT)} is refused: {json.dumps(said)[:300]}")
    a, c = (reply(FREE, "inspect", f"{x}.s.bf", here=here)["aliases"] for x in "ac"); loose = {x for x, n in updated.items() if n}
    if other := [f.name for f in fns if f.name not in loose and a[f.name] != c[f.name]]: raise Wrong(f"prefix: {other} have other ids than in the strict form")
    for t in reply(FREE, "run", "a.s.bf", "--allow-io", "--max-steps", "100000000", here=here)["tests"]:
        got, wanted = ((x.get("output"), x.get("diagnostic", {}).get("code")) for x in (t, ran[t["name"]]))
        if got != wanted: raise Wrong(f"prefix: test {t['name']} gives {str(got)[:300]} and not {str(wanted)[:300]}")
    return collections.Counter({"in prefix form": 1, "ids the same": len(fns) - len(loose)})


# ---- what both commands say about a program, and what they make of a change to it ----
def again(f, r, make, times=1):
    """This function, written with something else in one place or in several: what `make` gives for the part that stands there."""
    undo = []
    for _ in range(times):
        todo, spots = [f.body], []
        while todo: x = todo.pop(); todo += x.k; spots += [(x, i) for i in range(len(x.k)) if not (i and x.op in ("bits", "putbits", "mul_shr", "clamp"))]
        if not spots: break
        x, i = r.choice(spots); undo.append((x, i, x.k[i])); x.k[i] = make(x.k[i])
    text = declare(f) if undo else None
    for x, i, old in reversed(undo): x.k[i] = old
    return text


def asked(calls, tried, here, r):
    """The commands that only read, a program with a hole, and an edit by `patch` or `commit`, which has to give what the changed source gives."""
    fns = functions(calls); f = r.choice(fns); rnd = Make.__new__(Make); rnd.r = r; count = collections.Counter(asked=1)
    for verb, *more in (("check",), ("graph",), ("inspect",), ("query", f.name)): both(verb, "@.bf", *more, here=here)
    number = itertools.count(); hole = lambda n: Node("var", n.t, a=f"(hole {next(number)} {ty(n.t)}{r.choice(('', ' $0'))})")
    if texts := {g: text for g in r.sample(fns, min(5, len(fns))) if (text := again(g, r, hole, r.randint(1, 3)))}:
        (here / "h.bfc").write_text("\n".join(["!bf2 holes", *(texts.get(g) or declare(g) for g in fns)]) + "\n")
        both("assemble", "h.bfc", "@.h.bf", "--allow-partial", here=here, out="h.bf")
        if (here / "a.h.bf").exists(): count["holes"] = len(both("holes", "@.h.bf", here=here).get("holes") or ())
    def other(n):
        if n.op in TWO and r.random() < .5: return Node(r.choice(TWO), n.t, n.k)
        return r.choice([*(k for k in n.k if k.t == n.t), Node("const", n.t, a=rnd.value(n.t))])
    source = program([t for t in tried if not t[3]] if r.random() < .7 else tried); old = declare(f); new = again(f, r, other); twin = r.random() < .3   # with a call that stops, no affected test passes
    if not new or new == old or old not in source: return count
    if twin: source = source.replace(old, f"{old}\n{old.replace(f'fn {f.name}(', f'fn twin(', 1).replace(f'(@{f.name} ', '(@twin ')}", 1)   # the same function under a second name
    (here / "e.bfc").write_text(source); (here / "n.bfc").write_text(source.replace(old, new, 1))
    if any("program_id" not in reply(FREE, "assemble", f"{x}.bfc", f"{x}.bf", here=here) for x in "en"): return count   # the change is refused, as a number that can't stand there
    was, now = (reply(FREE, "inspect", f"{x}.bf", here=here) for x in "en"); own = lambda said: {k: v for k, v in said["aliases"].items() if not k.startswith("__")}
    edit = {"op": "upsert", "declaration": next(d for d in now["declarations"] if d.get("bind") == f.name)}; edit["declaration"].pop("node_id", None); keep = r.random() < .2
    if keep: edit["preserve_old_callers"] = True
    change = {"operations": [edit]}; others = [g.name for g in fns if g is not f]; way = r.random(); plain_ = not (twin or keep)
    if way < .15: change["expect_aliases"] = {r.choice(fns).name: r.choice(list(own(was).values()))}; plain_ = False
    elif way < .3 and others: change["operations"].insert(r.randrange(2), r.choice(({"op": "remove_alias", "alias": r.choice(others)}, {"op": "set_alias", "alias": r.choice(others), "target": r.choice(others)}))); plain_ = False
    elif way < .4: change["base_program_id"] = r.choice((was, now))["program_id"]; plain_ = change["base_program_id"] == was["program_id"] and plain_
    elif way < .5: change["gc"] = False
    (here / "e.json").write_text(json.dumps(change)); options = [o for o in ("--run-affected", "--allow-io", "--allow-partial") if r.random() < .6]; options = [o for o in options if o != "--allow-io" or "--run-affected" in options]
    said = both(*(("commit", "e.bf", "e.json", "@.e.bf", *options) if r.random() < .6 else ("patch", "e.bf", "e.json", "@.e.bf")), here=here, out="e.bf"); count["edits"] = 1
    if (here / "a.e.bf").exists():
        count["edited"] = 1
        if plain_ and (got := own(reply(FREE, "inspect", "a.e.bf", here=here))) != own(now): raise Wrong(f"{f.name} changed by {json.dumps(change)[:300]} isn't what the changed source gives: {differ(got, own(now))}")
    elif plain_ and not options and said.get("success") is not False: raise Wrong(f"an edit of {f.name} wrote nothing and says {json.dumps(said)[:300]}")
    return count


# ---- programs that act: under mocks, on real files with the permissions that they were built with, and under `--guard` ----
def acting(calls, made, others=("api", ECHO, TOUCH)):
    """What each call gives, prints and leaves behind: (function, arguments, the lines, the code of a trap or None, its world before, and after)."""
    out = []
    for f, args in calls:
        w = World(f, args, others); code = None
        try: w.out.append(shown(f.ret, Run(w).call(f, args)))
        except Trap as e: code = str(e)
        except Long: continue
        shower(f.ret, made); out.append((f, args, w.out, code, World(f, args, others), w))
    return out


def rows(tried, made):
    """The functions, and one for each call that gives the text of its result."""
    calls = "".join(f"\nfn r{i}()->S{eff(f.eff)}:(@{shower(f.ret, made)} (@{' '.join([f.name, *map(lit, f.params, args)])}))" for i, (f, args, *_) in enumerate(tried))
    return "\n".join(["!bf2 engines", *map(declare, functions([t[:2] for t in tried])), "".join(text for _, text in made.values()) + calls])


def acted(calls, here, seed, linux):
    r, made, count = random.Random(seed), {}, collections.Counter(programs=1, acting=1); tried = acting(calls, made); bytes_ = shower("Y", made); count["calls"] = len(tried); count["traps"] = sum(t[3] is not None for t in tried)
    if not linux: count += mocked(tried, made, bytes_, here, seed); count += permitted(functions(calls), here, r) or collections.Counter()
    # The same calls on real files, for what doesn't depend on the clock or on chance
    proc = r.random() < .5; calls = [(f, args) for f, args in calls if not f.eff & {"clock", "rand"}]; tried = acting(calls, made := {}, (ECHO, TOUCH) if proc else ()); needs = set().union(*(t[0].eff for t in tried)) if tried else set()
    if not needs: return count
    (here / "q.bfc").write_text(rows(tried, made) + f"\nfn one(I)->S{eff(needs)}:(case $0 {' '.join(f'({i} (@r{i}))' for i in range(len(tried)))} (_ \"\"))\nfn cli_main([S])->(* I [(* S Bytes)] Bytes Bytes){eff(needs)}:"
        '(let ((x (@one (- (str_len (get_or $0 1 "")) 1)))) (tup 0 (list_new (* S Bytes)) (str_to_bytes (str_concat x "\\n")) b""))\n')
    if "program_id" not in (said := reply(FREE, "assemble", "q.bfc", "q.bf", here=here)): raise Wrong(f"with cli_main the program is refused: {json.dumps(said)[:300]}")
    tools = AWAY if linux else HERE; build = lambda allow, name: sh([tools[0], *(["--allow", ",".join(allow)] if allow else []), "q.bf", tools[1], name], here)
    less = r.choice(sorted(needs)); acts = {f.name for f in functions([t[:2] for t in tried]) if less in effects(f.body, f, False)}; done = build(sorted(needs - {less}), "less"); told_ = (done.stdout + done.stderr).decode(errors="replace")
    if not done.returncode or (here / "less").exists() or "E_CAPABILITY" not in told_ or acts - set(re.findall(r"[\w.]*\w", told_)): raise Wrong(f"native: built without --allow {less}, which {sorted(acts)} need: exit {done.returncode}, {told_[:300]}")
    if (done := build([*sorted(needs), *["proc"] * proc], "own")).returncode: raise Wrong(f"native build: exit {done.returncode} {(done.stdout + done.stderr)[-300:]}")
    (here / "own").chmod(0o755); asks = ""
    for i, (f, args, lines, code, before, after) in enumerate(tried):
        for name, files in (("", before.files), ("after", {**after.files, **({"mark": b""} if after.marked else {})})):
            if linux or not name: (place := here / f"d{i}{name}").mkdir(); [(place / p).write_bytes(b) for p, b in files.items()]
        out = "".join(x + "\n" for x in lines); count["on real files"] += 1
        if linux: (here / f"d{i}out").write_text(out); asks += f"act {i} {'x' * (i + 1)} '{f'3:{code}' if code else '0:'}'\n"; continue
        place = here / f"d{i}"; run = sh(["../own", "x" * (i + 1)], place); left = {p.name: p.read_bytes() for p in place.iterdir()}; marked = left.pop("mark", None) is not None
        got = run.stdout.decode(errors="replace"), run.stderr.decode(errors="replace").split(":")[0], run.returncode, left, marked; wanted = out, code or "", 3 if code else 0, after.files, after.marked
        if got != wanted: raise Wrong(f"native: {told((f, args))} {'with' if proc else 'without'} --allow proc: {next(f'{a!r} and not {b!r}' for a, b in zip(got, wanted) if a != b)[:600]}")
    if linux: (here / "ask").write_text(ACT + asks + "echo ran\n")
    return count


# What the container asks a program that acts, for each call: in a copy of its files, which must then be as they have to be afterwards.
ACT = """n=${PWD##*/}; act() { t=/tmp/$n-$1; cp -r d$1 $t && cd $t && /w/$n/own "$2" > $t.out 2> $t.err; e=$?; cd /w/$n; said=; read -r said < $t.err
  [ "$e:${said%%:*}" = "$3" ] || echo "$n call $1: exit $e, $said instead of $3"; cmp -s $t.out d$1out || echo "$n call $1 prints $(head -c 300 $t.out | tr '\\n' ' ')"; diff -r $t d$1after > $t.err || echo "$n call $1 leaves other files: $(head -c 300 $t.err | tr '\\n' ' ')"; }
"""


def mocked(tried, made, bytes_, here, seed):
    """Both interpreters, with everything outside mocked: what is printed, the result, and then what is in the files."""
    look_ = "(str_concat ".join([""] + [f'(str_concat "{p}=" (match (fs_read "{p}") ((_) "-") ((b) (@{bytes_} b)))) ' for p in PATHS]) + '""' + ")" * len(PATHS); files = lambda w: "".join(f"{p}={shown('Y', w.files[p]) if p in w.files else '-'}" for p in PATHS)
    source = rows(tried, made) + f"\nfn files()->S eff(fs.read):{look_}\n" + "".join(f"test a{i} eff(io.out) {t[4].mocks()}:(let ((x (@r{i}))) (do (emit x) (emit (@files))))\n" for i, t in enumerate(tried))
    (here / "p.bfc").write_text(source); said = both("assemble", "p.bfc", "@.bf", here=here, out="bf")
    if "program_id" not in said: raise Wrong(f"a program that acts is refused: {json.dumps(said)[:300]}")
    ran = {t["name"]: t for t in both("run", "@.bf", "--allow-io", "--max-steps", "1000000", here=here)["tests"]}
    for i, (f, args, lines, code, _, after) in enumerate(tried):
        got = ran[f"a{i}"]; wanted = "".join(x + "\n" for x in [*lines, *([] if code else [files(after)])]); stopped = got.get("diagnostic", {}).get("code")
        if (got.get("output") or "", stopped) != (wanted, code): raise Wrong(f"both interpreters: {told((f, args))} gives {got.get('output')!r}, {stopped} and not {wanted!r}, {code}")
    return spelled(source, functions([t[:2] for t in tried]), seed, here, ran) if int(seed.split("/")[1]) % 4 == 2 else collections.Counter()


def byte_alias():
    """Keep the original invalid literal and the computed byte, in both commands."""
    for build in ("(list I {})", "(list_push (list_new I) {})"):
        for value in ("v", "(let ((x v)) x)"):
            for command in (FREE, RUST):
                with tempfile.TemporaryDirectory(prefix="byte-alias-") as d:
                    here = pathlib.Path(d)
                    for computed in (False, True):
                        item = f"(w+ {value} 0)" if computed else value
                        src = f'!bf2 alias\nfn f()->Bytes:(let ((v 4611686018427387903)) (u8_list_to_bytes {build.format(item)}))\ntest low:(assert (== (@f) b"ff"))\n'
                        (here / "t.bfc").write_text(src)
                        r = reply(command, "build-total", "t.bfc", "t.bf", here=here)
                        if not computed:
                            if r["success"] is not False or [x["code"] for x in r["diagnostics"]] != ["E_COMPACT_SYNTAX"] or (here / "t.bf").exists():
                                raise Wrong(f"byte alias accepted or misdiagnosed: {command} {r}")
                        elif not (r["success"] and r["total_proven"] and (here / "t.bf").is_file()):
                            raise Wrong(f"computed byte: {command} {r}")
                        else:
                            ran = reply(command, "run", "t.bf", here=here)
                            if not ran["success"] or [(t["name"], t["status"]) for t in ran["tests"]] != [("low", "passed")]:
                                raise Wrong(f"computed byte value: {command} {ran}")


def entry_trap():
    """A guaranteed trap used to leave the guest proving an inlined formatter for minutes.
    This extra guest regression checks the permission scan too. The ordinary paired cases still run below."""
    fns = functions(Acts("59eccdb5bc/17").calls)
    with tempfile.TemporaryDirectory(prefix="entry-trap-") as d:
        here = pathlib.Path(d)
        kept = [f for f in fns if f.name in {"f0", "f1", "f2", "f3", "f4", "f5", "f9", "f10"}]
        (here / "g.bfc").write_text("\n".join(["!bf2 guards", *map(declare, kept)]) + "\n")
        reply(FREE, "assemble", "g.bfc", "g.bf", here=here)
        ids = reply(FREE, "inspect", "g.bf", here=here)["aliases"]
        guard = "--guard=fs.read=" + ids["f1"].lstrip("#")
        done = sh([FREE, "build-total", "g.bfc", "out.bf", guard, "--json", "--full"], here, 90)
        result = json.loads(done.stdout)
        got = sorted((d["code"], d.get("alias", "")) for d in result["diagnostics"])
        expected = [("E_EFFECT_UNGUARDED", "f0"), *(("E_TOTAL_UNPROVEN_EFFECT_FN", x) for x in ("f0", "f1", "f10"))]   # f5 was refused too until the prover followed it: nothing in f2 to f5 can stop
        if done.returncode != 1 or result["success"] is not False or (here / "out.bf").exists() or got != expected:
            raise Wrong(f"entry trap: wrong refusals or wrote a module: {got}")


def formatter_guard():
    """Keep the original generated program and its permission omissions under a bounded guest check."""
    fns = functions(Acts("3eb40b30fb/143").calls)
    names = {"f0", "f1", "f2", "f3", "f4", "f6", "f7", "f13", "f14", "f15"}
    kept = [f for f in fns if f.name in names]
    with tempfile.TemporaryDirectory(prefix="formatter-guard-") as d:
        here = pathlib.Path(d)
        (here / "g.bfc").write_text("\n".join(["!bf2 guards", *map(declare, kept)]) + "\n")
        reply(FREE, "assemble", "g.bfc", "g.bf", here=here)
        ids = {k: v.lstrip("#") for k, v in reply(FREE, "inspect", "g.bf", here=here)["aliases"].items()}
        pairs = (("fs.read", "f4"), ("io.out", "f2"), ("io.out", "f14"), ("net", "f2"), ("net", "f13"), ("rand", "f4"))
        guards = sorted(f"--guard={e}={ids[f]}" for e, f in pairs)
        done = sh([FREE, "build-total", "g.bfc", "g2.bf", *guards, "--json", "--full"], here, 90)
        result = json.loads(done.stdout)
        ds = result["diagnostics"]
        got = sorted((x["code"], x.get("alias", "")) for x in ds)
        expected = [("E_EFFECT_UNGUARDED", "f0"), ("E_EFFECT_UNGUARDED", "f15"),
                    ("E_TOTAL_UNPROVEN_EFFECT_FN", "f0"), ("E_TOTAL_UNPROVEN_EFFECT_FN", "f2")]
        missing = {(re.search(r"performs ([a-z.]+),", x["message"])[1], x["node_id"])
                   for x in ds if x["code"] == "E_EFFECT_UNGUARDED"}
        if (done.returncode != 1 or result["success"] is not False or (here / "g2.bf").exists()
                or got != expected or missing != {("io.out", ids["f0"]), ("net", ids["f15"])}):
            raise Wrong(f"formatter: wrong refusals or wrote a module: {got}, {missing}")


def direct_and_fold():
    """Both commands refuse the fold. Both must still prove the direct caller in the same trial."""
    seed = "141130f531/159"
    fns = [f for f in functions(Chance(seed).calls) if f.name in ("f2", "f3", "f4")]
    if len(fns) != 3: raise Wrong("missing fold attribution fixture")
    with tempfile.TemporaryDirectory(prefix="step-owner-") as d:
        here = pathlib.Path(d)
        (here / "t.bfc").write_text("\n".join(["!bf2 proofs", *map(declare, fns)]) + "\n")
        helper = "__comb.fold.f2.i.b.L_i__i"
        if helper_owners(fns, here, {helper}) != {helper: {"f4"}}:
            raise Wrong("a direct call was blamed for the fold")
        # Missing helper evidence cannot license dropping any program from the comparison.
        try: helper_owners(fns, here, {helper + ".missing"})
        except Wrong as exc:
            if "no node for" not in str(exc): raise
        else: raise Wrong("a nonexistent helper was accepted")
        if prove(fns, here, seed)["proven"] != 2: raise Wrong("lost the direct proof")
        if (here / "t.bfc").read_text().splitlines()[1:] != [declare(f) for f in fns if f.name in ("f2", "f3")]:
            raise Wrong("the two proven functions must be f2 and f3")


def judged(fns, here, wanted, at=None):
    """A module whose last function everything is about. `wanted` is what stops it, or "" where it is true for every input: so says the judge, and so has the guest's strict gate. The last command in
    Rust may leave more open. `at` holds the arguments where it stops."""
    import judge
    last = fns[-1]; (here / "input.bfc").write_text("\n".join(["!bf2 proofs", *map(declare, fns)]) + "\n"); ids = set()
    # Which of several inputs the solver finds depends on its version, so the error is asked for where it has to come: 1.7.4 found a division by zero where 3.0.1 found the overflow.
    said = judge.decide(last); there = judge.decide(judge.pinned(last, at, None)) if wanted and at else said
    if said[0] != ("false" if wanted else "holds") or wanted and (there[0] != "false" or wanted not in there[1]): raise Wrong(f"{last.name}: the judge says {said}, {there} instead of {wanted or 'holds'}")
    for side, command in (("guest", FREE), ("host", RUST)):
        (image := here / f"{side}.bf").unlink(missing_ok=True); r = reply(command, "build-total", "input.bfc", image.name, here=here); ds = [d for d in r["diagnostics"] if d["severity"] == "error"]
        if r["success"] is not (not ds) or image.exists() is not r["success"] or {d["alias"] for d in ds} - {last.name}: raise Wrong(f"{side}: a stale or wrong verdict: {json.dumps(r)[:400]}")
        codes = [d["code"] for d in ds]
        if wanted and (codes != ["E_COUNTEREXAMPLE"] or ds[0]["details"].get("underlying_code") != wanted or at and ds[0]["details"].get("counterexample") != at): raise Wrong(f"{side}: lost {wanted}: {json.dumps(ds)[:400]}")
        if not wanted and codes and (side == "guest" or codes != ["E_TOTAL_UNPROVEN"]): raise Wrong(f"{side}: refused what is true for every input: {codes}")
        if not ds: ids.add(r["program_id"])   # the files may name different ways to the same proof
    if len(ids) > 1: raise Wrong("the two commands build different programs")


def projected_inputs():
    """eac1b3fab1/265. Two calls that differ only in an argument that the callee ignores give the same, and one that it reads makes them differ."""
    call = lambda f, *v: Node("call", "I", list(v), f); less = lambda a, b: do("/", num(9), do("+", num(1), do("-", a, b)))
    with tempfile.TemporaryDirectory(prefix="call-inputs-") as d:
        for op in ("%", "/"):
            for operand, second, wanted in (("$0", 1, ""), ("$0", 0, ""), ("$1", 1 if op == "%" else 2, "E_DIV_ZERO")):   # 0 % 2 - 1 % 2 and 0 / 2 - 2 / 2 are -1
                step, outer = Fn("step", ["I", "I"], "I"), Fn("outer", ["I"], "I"); step.body = do(op, var(operand), num(2))
                outer.body = less(call(step, var("$0"), num(0)), call(step, var("$0"), num(second))); judged([step, outer], pathlib.Path(d), wanted)


def inlined_guards():
    """1c54b156b4/6. Two equal calls of a function with branches give the same, whichever branch it is. Keep the checked division in the postcondition and the two real traps."""
    x = lambda: var("$0"); far = -9223372036854775807; case = lambda end: Node("case", "I", [x(), x(), x(), x(), num(end)], [[1], [2], [3]])
    branches = Node("if", "I", [do("==", num(1), x()), x(), Node("if", "I", [do("==", x(), num(2)), x(), Node("if", "I", [do("==", num(3), x()), x(), num(far)])])])
    divides = Node("let", "B", [do("/", x(), var("$ret")), Node("const", "B", a=True)], "x"); nonzero = do("!=", var("$ret"), num(0))
    with tempfile.TemporaryDirectory(prefix="inlined-guards-") as d:
        for body, post, add, second, wanted in ((case(far), divides, 1, x(), ""), (branches, divides, 1, x(), ""), (case(4), divides, 1, x(), ""), (case(far), nonzero, 1, x(), ""),
                                                (case(far), divides, 0, x(), "E_DIV_ZERO"), (case(far), divides, 1, num(3), "E_OVERFLOW")):
            pick, outer = Fn("pick", ["I"], "I"), Fn("outer", ["I"], "I"); pick.body, pick.post = body, post
            outer.body = do("/", num(9), do("+", num(add), do("-", Node("call", "I", [x()], pick), Node("call", "I", [second], pick))))
            judged([pick, outer], pathlib.Path(d), wanted, [MIN])


def sampled_fold():
    """A sampled caller can depend on a step that was too slow as a separate root."""
    seed = "3d777068b2/236"
    fns = functions(Chance(seed).calls)
    roots = [f for f in fns if quick(f, seed)]
    if {f.name for f in fns if f not in roots} != {"f3"} or not any(f.name == "f4" for f in roots):
        raise Wrong("lost the unsampled step or its caller")
    if len(fns) != 14 or functions([(f, ()) for f in roots]) != fns:
        raise Wrong("sampled roots do not recover the original declarations")
    with tempfile.TemporaryDirectory(prefix="sampled-fold-") as d:
        here = pathlib.Path(d)
        (here / "cut.bfc").write_text("\n".join(["!bf2 proofs", *map(declare, roots)]) + "\n")
        for command in (FREE, RUST):
            for op in ("assemble", "build-total"):
                result = reply(command, op, "cut.bfc", "cut.bf", here=here)
                if (result["success"] is not False or result.get("program_id") or (here / "cut.bf").exists()
                        or not any(x["code"] == "E_NAME" and x.get("alias") == "__comb.fold.f3.y.i."
                                   for x in result["diagnostics"])):
                    raise Wrong(f"{op} failed to reject a missing fold step")
        count = prove(roots, here, seed)
        kept = [declare(f) for f in fns if f.name in ("f0", "f1", "f2", "f3", "f5", "f6", "f7", "f12")]
        if count["proven"] != 8 or (here / "t.bfc").read_text().splitlines()[1:] != kept:
            raise Wrong("lost proof comparison coverage after restoring the step")


def late_proof():
    """Of what goes wrong with a proof, only the time limit is counted, also for programs with the clock and random numbers in them."""
    global prove
    kept, said = prove, ""
    def prove(left, here, seed): raise Wrong(said)
    try:
        for said, counted in (("cli build-total: no end after 60 seconds", True), ("release build-total: no end after 60 seconds", True),
                              ("cli assemble: no end after 60 seconds", False), ("build-total: BAIFAI says True, Rust says False: []", False),
                              ("FALSE PROOF of f0: (@f0 0) gives E_DIV_ZERO", False), ("cli build-total: no reply, exit -9: ", False)):
            try: found = chance([], None, "", "")["proofs without an end"] == 1
            except Wrong as wrong:
                if str(wrong) != said: raise
                found = False
            if found != counted: raise RuntimeError(f"a proof check that says {said!r} is {'counted' if found else 'not counted'}")
    finally: prove = kept


def late_permission():
    """When permissions are compared, only the frozen command may run out of time or memory. Ours has to answer, and every other reply is compared."""
    global reply
    kept, fns = reply, functions(Acts("485e6d47b2/66").calls); empty = {"code": "E_RESOURCE", "message": "memory exceeded 8192 MiB"}
    def late(): raise Wrong("release build-total: no end after 20 seconds")
    # The third number chooses the permissions: with 17 none is missing. The fourth is how many seconds ours takes.
    cases = ((RUST, {"success": False, "diagnostics": [empty]}, True), (RUST, late, True), (FREE, {"success": False, "diagnostics": [empty]}, False), (FREE, late, False),
             (FREE, {"success": False, "diagnostics": [empty]}, False, 17), (RUST, {"success": False, "diagnostics": [empty]}, True, 17), (RUST, late, True, 0, 600),
             (RUST, {"success": True, "diagnostics": []}, False), (RUST, {"success": True, "diagnostics": [empty]}, False),
             (RUST, {"success": False, "diagnostics": [empty, {"code": "E_TOTAL_UNPROVEN", "message": ""}]}, False))
    now = time.monotonic
    for command, answer, counted, *more in cases:
        chosen, spent = [*more, 0, 0][:2]
        def reply(c, *args, here, seconds=60):
            if c == command and args[0] == "build-total": return answer() if callable(answer) else answer
            said = kept(c, *args, here=here, seconds=seconds)
            if args[0] == "build-total": time.monotonic = lambda: now() + spent
            return said
        with tempfile.TemporaryDirectory(prefix="late-permission-") as d:
            try: found = (permitted(fns, pathlib.Path(d), random.Random(chosen)) or {}).get("proofs without an end") == 1
            except Wrong: found = False
            finally: reply, time.monotonic = kept, now
        if found != counted: raise RuntimeError(f"{command.parent.name} says {'nothing in time' if callable(answer) else answer}: that is {'counted' if found else 'not counted'}")


def shared_step():
    """Both folds must be named even if they share a single generated helper."""
    fns = {f.name: declare(f) for f in functions(Edge("3eb40b30fb/244").calls)}
    for pair in (("f14", "f15", "f16", "f17"), ("f16", "f17", "f14", "f15")):
        with tempfile.TemporaryDirectory(prefix="shared-step-") as d:
            here = pathlib.Path(d)
            source = "\n".join(["!bf2 proofs", *(fns[n] for n in pair), "fn outer([I])->I:(@f17 $0)"]) + "\n"
            (here / "t.bfc").write_text(source)
            result = reply(FREE, "build-total", "t.bfc", "t.bf", here=here)
            ds = result["diagnostics"]
            got = sorted((x["code"], x.get("alias", ""), x.get("coord", {}).get("op", "")) for x in ds)
            if (result["success"] is not False or (here / "t.bf").exists()
                    or got != [("E_TOTAL_UNPROVEN", f, "call") for f in ("f15", "f17")]
                    or sum(x.get("details", {}).get("callers_blocked", 0) for x in ds) != 1):
                raise Wrong(f"shared step: {ds}")
            for bad in ("-1", "1001"):
                (here / "t.bfc").write_text(source.replace("fold $0 0 @f16", f"fold $0 {bad} @f16"))
                result = reply(FREE, "build-total", "t.bfc", "t.bf", here=here)
                if result["success"] is not False or (here / "t.bf").exists() or not any(
                        x["code"] == "E_COUNTEREXAMPLE" for x in result["diagnostics"]):
                    raise Wrong(f"shared step: invalid start {bad}: {result}")


def permitted(fns, here, r):
    """An effect has to be declared, and under --guard it may stand only in the functions that are named for it."""
    f = r.choice([f for f in fns if f.eff]); kept = f.eff; f.eff = kept - {r.choice(sorted(kept))}; text = "\n".join(["!bf2 guards", *map(declare, fns)]) + "\n"; f.eff = kept
    (here / "u.bfc").write_text(text); said = both("assemble", "u.bfc", "@.u.bf", here=here)
    if [d["code"] for d in said.get("diagnostics", [])][:1] != ["E_EFFECT"]: raise Wrong(f"{f.name} needs {sorted(kept)} and declares one less: {json.dumps(said)[:300]}")
    fns = [f for f in fns if all(forks(g) <= 8 for g in functions([(f, ())]))]; (here / "g.bfc").write_text("\n".join(["!bf2 guards", *map(declare, fns)]) + "\n")
    if "program_id" not in reply(FREE, "assemble", "g.bfc", "g.bf", here=here): return
    ids = {k: v.lstrip("#") for k, v in reply(FREE, "inspect", "g.bf", here=here)["aliases"].items()}; does = {(e, ids[f.name]) for f in fns for e in effects(f.body, f, False)}
    if not does: return
    guards = {g for g in [*sorted(does), *((r.choice(ALL), ids[r.choice(fns).name]) for _ in range(3))] if r.random() < .6}; limited = {e for e, _ in guards}; wanted = {(e, i) for e, i in does if e in limited} - guards
    # Both commands prove the body before checking permissions. Share one bounded wait. Ours has to answer in it, and
    # rightly. The frozen one follows each way through a function to its end and runs out of time or memory on a few small
    # programs (485e6d47b2/66 and /122): these are counted as proofs without an end. Whatever else it says is compared.
    deadline = time.monotonic() + 600
    for c in (FREE, RUST):
        left = max(1, int(deadline - time.monotonic()))   # ours comes first and may use it all
        try: said = reply(c, "build-total", "g.bfc", "g2.bf", *(f"--guard={e}={i}" for e, i in sorted(guards)), here=here, seconds=left)
        except Wrong as slow:
            if c == RUST and re.search(r"build-total: no end after \d+ seconds$", str(slow)): return collections.Counter({"proofs without an end": 1})
            raise
        if said["success"] is False and [d["code"] for d in said["diagnostics"]] == ["E_RESOURCE"]:   # not an answer, also where nothing is to be refused
            if c == RUST: return collections.Counter({"proofs without an end": 1})
            raise Wrong(f"{c.parent.name}: no answer about permissions: {said['diagnostics'][0]['message']}")
        got = {(re.search(r"performs ([a-z.]+),", d["message"])[1], d["node_id"]) for d in said["diagnostics"] if d["code"] == "E_EFFECT_UNGUARDED"}
        if got != wanted: raise Wrong(f"{c.parent.name}: under {sorted(guards)} refused are {sorted(got)} and not {sorted(wanted)}")
        if said["success"] and {(g["effect"], g["node_id"]) for g in said.get("guarded", [])} != does & guards: raise Wrong(f"{c.parent.name}: under {sorted(guards)} it names as permitted {said.get('guarded')} and not {sorted(does & guards)}")


# ---- the other languages that `bindgen` writes: the answers of `run`, and a stop where `run` stops ----
WHY = {"E_DIV_ZERO": r"division by zero|(div|mod) by zero", "E_OVERFLOW": "overflow", "E_PRECONDITION": "contract", "E_POSTCONDITION": "contract"}   # of any other code: a measure that did not go down
JS = """import { createBaifaiGuest } from "./gen/ktr_guest.mjs";
const g = createBaifaiGuest(), hex = (s) => Buffer.from(s).toString("hex"), out = [hex(g.all())];
for (const i of [STOPS]) { try { out.push("no stop: " + g.one(BigInt(i))); } catch (x) { out.push(x.message); } }
process.stdout.write(out.join("|"));
"""
STOP = "#include <setjmp.h>\nextern jmp_buf back; extern const char *reason;\n#define KTR_ON_STOP(why) (reason = (why), longjmp(back, 1))\n"
C = r"""#include <stdio.h>
#include "gen/ktr_abi.h"
jmp_buf back; const char *reason; static const int stops[] = {STOPS -1};
int main(void) {
  if (setjmp(back)) printf("stopped: %s", reason); else { ktr_val_t v = ktr_all(); for (uint32_t i = 0; i < v.len; i++) printf("%02x", ((const unsigned char *)v.ptr)[i]); }
  for (volatile int i = 0; stops[i] >= 0; i++) { ktr_arena_reset(); if (setjmp(back)) printf("|%s", reason); else { ktr_one(ktr_mk_i64(stops[i])); printf("|no stop"); } }
  return 0; }
"""
GO = """package main
import ("fmt"; "x/gen")
func try(f func() string) (said string) { defer func() { if r := recover(); r != nil { said = fmt.Sprint(r) } }(); return f() }
func main() {
	fmt.Print(try(func() string { return fmt.Sprintf("%x", ktrguest.Ktr_all().S) }))
	for _, i := range []int64{STOPS} { fmt.Print("|" + try(func() string { ktrguest.Ktr_one(ktrguest.VI64(i)); return "no stop" })) }
}
"""


def elsewhere(tried, wanted, stops, here, all_three):
    """The same functions as JavaScript, and for `all_three` also as C and Go, as far as this system can run them."""
    (here / "m.bfc").write_text(program(tried, False)); numbers = "".join(f"{i}, " for i, _ in stops); node, go = shutil.which("node"), shutil.which("go"); ran = []
    if "program_id" not in (said := reply(FREE, "assemble", "m.bfc", "m.bf", here=here)): raise Wrong(f"without its tests the program is refused: {json.dumps(said)[:300]}")
    if (said := reply(FREE, "bindgen", "m.bf", "--targets", "js,c11,go", "--out", "gen", here=here)).get("success") is False or said.get("left_out"): raise Wrong(f"bindgen: {json.dumps(said)[:400]}")
    (here / "run.mjs").write_text(JS.replace("STOPS", numbers)); (here / "stop.h").write_text(STOP); (here / "main.c").write_text(C.replace("STOPS", numbers)); ways = [("js", [], [node, "run.mjs"], here)] if node else []
    if all_three:
        (here / "go/gen").mkdir(parents=True); shutil.copy(here / "gen/ktr_guest.go", here / "go/gen/"); (here / "go/go.mod").write_text("module x\n\ngo 1.21\n"); (here / "go/main.go").write_text(GO.replace("STOPS", numbers))
        ways += [("c", ["cc", "-O1", "-w", "-std=c11", "-include", "stop.h", "main.c", "gen/ktr_guest.c", "-o", "c"], ["./c"], here)] if shutil.which("cc") else []
        ways += [("go", [go, "build", "-o", "../g", "."], ["../g"], here / "go")] if go else []
    for name, make, args, place in ways:
        if make and (done := sh(make, place)).returncode: raise Wrong(f"{name}: what bindgen writes can't be built: {(done.stdout + done.stderr)[-500:].decode(errors='replace')}")
        done = sh(args, place); all_, *each = done.stdout.decode(errors="replace").split("|"); ran.append(name)
        if done.returncode or not re.fullmatch("([0-9a-f]{2})*", all_): raise Wrong(f"{name}: exit {done.returncode}, {all_[:200]} {done.stderr[-300:].decode(errors='replace')}")
        if (got := bytes.fromhex(all_).decode(errors="replace")) != wanted: raise Wrong(f"{name}: {line(got, wanted, tried)}")
        for (i, t), x in zip(stops, each):
            if not re.search(WHY.get(t[3], "measure|[fl]dec"), x): raise Wrong(f"{name}: call {i}, {told(t)[:300]}: {x[:200]} instead of {t[3]}")
        if len(each) != len(stops): raise Wrong(f"{name}: {len(each)} answers instead of {len(stops)}")
    return collections.Counter({f"in {name}": 1 for name in ran})


def script(stops):
    """What the container asks one program, in its folder: a line for each wrong answer, and `ran` at the end."""
    each = 'n=${PWD##*/}; ask() { ./linux "$1" > /dev/null 2> /tmp/$n; e=$?; read -r said < /tmp/$n; case "$e:$said" in "3:$2:"*) ;; *) echo "$n call $3: exit $e, $said instead of $2";; esac; }\n'
    return (each + "./linux > /tmp/$n; e=$?; cmp -s /tmp/$n wanted || echo \"$n exit $e, other answers: $(diff /tmp/$n wanted | head -4 | cut -c1-300 | tr '\\n' ' ')\"\n"
            + "".join(f"ask {'x' * (i + 1)} {t[3]} {i}\n" for i, t in stops) + "echo ran\n")


def container(place, jobs):
    """Runs all programs below this folder on Linux: how many ran, and what they said that is wrong."""
    done = subprocess.run(["docker", "run", "--rm", "--platform", "linux/amd64", "--network", "none", "--pull", "never", "--user", "1000:1000", "-v", f"{place}:/w:ro", "-w", "/w", "--entrypoint", "/bin/sh", gate.IMAGE,
                           "-c", f"ls | xargs -P {jobs} -I N sh -c 'cd /w/N && sh ./ask'"], stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace")
    said = done.stdout.splitlines(); return said.count("ran"), [x for x in said if x != "ran"] if said else [f"- {done.stderr[-500:]}"]


def in_time(fns, here, seed):
    """What `prove` finds. Both provers follow each way through a function to its end, so a few small programs take minutes:
    evolution/ledger/2026-12-27-two-ways-that-meet-are-walked-twice.md. These are counted, and many of them are a fault."""
    try: return prove(fns, here, seed)
    except Wrong as slow:
        if re.search(r"build-total: no end after \d+ seconds$", str(slow)): return collections.Counter({"proofs without an end": 1})
        raise


def helper_owners(left, here, helpers):
    """Follow the actual generated node. A direct call to a step has no edge to the fold."""
    if not helpers: return {}
    built = both("assemble", "t.bfc", "@.owners.bf", here=here, out="owners.bf")
    if not built.get("program_id"): raise Wrong("refusal attribution: no comparison module")
    graph = both("graph", "@.owners.bf", here=here)
    if graph.get("program_id") != built["program_id"] or graph["partial"]:
        raise Wrong("refusal attribution: stale or incomplete graph")
    ids = graph["aliases"]
    users = collections.defaultdict(set)
    for node in graph["nodes"]:
        for dep in node["dependencies"]: users[dep].add(node["node_id"])
    owners = {}
    for name in helpers:
        if name not in ids: raise Wrong(f"refusal attribution: no node for {name}")
        seen, pending = set(), [ids[name]]
        while pending:
            ident = pending.pop()
            if ident not in seen:
                seen.add(ident)
                pending.extend(users[ident])
        owners[name] = {f.name for f in left if ids[f.name] in seen}
        if not owners[name]: raise Wrong(f"refusal attribution: no caller of {name}")
    return owners


def blamed(d):
    """Whose fault a refusal is. It names the function where the failure shows: with a broken precondition that is the callee, and the one that called it so comes before it in the witness."""
    stack = d.get("witness", {}).get("call_stack", []); return stack[-2]["alias"] if d.get("details", {}).get("underlying_code") == "E_PRECONDITION" and len(stack) > 1 else d.get("alias") or ""


def accepted(command, side, left, here):
    """The functions that a command's strict gate accepts. All that need a refused one fall with it."""
    while left:
        (here / "t.bfc").write_text("\n".join(["!bf2 proofs", *map(declare, left)]) + "\n"); said = reply(command, "build-total", "t.bfc", f"{side}.t.bf", here=here)
        if said["success"]: break
        named = set(map(blamed, said["diagnostics"])); owners = helper_owners(left, here, {name for name in named if name.startswith("__comb.")})
        gone = {f.name for f in left if any(g.name in named for g in functions([(f, ())]))}.union(*(owners[name] for name in named if name in owners))
        if not gone: raise Wrong(f"build-total: refused, but no function is named: {json.dumps(said)[:600]}")
        left = [f for f in left if f.name not in gone]
    return left


def blamed_caller():
    """Only the one that breaks a precondition, and who needs it, may fall. The callee stays and gets judged."""
    x = lambda: var("$0"); inner, outer, far = (Fn(n, ["I"], "I") for n in ("inner", "outer", "far")); inner.pre, inner.body = do(">", x(), num(0)), do("neg", x())
    outer.body, far.body = Node("call", "I", [x()], inner), Node("call", "I", [num(7)], outer)
    with tempfile.TemporaryDirectory(prefix="blamed-caller-") as d:
        for side, command in (("a", FREE), ("b", RUST)):
            if (kept := [f.name for f in accepted(command, side, [inner, outer, far], pathlib.Path(d))]) != ["inner"]: raise Wrong(f"a broken precondition: {side} keeps {kept}")


def prove(left, here, seed):
    """What the strict gate accepts of these functions, and whether it is true. tests/judge.py judges that for every input, without a prover. What the last command in Rust
    accepted must not be lost, except where the judge says that no input meets the precondition of a function or of one that it calls: 2.2.0 knew that of few. That it refuses
    something is no fault of ours: it knows none of the rules that are newer. Where the judge has no answer either, thousands of inputs must not break the function."""
    # Sampling selects roots. The verifier and the graph which attributes
    # generated helpers must both receive the complete original definitions.
    # A cheap call can fold over an expensive step, even on an empty input.
    import judge   # which takes the language's model from here
    left = functions([(f, ()) for f in left]); old, ours = accepted(RUST, "b", left, here), accepted(FREE, "a", left, here); count = collections.Counter(proven=len(ours))
    def never(f): g = Fn("never", f.params, "B"); g.body, g.pre, g.post = Node("const", "B", a=False), f.pre, Node("var", "B", a="$ret"); return bool(f.pre) and judge.decide(g)[0] == "holds"
    gone = [f for f in old if f not in ours]; empty = [f for f in gone if any(map(never, functions([(f, ())])))]; count["refused, and no input is allowed"] += len(empty)
    if empty: print(f"{seed}: 2.2.0 accepted {', '.join(f.name for f in empty)}. Refused now, and no input is allowed there", flush=True)
    if lost := [f.name for f in gone if f not in empty]: raise Wrong(f"build-total: refused only by the BAIFAI prover: {lost}")
    for f in ours:
        if found := refute(f, seed): raise Wrong(f"FALSE PROOF of {f.name}: {told((f, found[0]))} gives {found[1]}")
        said, why = judge.decide(f)
        if said == "false": raise Wrong(f"FALSE PROOF of {f.name}: {why}")
        if said == "open" and f not in old:   # nobody but the prover says that it is true. Few may stay like that, and each is named
            if found := refute(f, f"{seed}/again", 5000): raise Wrong(f"FALSE PROOF of {f.name}: {told((f, found[0]))} gives {found[1]}")
            count["taken on the word of the prover"] += 1; print(f"{seed}: only the prover says that {f.name} is true. The judge: {why}", flush=True)
        count["true for every input" if said == "holds" else "left open by the judge"] += 1; count["beyond the prover of 2.2.0"] += f not in old
    for f in left:
        if f in ours: continue
        found, said = refute(f, seed), judge.decide(f)[0]   # the judge's own control: what the model breaks it must not call true
        if found and said == "holds": raise Wrong(f"tests/judge.py says that {f.name} is true, and {told((f, found[0]))} gives {found[1]}")
        count["refused, and wrong for an input" if found or said == "false" else "refused, and true for every input" if said == "holds" else "refused, and open"] += 1
    return count


def chance(calls, here, seed, linux):
    """What the strict gate accepts of functions with the clock and random numbers in them."""
    return collections.Counter(programs=1) + (collections.Counter() if linux else in_time([f for f in functions(calls) if quick(f, seed)], here, seed))


def told(t): return f"(@{' '.join([t[0].name, *map(lit, t[0].params, t[1])])})"


def line(got, wanted, tried):
    good = [t for t in tried if t[3] is None]; a, b = got.split("\n"), wanted.split("\n")
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y: j = max(0, next((j for j, (c, d) in enumerate(zip(x, y)) if c != d), min(len(x), len(y))) - 30); return f"line {i} is {x[j:j + 160]!r} and not {y[j:j + 160]!r}" + (f", {told(good[i])[:600]}" if len(b) == len(good) + 1 else "")
    return f"{len(a)} lines and not {len(b)}"


def smaller(calls, fails, seconds=120):
    """Cuts a failing program down, as long as it still fails."""
    end = time.time() + seconds
    for i in range(len(calls)):
        if fails([calls[i]]): calls = [calls[i]]; break
    for i, (f, args) in enumerate(calls):   # half of a long list, as often as that will do
        while len(args) == 1 and isinstance(args[0], tuple) and len(args[0]) > 1 and f.params[0][0] == "[":
            half = len(args[0]) // 2; found = next((part for part in (args[0][:half], args[0][half:]) if fails([*calls[:i], (f, (part,)), *calls[i + 1:]])), None)
            if found is None: break
            args = (found,); calls[i] = (f, args)
    changed = True
    while changed and time.time() < end:
        changed = False
        for f in functions(calls):
            for what in ("post", "pre"):
                old = getattr(f, what)
                if old:
                    setattr(f, what, None)
                    if fails(calls): changed = True
                    else: setattr(f, what, old)
            todo = [(f, "body", None)]
            while todo and time.time() < end:
                holder, name, i = todo.pop(0); node = getattr(holder, name) if i is None else holder.k[i]
                def set_(n):
                    if i is None: setattr(holder, name, n)
                    else: holder.k[i] = n
                zero = {"I": 0, "B": False, "S": "", "Y": b"", "U": None}.get(node.t if isinstance(node.t, str) else "", () if node.t[0] in "[{" else None)
                tries = [] if node.op in ("const", "var") else [k for k in node.k if k.t == node.t]
                if zero is not None and not (node.op == "const" and node.a == zero): tries = [Node("const", node.t, a=zero), *tries]
                if node.op == "const" and node.t == "I" and abs(node.a) > 9: tries += [Node("const", "I", a=1), Node("const", "I", a=int(node.a / 2))]
                for t in tries:
                    set_(t)
                    if fails(calls): changed = True; todo.insert(0, (holder, name, i)); break
                    set_(node)
                else: todo += [(node, "k", j) for j in range(len(node.k))]
    return calls


def one(job):
    """One program, in a folder of its own: (its seed, what is wrong, the counts, the source if somebody wants to see it)."""
    seed, small, linux = job; kind = (Make, Edge, Sweep, Acts, Make, Chance, Edge)[int(seed.split("/")[1]) % 7]
    with tempfile.TemporaryDirectory(prefix="engines-") as place:
        here = pathlib.Path(linux or place) / seed.split("/")[1]; here.mkdir()
        def attempt(calls):
            shutil.rmtree(here); here.mkdir()
            try:
                count = acted(calls, here, seed, linux) if kind is Acts else chance(calls, here, seed, linux) if kind is Chance else check(calls, here, seed, kind is Edge, linux)
                if count.get("proofs without an end"):
                    if small: return "proof check did not finish", count
                    print(f"{seed}: proof check did not finish", flush=True)
                return "native code for Linux: " + "; ".join(said) if small and linux and (said := container(here.parent, 1)[1]) else None, count
            except Wrong as e: return str(e), {}
            except (KeyError, TypeError) as e:
                if not small: raise
                return None, {}
        calls = kind(seed).calls; wrong, count = attempt(calls)
        # Changing the input cannot preserve a timeout reliably. Keep the original reproducer.
        if wrong and small and "no end after" not in wrong and "did not finish" not in wrong:
            first = " ".join(wrong.split()[:3]); calls = smaller(calls, lambda c: (w := attempt(c)[0]) is not None and " ".join(w.split()[:3]) == first); wrong = attempt(calls)[0] or wrong
        return seed, wrong, count, "\n".join(map(declare, functions(calls))) if kind in (Acts, Chance) else program(work_out(calls)) if wrong or small else ""


def begin(parent):
    """A worker ends when whoever started it does, also if that one was killed."""
    def watch():
        while os.getppid() == parent: time.sleep(1)
        os._exit(1)
    sys.setrecursionlimit(20000); threading.Thread(target=watch, daemon=True).start()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); ap.add_argument("-n", type=int, default=400); ap.add_argument("-s", default=""); ap.add_argument("--only", type=int); ap.add_argument("--linux", action="store_true")
    ap.add_argument("--jobs", type=int, default=8); ap.add_argument("--show", action="store_true"); a = ap.parse_args(); sys.setrecursionlimit(20000)
    a.s = a.s or subprocess.run(["git", "rev-parse", "--short=10", "HEAD^{tree}"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    # An offset past the largest multiplier of a bit once produced a literal larger than MAX.
    # Keep the input even when the tree and hence the random cases change.
    if a.only is None and not a.linux:
        byte_alias()
        entry_trap()
        formatter_guard()
        shared_step()
        direct_and_fold()
        sampled_fold()
        blamed_caller()
        projected_inputs()
        inlined_guards()
        late_proof()
        late_permission()
        # Keep the byte list hidden behind a local name and the inlined calls
        # whose literal remainders made the two safety checks disagree.
        for case in ("238608f343/243", "small-guard-check/11", "3eb40b30fb/244", "d1fa5b35db/145", "2a9ba3e1a2/386", "141130f531/159", "3d777068b2/236", "eac1b3fab1/265", "1c54b156b4/6", "e8a643e2e4/306"):
            seed, wrong, count, _ = one((case, False, ""))
            if wrong or count.get("refused") or count.get("proofs without an end"): sys.exit(f"{seed}: {wrong or dict(count)}")
    if a.linux and subprocess.run(["docker", "image", "inspect", gate.IMAGE], stdin=subprocess.DEVNULL, capture_output=True).returncode: return print("no container here, only GitHub's machines run this")
    with tempfile.TemporaryDirectory(prefix="engines-") as place:
        linux = place if a.linux else ""
        if a.only is not None:
            seed, wrong, count, source = one((f"{a.s}/{a.only}", True, linux)); print(source); sys.exit(f"{seed}: {wrong}" if wrong else print(dict(count)))
        total, bad = collections.Counter(), {}
        with cf.ProcessPoolExecutor(a.jobs, initializer=begin, initargs=(os.getpid(),)) as pool:
            for seed, wrong, count, source in pool.map(one, [(f"{a.s}/{i}", False, linux) for i in range(a.n)], chunksize=2):
                total.update(count)
                if wrong: bad[seed] = wrong; print(f"{seed}: {wrong}" + (f"\n{source}" if a.show else ""), flush=True)
        if linux:
            for p in pathlib.Path(place).iterdir():
                if (p / "ask").exists(): total["for Linux"] += 1
                else: shutil.rmtree(p)
            count, said = container(place, a.jobs); total["ran on Linux"] = count
            for x in said: bad.setdefault(f"{a.s}/{x.split()[0]}", x); print("native code for Linux:", x)
            if count < total["for Linux"]: sys.exit(f"only {count} programs ran on Linux")
    print(", ".join(f"{v} {k}" for k, v in total.items())); again = f"python3 -B tests/engines.py -s {a.s}{' --linux' * a.linux} --only {next(iter(bad)).split('/')[1]}" if bad else ""
    print(f"{len(bad)} of {a.n} programs are wrong somewhere" + (f"; the first, made smaller: {again}" if bad else "")); sys.exit(bool(bad) or total["refused"] > a.n // 20 or total["proofs without an end"] > max(1, a.n // 50) or total["taken on the word of the prover"] > max(1, total["proven"] // 2000) or total["left open by the judge"] > total["proven"] // 20)


if __name__ == "__main__": main()
