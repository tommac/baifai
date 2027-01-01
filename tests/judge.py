#!/usr/bin/env python3
"""The judge of the provers for small functions: an exact second opinion that shares nothing with BAIFAI.

    python3 -B tests/judge.py [SEED] [-n 60]     the judge itself, against the language's model in engines.py

A function becomes a Boolean circuit over all 2^64 values of each number, written from what the operators mean, and CaDiCaL says whether any input stops it or breaks its contract. No input: the claim holds.
An input: a candidate, which the model has to confirm, because what a call of itself or a round of a fold gives is only known by its contract. As in the prover, such a call may give anything that the contract
allows and its measure has to fall, so the judge checks the step and takes the principle of induction for granted. It knows numbers, truth values, tuples and sums,
and lists, maps, texts and bytes where the function writes them out. Others it leaves open.
An input that the model ran through is left out, and the question asked again.
It says nothing about the time and memory that a run takes, and it trusts CaDiCaL when that finds no input. A test harness, not part of the product."""
import argparse, collections, concurrent.futures as cf, functools, os, pathlib, random, shutil, subprocess, sys
from engines import Edge, Fn, Inj, LOOPS, Long, MAX, MIN, Node, Run, STRICT, Sweep, Trap, WORD, World, declare, do, inputs, num, var

W = 64
SHORT, UNKNOWN = 16, object()   # a list up to this length is known element by element. UNKNOWN stands for what depends on the input


@functools.cache
def solver():
    """CADICAL, the one on the PATH, or the one that comes with Lean."""
    places = [os.environ.get("CADICAL"), shutil.which("cadical"), *map(str, sorted(pathlib.Path.home().glob(".elan/toolchains/*/bin/cadical"), reverse=True))]
    if found := next((p for p in places if p and os.access(p, os.X_OK)), None): return found
    sys.exit("tests/judge.py needs CaDiCaL: brew install cadical, apt-get install cadical, or a Lean toolchain")


class Unsupported(Exception): pass


class Circuit:
    """Boolean gates with sharing. A literal is a number, its negation the minus; 1 is true. A word is a list of literals, the lowest bit first."""
    def __init__(self): self.n, self.cl, self.ands, self.xors = 1, [(1,)], {}, {}
    def new(self): self.n += 1; return self.n
    def word(self, w=W): return [self.new() for _ in range(w)]
    def and_(self, a, b):
        if a == -1 or b == -1 or a == -b: return -1
        if a == 1 or a == b: return b
        if b == 1: return a
        k = (a, b) if a < b else (b, a)
        if k not in self.ands: v = self.new(); self.ands[k] = v; self.cl += [(-v, a), (-v, b), (v, -a, -b)]
        return self.ands[k]
    def or_(self, a, b): return -self.and_(-a, -b)
    def xor(self, a, b):
        if a == 1: return -b
        if a == -1: return b
        if b == 1: return -a
        if b == -1: return a
        if a == b: return -1
        if a == -b: return 1
        s = 1
        if a < 0: a, s = -a, -s
        if b < 0: b, s = -b, -s
        k = (a, b) if a < b else (b, a)
        if k not in self.xors: v = self.new(); self.xors[k] = v; self.cl += [(-v, a, b), (-v, -a, -b), (v, -a, b), (v, a, -b)]
        return s * self.xors[k]
    def mux(self, c, a, b):
        if c == 1 or a == b: return a
        if c == -1: return b
        return self.or_(self.and_(c, a), self.and_(-c, b))
    def all(self, xs):
        r = 1
        for x in xs: r = self.and_(r, x)
        return r
    def any(self, xs): return -self.all([-x for x in xs])
    def const(self, v, w=W): return [1 if v >> i & 1 else -1 for i in range(w)]
    def add(self, a, b, c=-1):
        out = []
        for x, y in zip(a, b): t = self.xor(x, y); out.append(self.xor(t, c)); c = self.or_(self.and_(x, y), self.and_(t, c))
        return out, c
    def neg(self, a): return self.add([-x for x in a], self.const(0, len(a)), 1)[0]
    def eq(self, a, b): return self.all([-self.xor(x, y) for x, y in zip(a, b)])
    def ult(self, a, b):   # without a sign
        r = -1
        for x, y in zip(a, b): r = self.mux(self.xor(x, y), y, r)
        return r
    def slt(self, a, b): return self.ult(a[:-1] + [-a[-1]], b[:-1] + [-b[-1]])
    def wmux(self, c, a, b): return [self.mux(c, x, y) for x, y in zip(a, b)]
    def value(self, w):   # of a word without an unknown bit
        v = 0
        for i, x in enumerate(w):
            if abs(x) != 1: return None
            v |= (x == 1) << i
        return v - (1 << len(w)) if v >> len(w) - 1 else v
    def ext(self, a, w): return a + [a[-1]] * (w - len(a))
    def times(self, a, k, w):
        """a (signed) times the constant k in w bits."""
        a = self.ext(a, w); r = self.const(0, w); s = abs(k)
        for i in range(s.bit_length()):
            if s >> i & 1: r = self.add(r, [-1] * i + a[:w - i])[0]
        return self.neg(r) if k < 0 else r


class Meaning:
    """What the expressions of a function mean as circuits. I is a word, B a literal, U None, a tuple a tuple and a sum ("+", [which one it is], [what it holds]). Everything else is ("?", key): nothing is known
    of it but that the same key is the same value. What is asked of such a value is unknown too, and the same for the same question."""
    def __init__(self): self.c, self.traps, self.reads, self.known, self.items, self.maps, self.plain, self.either, self.sizes, self.uses = Circuit(), [], [], {}, {}, {}, {}, {}, {}, set()

    def fresh(self, t):
        if t == "I": return self.c.word()
        if t == "B": return self.c.new()
        if t == "U": return None
        if t[0] == "*": return tuple(map(self.fresh, t[1:]))
        if t[0] == "+":
            tags = [self.c.new() for _ in t[1:]]; self.c.cl += [tuple(tags), *((-a, -b) for i, a in enumerate(tags) for b in tags[:i])]; return "+", tags, [self.fresh(x) for x in t[1:]]
        return "?", ("new", self.c.new())

    def const(self, t, v):
        if t == "I": return self.c.const(v & WORD)
        if t == "B": return 1 if v else -1
        if t == "U": return None
        if t[0] == "*": return tuple(self.const(x, y) for x, y in zip(t[1:], v))
        if t[0] == "+": return "+", [1 if i == v.i else -1 for i in range(len(t) - 1)], [self.const(x, v.v) if i == v.i else self.zero(x) for i, x in enumerate(t[1:])]
        r = "?", ("const", t, repr(v)); self.plain[r] = v
        if (t == "Y" or t[0] == "[") and len(v) <= SHORT: self.items[r] = [self.const("I" if t == "Y" else t[1], x) for x in v]
        if t[0] == "{" and len(v) <= SHORT: self.maps[r] = [(self.const(t[1], x), t[1], self.const(t[2], y)) for x, y in v]
        return r

    def value(self, v, t):
        """What v is where no bit of it is unknown, or UNKNOWN."""
        if t == "U": return None
        if t == "B": return v == 1 if abs(v) == 1 else UNKNOWN
        if t == "I": x = self.c.value(v); return UNKNOWN if x is None else x
        if t[0] == "*": x = [self.value(*p) for p in zip(v, t[1:])]; return UNKNOWN if any(y is UNKNOWN for y in x) else tuple(x)
        if t[0] == "+":
            if any(abs(x) != 1 for x in v[1]): return UNKNOWN
            i = v[1].index(1); x = self.value(v[2][i], t[1 + i]); return UNKNOWN if x is UNKNOWN else Inj(i, x)
        if v in self.plain: return self.plain[v]
        if t[0] == "[" and v in self.items and v not in self.sizes: x = [self.value(y, t[1]) for y in self.items[v]]; return UNKNOWN if any(y is UNKNOWN for y in x) else tuple(x)
        return UNKNOWN

    def zero(self, t):
        """What stands for the value of a variant that a sum does not have."""
        if t in ("I", "B", "U"): return self.const(t, 0)
        if t[0] == "*": return tuple(map(self.zero, t[1:]))
        if t[0] == "+": return "+", [1] + [-1] * (len(t) - 2), [self.zero(x) for x in t[1:]]
        return "?", "zero"

    def key(self, v): return tuple(map(self.key, v)) if isinstance(v, (tuple, list)) else v

    def ask(self, t, *question):
        """The unknown answer to a question, of type t. More than the operator promises, so an input that depends on it has to be confirmed."""
        k = self.key(question)
        if k not in self.known: self.known[k] = self.fresh(t)
        return self.known[k]

    def listed(self, t, v, n=None):
        """The list of v, or of the first n of them, where n is a word."""
        r = "?", ("list", t, self.key(v), self.key(n)); self.items[r] = v
        if n: self.sizes[r] = n
        return r
    def size(self, xs): return self.sizes.get(xs) or self.c.const(len(self.items[xs]))
    def few(self, n):
        """How many a count in the word n can be at most, if that is known to be few."""
        k = self.c.value(n)
        if k is not None: return max(k, 0) if k <= SHORT else None
        top = max((i for i, x in enumerate(n) if x != -1), default=-1); return 2 ** (top + 1) - 1 if 2 ** (top + 1) - 1 <= SHORT else None

    def length(self, op, xs): return self.ask("I", op, xs)[:-2] + [-1, -1]   # none reaches 2^62 (docs/LANGUAGE.md)
    def within(self, i, n): return self.c.and_(-i[-1], self.c.slt(i, n))

    def item(self, xs, i, t, of="{"):
        """Whether there is an element i, and which: known of a list or a map that is written out. The last word on a key counts. `of` is what gives the length of xs."""
        if xs in self.either: q, a, b = self.either[xs]; (one, x), (other, y) = self.item(a, i, t, of), self.item(b, i, t, of); return self.c.mux(q, one, other), self.mix(q, x, y, t)
        if xs in self.maps:
            there, out = -1, self.zero(t)
            for k, of, x in self.maps[xs]: q = self.same(k, i, of); there = self.c.mux(q, -1 if x is UNKNOWN else 1, there); out = out if x is UNKNOWN else self.mix(q, x, out, t)
            return there, out
        if xs not in self.items:
            there = self.ask("B", "there", xs, i)
            if isinstance(i, list) and of != "{": self.c.cl.append((-there, self.within(i, self.length(of, xs))))
            return there, self.ask(t, "item", xs, i)
        c, some = self.c, self.items[xs]; at = [c.eq(i, c.const(j)) for j in range(len(some))]; out = some[-1] if some else self.zero(t)
        for q, x in zip(at, some[:-1]): out = self.mix(q, x, out, t)
        return c.and_(c.any(at), c.slt(i, self.size(xs))), out

    def mix(self, c, a, b, t):
        if t == "U" or c == 1: return a
        if c == -1: return b
        if t == "B": return self.c.mux(c, a, b)
        if t == "I": return self.c.wmux(c, a, b)
        if t[0] == "*": return tuple(self.mix(c, x, y, s) for x, y, s in zip(a, b, t[1:]))
        if t[0] == "+": return "+", [self.c.mux(c, x, y) for x, y in zip(a[1], b[1])], [self.mix(c, x, y, s) for x, y, s in zip(a[2], b[2], t[1:])]
        if a == b: return a
        r = "?", ("if", c, a, b); self.either[r] = c, a, b; return r

    def same(self, a, b, t):
        c = self.c
        if t == "U": return 1
        if t == "B": return -c.xor(a, b)
        if t == "I": return c.eq(a, b)
        if t[0] == "*": return c.all([self.same(x, y, s) for x, y, s in zip(a, b, t[1:])])
        if t[0] == "+": return c.any([c.all([a[1][i], b[1][i], self.same(a[2][i], b[2][i], s)]) for i, s in enumerate(t[1:])])
        x, y = self.value(a, t), self.value(b, t)
        if x is not UNKNOWN and y is not UNKNOWN: return 1 if x == y else -1
        for a, b in ((a, b), (b, a)):
            if a in self.either: q, x, y = self.either[a]; return c.mux(q, self.same(x, b, t), self.same(y, b, t))
        if t[0] == "[" and a in self.items and b in self.items:
            n = self.size(a); return c.and_(c.eq(n, self.size(b)), c.all([c.or_(-c.slt(c.const(i), n), self.same(x, y, t[1])) for i, (x, y) in enumerate(zip(self.items[a], self.items[b]))]))
        return 1 if self.key(a) == self.key(b) else self.ask("B", "==", *sorted((a, b), key=repr))

    def trap(self, path, cond): self.traps.append(self.c.and_(path, cond))
    def assume(self, path, a):
        """What a contract promises here. Only where nothing has stopped before: what comes after a stop never happens, and a promise about it that nothing can keep would hide the stop."""
        self.c.cl.append((-path, *self.traps, a))
    def mag(self, a): return self.c.wmux(a[-1], self.c.neg(a), a)
    def product(self, a, b):
        """The product of two words without a sign, 128 bits, worked out once for the same two."""
        if [abs(x) for x in a] > [abs(x) for x in b]: a, b = b, a
        c = self.c; k = "product", tuple(a), tuple(b)
        if k not in self.known:
            r = c.const(0, 128)
            for i in range(64):
                if a[i] == -1: continue
                r = r[:i] + c.add(r[i:], [c.and_(a[i], y) for y in b] + [-1] * (64 - i))[0]
            self.known[k] = r
        return self.known[k]
    def binop(self, op, a, b, path):
        c = self.c
        if op in ("+", "w+"):
            r = c.add(a, b)[0]
            if op == "+": self.trap(path, c.and_(-c.xor(a[-1], b[-1]), c.xor(r[-1], a[-1])))
            return r
        if op in ("-", "w-"):
            r = c.add(a, [-x for x in b], 1)[0]
            if op == "-": self.trap(path, c.and_(c.xor(a[-1], b[-1]), c.xor(r[-1], a[-1])))
            return r
        if op in ("sadd", "ssub"):
            x = c.add(c.ext(a, 65), c.ext(b, 65))[0] if op == "sadd" else c.add(c.ext(a, 65), [-y for y in c.ext(b, 65)], 1)[0]
            over = c.xor(x[64], x[63]); return c.wmux(over, c.wmux(x[64], c.const(MIN & WORD), c.const(MAX)), x[:64])
        if op in ("*", "smul", "w*"):
            ka, kb = c.value(a), c.value(b)
            if ka is not None and kb is None: a, b, kb = b, a, ka
            if kb is not None:
                x = c.times(a, kb, 66 + kb.bit_length()); over = -c.all([-c.xor(y, x[63]) for y in x[64:]])
            else:   # both unknown: the exact product of the magnitudes, 128 bits, with its sign
                p, sign = self.product(self.mag(a), self.mag(b)), c.xor(a[-1], b[-1]); x = c.wmux(sign, c.neg(p + [-1]), p + [-1]); over = -c.all([-c.xor(y, x[63]) for y in x[64:]])
            if op == "*": self.trap(path, over); return x[:64]
            if op == "w*": return x[:64]
            return c.wmux(over, c.wmux(x[-1], c.const(MIN & WORD), c.const(MAX)), x[:64])
        if op in ("/", "%"):
            kb = c.value(b); zero = c.eq(b, c.const(0)); wrong = c.and_(c.eq(a, c.const(MIN & WORD)), c.eq(b, c.const(-1 & WORD))); self.trap(path, c.or_(zero, wrong))
            if kb == 0: return c.const(0)   # it has stopped before
            if kb is None:   # |a| = q * |b| + r with r < |b|, where b is not 0
                k = ("div", tuple(a), tuple(b))
                if k not in self.known:
                    q, r = c.word(), c.word(); d = self.mag(b); p = self.product(q, d); s = c.add(p + [-1], r + [-1] * 65)[0]; ok = -zero
                    for x, y in zip(s, self.mag(a) + [-1] * 65): c.cl += [(zero, -x, y), (zero, x, -y)]
                    c.cl.append((zero, c.ult(r, d))); self.known[k] = (c.wmux(c.xor(a[-1], b[-1]), c.neg(q), q), c.wmux(a[-1], c.neg(r), r))
                return self.known[k][op == "%"]
            k = ("div", tuple(a), kb)
            if k not in self.known:   # |a| = q * |k| + r with r < |k|
                m = c.wmux(a[-1], c.neg(a), a); q, r, wide = c.word(), c.word(), 2 + kb.bit_length(); s = c.add(c.times(q + [-1], abs(kb), 64 + wide), r + [-1] * wide)[0]
                for x, y in zip(s, m + [-1] * wide): c.cl += [(-x, y), (x, -y)]
                c.cl.append((c.ult(r, c.const(abs(kb))),)); neg = a[-1] if kb > 0 else -a[-1]; self.known[k] = (c.wmux(neg, c.neg(q), q), c.wmux(a[-1], c.neg(r), r))
            return self.known[k][op == "%"]
        if op == "band": return [c.and_(x, y) for x, y in zip(a, b)]
        if op == "bor": return [c.or_(x, y) for x, y in zip(a, b)]
        if op == "bxor": return [c.xor(x, y) for x, y in zip(a, b)]
        if op == "<": return c.slt(a, b)
        if op == ">": return c.slt(b, a)
        if op == "<=": return -c.slt(b, a)
        if op == ">=": return -c.slt(a, b)
        raise Unsupported(op)
    def shift(self, op, a, b):
        fill = a[-1] if op == ">>" else -1
        for i, x in enumerate(b[:6]):
            n = 1 << i; a = self.c.wmux(x, [-1] * n + a[:-n] if op == "<<" else a[n:] + [fill] * n, a)
        return a

    def ev(self, n, e, path):
        """The value of n where the way through the function comes here if `path` holds. Notes what stops it there."""
        c, op, k = self.c, n.op, n.k
        if op == "var": return e[n.a]
        if op == "const": return self.const(n.t, n.a)
        if op == "if": q = self.ev(k[0], e, path); return self.mix(q, self.ev(k[1], dict(e), c.and_(path, q)), self.ev(k[2], dict(e), c.and_(path, -q)), n.t)
        if op == "let": return self.ev(k[1], {**e, n.a: self.ev(k[0], e, path)}, path)
        if op == "part": return self.ev(k[0], e, path)[int(n.a[1:])]
        if op == "inj": i = int(n.a.split()[1]); v = self.ev(k[0], e, path); return "+", [1 if j == i else -1 for j in range(len(n.t) - 1)], [v if j == i else self.zero(x) for j, x in enumerate(n.t[1:])]
        if op == "match":
            v = self.ev(k[0], e, path); arms = [self.ev(arm, {**e, n.a[i]: v[2][i]}, c.and_(path, v[1][i])) for i, arm in enumerate(k[1:])]; out = arms[-1]
            for q, r in reversed(list(zip(v[1], arms[:-1]))): out = self.mix(q, r, out, n.t)
            return out
        if op == "case":
            v = self.ev(k[0], e, path); left, arms = path, []
            for vals, arm in zip(n.a, k[1:-1]): q = c.any([self.same(v, self.const(k[0].t, x), k[0].t) for x in vals]); arms.append((q, self.ev(arm, dict(e), c.and_(left, q)))); left = c.and_(left, -q)
            out = self.ev(k[-1], dict(e), left)
            for q, r in reversed(arms): out = self.mix(q, r, out, n.t)
            return out
        if op == "get_or":
            there, x = self.item(self.ev(k[0], e, path), self.ev(k[1], e, path), n.t, "{" if k[0].t[0] == "{" else "list_len"); return self.mix(there, x, self.ev(k[2], dict(e), c.and_(path, -there)), n.t)
        if op in ("clock_now", "rand_i64"): w = c.word(); self.reads.append((op, path, w)); return w
        v = [self.ev(x, e, path) for x in k]
        if op == "call": return self.call(n.a, v, e, path)
        if op in LOOPS: return self.loop(op, n, v, path)
        if op == "sel": return self.mix(*v, n.t)
        if op == "upd": new = dict(zip(n.a, v[1:])); return tuple(new.get(i, x) for i, x in enumerate(v[0]))
        if op == "tup": return tuple(v)
        if op == "!": return -v[0]
        if op == "&": return c.and_(*v)
        if op == "|": return c.or_(*v)
        if op in ("==", "!="): r = self.same(v[0], v[1], k[0].t); return r if op == "==" else -r
        if op == "clamp": x = c.wmux(c.slt(v[0], v[1]), v[1], v[0]); return c.wmux(c.slt(v[2], x), v[2], x)
        if op == "b2i": return [v[0]] + [-1] * 63
        if op == "neg": self.trap(path, c.eq(v[0], c.const(MIN & WORD))); return c.neg(v[0])
        if op in ("sdiv_or", "smod_or"):
            bad = c.or_(c.eq(v[1], c.const(0)), c.and_(c.eq(v[0], c.const(MIN & WORD)), c.eq(v[1], c.const(WORD)))); return c.wmux(bad, v[2], self.binop("/" if op == "sdiv_or" else "%", v[0], v[1], -1))
        if op in ("<<", ">>", ">>>"): return self.shift(op, *v)
        if op in ("bits", "putbits") and None not in (at := [c.value(x) for x in v[1:3]]):
            o, m = at; w = v[0]
            return w[o:o + m] + [-1] * (64 - m) if op == "bits" else w[:o] + v[3][:m] + w[o + m:]
        if op in ("list", "list_new"): return self.listed(n.t, v)
        if op == "list_push" and v[0] in self.items and v[0] not in self.sizes and len(self.items[v[0]]) < SHORT: return self.listed(n.t, [*self.items[v[0]], v[1]])
        if op == "range" and (many := self.few(v[1])) is not None: return self.listed(n.t, [c.add(v[0], c.const(i))[0] for i in range(many)], None if c.value(v[1]) is not None else v[1])
        known = [self.value(x, y.t) for x, y in zip(v, k)] if op in STRICT and op not in EXACT else [UNKNOWN]
        if not any(x is UNKNOWN for x in known):   # the model has the answer
            try: return self.const(n.t, STRICT[op](*known))
            except Long: pass
            except Trap as x: raise Unsupported(f"{op}: {x}")   # an operator that can stop has to say so above
        if op in ("map_put", "map_del") and v[0] in self.maps and len(self.maps[v[0]]) < SHORT:
            r = self.ask(n.t, op, *v); self.maps[r] = [*self.maps[v[0]], (v[1], n.t[1], v[2] if op == "map_put" else UNKNOWN)]; return r
        if op in ("list_get", "map_get"): there, x = self.item(v[0], v[1], n.t[2], "{" if op == "map_get" else "list_len"); return "+", [-there, there], [None, x]
        if op == "list_len" and v[0] in self.items: return self.size(v[0])
        if op == "map_len" and v[0] in self.maps:
            there = {}
            for x, of, y in self.maps[v[0]]: x = self.value(x, of); there[x if x is UNKNOWN else repr(x)] = y is not UNKNOWN
            if UNKNOWN not in there: return c.const(sum(there.values()))
        if op == "byte_at" and v[0] in self.items: there, x = self.item(v[0], v[1], "I"); return "+", [-there, there], [None, x]
        if op == "byte_at": tag, which, (_, w) = self.ask(n.t, op, *v); c.cl.append((-which[1], self.within(v[1], self.length("bytes_len", v[0])))); return tag, which, [None, w[:8] + [-1] * 56]
        if op in ("str_len", "bytes_len", "list_len", "map_len"): return self.length(op, *v)
        if op in EXACT: return self.binop(op, v[0], v[1], path)
        if op in STRICT or op == "range": return self.ask(n.t, op, n.a if isinstance(n.a, (str, int, tuple, type(None))) else repr(n.a), *v)   # none of these stops anything
        raise Unsupported(op)

    def env(self, f, v): return {**{f"${i}": x for i, x in enumerate(v)}, "@": f}

    def promised(self, f, v, e, path):
        """What f gives, of which only its contract is known. It is judged by itself."""
        r = self.fresh(f.ret) if f.eff else self.ask(f.ret, "call", id(f), *v)
        if f.post: self.assume(path, self.ev(f.post, {**e, "$ret": r}, -1))
        return r

    def call(self, f, v, outer, path):
        e = self.env(f, v)
        if f.pre: self.trap(path, -self.ev(f.pre, e, path))
        if f is outer["@"]:
            if not f.dec: raise Unsupported("a call of itself without a measure")
            new = self.ev(f.dec, e, path); self.trap(path, self.c.or_(new[-1], -self.c.slt(new, outer["~"]))); return self.promised(f, v, e, path)
        if f.dec: self.uses.add(f); return self.promised(f, v, e, path)
        r = self.ev(f.body, e, path)
        if f.post: self.trap(path, -self.ev(f.post, {**e, "$ret": r}, path))
        return r

    def loop(self, op, n, v, path):
        """Any round of a loop: the step may be called at the start and after every other round."""
        s, c, over = n.a, self.c, n.k[0].t; folds = op in ("fold", "foldi", "scan"); more = v[2:] if folds else v[1:]
        some = c.slt(c.const(0), v[0]) if op == "tabulate" else (1 if self.items[v[0]] else -1) if v[0] in self.items else self.ask("B", "some", v[0]); go = c.and_(path, some); known = lambda f, *q: self.fresh(f) if s.eff else self.ask(f, op, id(s), *q)
        if op != "tabulate" and v[0] in self.either: q, a, b = self.either[v[0]]; return self.mix(q, self.loop(op, n, [a, *v[1:]], c.and_(path, q)), self.loop(op, n, [b, *v[1:]], c.and_(path, -q)), n.t)
        if op == "tabulate" and (many := self.few(v[0])) is not None: xs, size = [c.const(i) for i in range(many)], v[0] if c.value(v[0]) is None else None
        else: xs, size = None if op == "tabulate" else self.items.get(v[0]), self.sizes.get(v[0])
        if xs is not None and len(xs) <= SHORT and op != "filter":   # all rounds are known, so each is a call, where the list is as long as that
            comes = [c.and_(path, c.slt(c.const(i), size)) if size else path for i in range(len(xs))]
            if not folds: return self.listed(n.t, [self.call(s, [x, *more], {"@": None}, p) for x, p in zip(xs, comes)], size)
            acc, all_ = v[1], []
            for i, (x, p) in enumerate(zip(xs, comes)):
                new = self.call(s, [acc, *([c.const(i)] if op == "foldi" else []), x, *more], {"@": None}, p); acc = self.mix(c.slt(c.const(i), size), new, acc, s.ret) if size else new; all_.append(acc)
            return self.listed(n.t, all_, size) if op == "scan" else acc
        self.uses.add(s)
        def item():
            if op == "tabulate": i = c.word(); self.assume(go, c.and_(-i[-1], c.slt(i, v[0]))); return [i]
            one = c.word(8) + [-1] * 56 if over == "Y" else self.fresh(("*", *over[1:]) if over[0] == "{" else over[1])
            return [*([c.word()[:-1] + [-1]] if op == "foldi" else []), one]
        pre = lambda args, where: self.ev(s.pre, self.env(s, args), where)
        if not folds:
            if s.pre: self.trap(go, -pre([*item(), *more], go))
            return known(n.t, *v)
        if s.pre: self.trap(go, -pre([v[1], *item(), *more], go))
        r, before = known(s.ret, *v), [self.fresh(s.params[0]), *item(), *more]
        if s.post: self.assume(go, c.and_(pre(before, -1) if s.pre else 1, self.ev(s.post, {**self.env(s, before), "$ret": r}, -1)))
        if s.pre: self.trap(go, -pre([r, *item(), *more], go))
        return known(n.t, "all", *v) if op == "scan" else self.mix(some, r, v[1], n.t)


EXACT = {"+", "-", "*", "/", "%", "w+", "w-", "w*", "sadd", "ssub", "smul", "band", "bor", "bxor", "<", "<=", ">", ">="}


def decide(f, seconds=20, above=()):
    """("holds", "") for all inputs, ("false", inputs and what happens) if the model confirms it, or ("open", why). What f calls is written into it, so what stops a callee counts too;
    calls of itself and what other recursions and steps give are known by their contracts, and those functions have to hold as well. `above` holds the functions that wait for this answer."""
    if f in above: return "open", "it calls itself through others"
    m = Meaning(); args = [m.fresh(t) for t in f.params]; e = m.env(f, args); c = m.c
    try:
        pre = m.ev(f.pre, e, 1) if f.pre else 1; before, m.traps = m.traps, []
        if f.dec: e["~"] = m.ev(f.dec, e, 1)
        r = m.ev(f.body, e, 1)
        if f.post: m.trap(1, -m.ev(f.post, {**e, "$ret": r}, 1))
    except Unsupported as x: return "open", str(x)
    except RecursionError: return "open", "too deep"
    goal = c.or_(c.any(before), c.and_(pre, c.any(m.traps)))
    whole = lambda t: t in ("I", "B", "U") or t[0] in "*+" and all(map(whole, t[1:]))
    for _ in range(40):
        clauses = [*c.cl, (goal,)]
        text = f"p cnf {c.n} {len(clauses)}\n" + "".join(" ".join(map(str, x)) + " 0\n" for x in clauses)
        try: done = subprocess.run([solver(), "-q", "-t", str(seconds)], input=text, capture_output=True, text=True, timeout=seconds + 30)
        except subprocess.TimeoutExpired: return "open", "no answer"
        if done.returncode == 20:
            for g in sorted(m.uses, key=lambda g: g.name):
                if (said := decide(g, seconds, (*above, f)))[0] != "holds": return "open", f"{g.name}: {said[0]}, {said[1]}"
            return "holds", ""
        if done.returncode != 10: return "open", "no answer" if done.returncode == 0 else f"the solver ended with {done.returncode}"
        true = {int(x) for l in done.stdout.splitlines() if l.startswith("v") for x in l.split()[1:] if int(x) > 0}; bit = lambda x: (abs(x) in true) == (x > 0)
        def read(v, t):
            if t == "I": u = sum(bit(x) << i for i, x in enumerate(v)); return u - 2**64 if u > MAX else u
            if t == "B": return bit(v)
            if t == "U": return None
            if t[0] == "*": return tuple(read(x, y) for x, y in zip(v, t[1:]))
            if t[0] == "+": i = next(i for i, x in enumerate(v[1]) if bit(x)); return Inj(i, read(v[2][i], t[1 + i]))
            return {"S": "", "Y": b""}.get(t if isinstance(t, str) else "", ())
        def bits(v, t):   # the literals that make v what it is here
            if t in ("I", "B"): return [x if bit(x) else -x for x in (v if t == "I" else [v])]
            if t[0] == "*": return [b for x, y in zip(v, t[1:]) for b in bits(x, y)]
            if t[0] == "+": i = next(i for i, x in enumerate(v[1]) if bit(x)); return [v[1][i], *bits(v[2][i], t[1 + i])]
            return []
        found = tuple(map(read, args, f.params)); world = World(f, found)
        world.clock, world.rand = ([read(w, "I") for o, path, w in m.reads if o == x and bit(path)] for x in ("clock_now", "rand_i64"))
        try:   # what a text or a list was is not known: these values may not be allowed at all
            if not f.pre or Run().ev(f.pre, {**{f"${i}": v for i, v in enumerate(found)}, "@": f}): Run(world).call(f, found)
        except Trap as x:
            if str(x) != "E_CAPABILITY": return "false", f"{found!r} gives {x}"
            break
        except Long: break
        # The model ran through this input, so it is none of those that are sought. That says something only where the input is known to the last bit, and nothing else comes in.
        if m.reads or not all(map(whole, f.params)): break
        c.cl.append(tuple(-b for x, t in zip(args, f.params) for b in bits(x, t)))
    return "open", "an input that the contracts allow and the model does not confirm"


def pinned(f, args, post):
    """f for these arguments alone, with another contract."""
    g = Fn("pinned", f.params, f.ret); here = [Node("==", "B", [Node("var", t, a=f"${i}"), Node("const", t, a=v)]) for i, (t, v) in enumerate(zip(f.params, args))]
    g.body = Node("call", f.ret, [Node("var", t, a=f"${i}") for i, t in enumerate(f.params)], f); g.pre = functools.reduce(lambda a, b: Node("&", "B", [a, b]), here); g.post = post; return g


def main():
    """Every operator and random functions, each with its arguments pinned to one point: what the model gives there has to hold, and that it gives anything else, or that it doesn't stop where it does, must not."""
    fixed(); ap = argparse.ArgumentParser(description=main.__doc__); ap.add_argument("seed", nargs="?", default="self"); ap.add_argument("-n", type=int, default=60); ap.add_argument("--jobs", type=int, default=4); a = ap.parse_args(); count = collections.Counter()
    with cf.ProcessPoolExecutor(a.jobs, initializer=sys.setrecursionlimit, initargs=(20000,)) as pool:
        for got in pool.map(point, [f"{a.seed}/{i}" for i in range(a.n)]):
            for said, what in got:
                count[said] += 1
                if said == "WRONG": print(what)
    print(", ".join(f"{v} {k}" for k, v in sorted(count.items()))); sys.exit(bool(count["WRONG"]) or not count["agrees"])


def fixed():
    """What once was judged wrong, or would be by a judge that takes a promise for a fact: (what it is, the function, the answer that it must have, or that it must not have)."""
    def fn(name, params, body, pre=None, post=None, dec=None): f = Fn(name, params, body.t if body else "I"); f.body, f.pre, f.post, f.dec = body, pre, post, dec; return f
    x, ret, call = var("$0"), var("$ret"), lambda f, *v: Node("call", "I", list(v), f); over = lambda s, *v: Node("fold", "I", [Node("list", ("[", "I"), list(v), "list I"), num(0)], s); below = do("<", x, num(0))
    first = fn("first", ["I", "I"], do("clamp", x, num(1), num(9)), pre=do(">=", x, num(1)), post=do(">=", ret, num(1)))
    never = fn("never", ["I", "I"], x, pre=Node("const", "B", a=False)); down = lambda post: fn("down", ["I"], None, pre=do(">", x, num(0)), post=post, dec=x); kept = down(do("&", do(">", ret, num(0)), do(">", x, num(0))))
    kept.body = Node("if", "I", [do("==", x, num(1)), num(1), call(kept, do("-", x, num(1)))]); same = fn("same", ["I"], None, dec=x); same.body = call(same, x)
    ping, pong = fn("ping", ["I"], None, dec=x), fn("pong", ["I"], None); pong.body = call(ping, x); ping.body = call(pong, x); inner = fn("inner", ["I", "I"], None); inner.body = over(inner, num(1))
    L, M = ("[", "I"), ("{", "I", "I"); three = Node("list", L, [num(1), num(2), num(3)], "list I"); none = Node("map_new", M, [], "map_new I I"); put = lambda m, k, v: Node("map_put", M, [m, k, v]); item = lambda xs, i: Node("get_or", "I", [xs, i, num(9)])
    plus, more = fn("plus", ["I", "I"], do("+", x, var("$1"))), fn("more", ["I", "I"], do("w+", x, num(1))); rounds = Node("fold", "I", [Node("range", L, [num(0), do("band", x, num(3))]), num(0)], more)
    for what, f, must, answer in (
            ("a step that may never be called", fn("f", ["I"], over(never, x)), True, "false"), ("the same over nothing", fn("f", ["I"], over(never)), True, "holds"),
            ("a start that the step does not take", fn("f", ["I"], over(first, x)), True, "false"),
            ("a promise that only holds where the call is allowed", fn("f", ["I"], call(kept, num(0))), True, "false"), ("an allowed call of it", fn("f", ["I"], do("/", num(9), call(kept, num(5)))), True, "holds"),
            ("a measure that stays", same, False, "holds"), ("a function that calls itself through another", ping, False, "holds"), ("a step that is its own loop", inner, False, "holds"),
            ("a sum one too large", fn("f", ["I"], do("+", x, num(MAX)), pre=do("<=", x, num(1))), True, "false"), ("a sum that just fits", fn("f", ["I"], do("+", x, num(MAX)), pre=do("<=", x, num(0))), True, "holds"),
            ("the one quotient that is too large", fn("f", ["I", "I"], do("/", x, var("$1")), pre=do("!=", var("$1"), num(0))), True, "false"), ("a negative number that stays one", fn("f", ["I"], do(">>", x, num(3)), pre=below, post=do("<", ret, num(0))), True, "holds"),
            ("an element that is written out", fn("f", ["I"], item(three, x), post=do("<=", ret, num(9))), True, "holds"), ("the same, one less", fn("f", ["I"], item(three, x), post=do("<", ret, num(9))), True, "false"),
            ("another key", fn("f", ["I"], item(put(put(none, num(1), num(5)), x, num(7)), num(1)), pre=do("!=", x, num(1)), post=do("==", ret, num(5))), True, "holds"),
            ("a key that may be the same", fn("f", ["I"], item(put(put(none, num(1), num(5)), x, num(7)), num(1)), post=do("==", ret, num(5))), True, "false"),
            ("two rounds that just fit", fn("f", ["I"], over(plus, x, x), pre=do("&", do(">=", x, num(0)), do("<=", x, num(2**62 - 1)))), True, "holds"), ("two rounds that don't", fn("f", ["I"], over(plus, x, x), pre=do("&", do(">=", x, num(0)), do("<=", x, num(2**62)))), True, "false"),
            ("up to three rounds", fn("f", ["I"], rounds, post=do("<=", ret, num(3))), True, "holds"), ("up to three rounds, one less", fn("f", ["I"], rounds, post=do("<", ret, num(3))), True, "false"),
            ("no element before the first", fn("f", ["I", L], item(Node("var", L, a="$1"), x), pre=below, post=do("==", ret, num(9))), True, "holds"), ("an element somewhere", fn("f", ["I", L], item(Node("var", L, a="$1"), x), post=do("==", ret, num(9))), False, "holds")):
        if (decide(f)[0] == answer) is not must: sys.exit(f"tests/judge.py is wrong about {what}: {decide(f)}")


def point(seed):
    sys.setrecursionlimit(20000); r, out = random.Random(seed), []; fns = [f for f in (Edge, Sweep)[int(seed.split("/")[1]) % 2](seed).fns if not f.eff]
    for f in r.sample(fns, min(6, len(fns))):
        rnd = inputs(f"{seed}/{f.name}"); args = tuple(map(rnd.value, f.params)); var = Node("var", f.ret, a="$ret")
        try: want, stops = Run().call(f, args), None
        except Trap as x: want, stops = None, str(x)
        except Long: continue
        if stops: right, wrong = "holds", decide(pinned(f, args, None))[0]
        else: value = Node("const", f.ret, a=want); right, wrong = (decide(pinned(f, args, Node(op, "B", [var, value])))[0] for op in ("==", "!="))
        # Open is no answer. What must never happen is a claim that is not so: that something else holds, or that the model stops where it does not.
        said = "WRONG" if wrong == "holds" or right == "false" else "agrees" if right == "holds" and wrong == "false" else "open"; out.append((said, f"{seed} {declare(f)} for {args!r}: {stops or repr(want)}, and the judge says {right}, {wrong}"))
    return out


if __name__ == "__main__": main()
