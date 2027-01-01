#!/usr/bin/env python3
"""Is the exact judge right where the truth is known, and would anything notice if it weren't? python3 -B tests/judge_truth.py [seed] [-n 400]

A random function here uses its two numbers only as (band $i 3), so 16 runs of the model try every input and say what is true: whether anything stops it, and the largest and the smallest result. The judge must never call
a false claim true nor a true one false. A third input, where there is one, is an unknown list, map or byte string. Only samples of it are tried, so there a claim can be false without our knowing, and only "true" can be wrong.
Then tests/judge.py is broken in one place after the other. Some function here has to show each of these wrong judges calling a false claim true. Whoever changes a line that is broken here changes it here too. A test harness, not part of the product."""
import argparse, collections, concurrent.futures as cf, functools, itertools, pathlib, random, sys, types
from engines import Fn, Long, MAX, MIN, Node, Run, Trap, do, num, var

L, M, Y, P, O = ("[", "I"), ("{", "I", "I"), "Y", ("*", "I", "I"), ("+", "U", "I"); LP, LO = ("[", P), ("[", O)
RET, FOUR = var("$ret"), tuple(itertools.product(range(4), repeat=2))
WRONG = {   # what is broken: the line, and what stands there instead
    "an element past the known length is there": ("return c.and_(c.any(at), c.slt(i, self.size(xs))), out", "return c.any(at), out"),
    "the first word on a key counts": ("for k, of, x in self.maps[xs]: q", "for k, of, x in reversed(self.maps[xs]): q"),
    "a deleted key stays": ("there = self.c.mux(q, -1 if x is UNKNOWN else 1, there)", "there = self.c.mux(q, 1, there)"),
    "the length of a map counts deleted keys": ("return c.const(sum(there.values()))", "return c.const(len(there))"),
    "lists of different length are the same": ("return c.and_(c.eq(n, self.size(b)), c.all(", "return c.and_(1, c.all("),
    "elements past the end have to be the same": ("c.or_(-c.slt(c.const(i), n), self.same(x, y, t[1]))", "self.same(x, y, t[1])"),
    "known values are always the same": ("return 1 if x == y else -1", "return 1"),
    "a range starts at 0": ("[c.add(v[0], c.const(i))[0] for i in range(many)]", "[c.const(i) for i in range(many)]"),
    "rounds past the end count": ("acc = self.mix(c.slt(c.const(i), size), new, acc, s.ret) if size else new", "acc = new"),
    "nothing stops in a round of a list of unknown length": ("comes = [c.and_(path, c.slt(c.const(i), size)) if size else path", "comes = [-1 if size else path"),
    "nothing stops in a round of a known list": ("comes = [c.and_(path, c.slt(c.const(i), size)) if size else path", "comes = [c.and_(path, c.slt(c.const(i), size)) if size else -1"),
    "the last round is left out": ("return max(k, 0) if k <= SHORT else None", "return max(k - 1, 0) if k <= SHORT else None"),
    "a small count is smaller than it can be": ("return 2 ** (top + 1) - 1 if 2 ** (top + 1) - 1 <= SHORT else None", "return 2 ** top if 2 ** (top + 1) - 1 <= SHORT else None"),
    "one of two lists is the other one": ("q, a, b = self.either[xs]; (one, x)", "q, b, a = self.either[xs]; (one, x)"),
    "a loop over one of two lists takes the first": ("return self.mix(q, self.loop(op, n, [a, *v[1:]], c.and_(path, q)), self.loop(op, n, [b, *v[1:]], c.and_(path, -q)), n.t)", "return self.loop(op, n, [a, *v[1:]], path)"),
    "foldi counts from 1": ('*([c.const(i)] if op == "foldi" else [])', '*([c.const(i + 1)] if op == "foldi" else [])'),
    "every unknown length is 1": ("[:-2] + [-1, -1]", "[:-64] + [1] + [-1] * 63"),
    "an unknown list has no elements": ("self.c.cl.append((-there, self.within(i, self.length(of, xs))))", "self.c.cl.append((-there,))"),
    "unknown bytes have no elements": ('c.cl.append((-which[1], self.within(v[1], self.length("bytes_len", v[0]))))', "c.cl.append((-which[1],))"),
    "an input that is fine excludes others": ("c.cl.append(tuple(-b for x, t in zip(args, f.params) for b in bits(x, t)))", "c.cl.append(tuple(-b for x, t in list(zip(args, f.params))[:1] for b in bits(x, t)))"),
}


@functools.cache
def judge(wrong=""):
    """tests/judge.py, with one line broken."""
    text = (pathlib.Path(__file__).parent / "judge.py").read_text()
    if wrong:
        old, new = WRONG[wrong]
        if text.count(old) != 1: raise SystemExit(f"{wrong}: this line is in tests/judge.py {text.count(old)} times, so tests/judge_truth.py has to follow it: {old}")
        text = text.replace(old, new)
    m = types.ModuleType("judge_" + wrong.replace(" ", "_")); m.__file__ = "judge.py"; sys.modules[m.__name__] = m; exec(compile(text, m.__name__, "exec"), m.__dict__); return m


def fn(name, params, body, ret="I", pre=None, post=None): f = Fn(name, params, ret); f.body, f.pre, f.post = body, pre, post; return f


class Make:
    """Random expressions of what the judge knows element by element."""
    def __init__(self, seed): self.r, self.n = random.Random(seed), 0
    def name(self): self.n += 1; return f"v{self.n}"
    def many(self, t, t1, n, scope): return Node("list", t, [self.ex(t1, 0, scope) for _ in range(self.r.randint(0, n))])

    def leaf(self, t, scope):
        r = self.r; have = [v for v, x in scope if x == t]
        if have and r.random() < .7: return Node("var", t, a=r.choice(have))
        if t == "I": return num(r.choice((0, 1, 2, 3, 4, 5, -1, 7, MAX, MAX - 2, MIN, MIN + 1, 2**62)) if r.random() < .5 else r.randint(0, 4))
        if t == "B": return Node("const", t, a=r.random() < .5)
        if t == M: return Node("map_new", t)
        if t == Y: return Node("const", t, a=bytes(r.randint(0, 255) for _ in range(r.randint(0, 5))))
        if t == P: return Node("tup", t, [self.ex("I", 0, scope), self.ex("I", 0, scope)])
        if t == O: some = r.random() < .6; return Node("inj", t, [self.ex("I", 0, scope) if some else Node("const", "U")], f"inj {int(some)} (+ U I)")
        return self.many(t, t[1], 4 if t == L else 3, scope)

    def step(self, ret, params):
        scope = [(f"${i}", t) for i, t in enumerate(params)]; f = fn("s" + self.name(), params, self.ex(ret, 2, scope), ret)
        if self.r.random() < .15: f.pre = self.ex("B", 1, scope)
        return f

    def ex(self, t, d, scope):
        r = self.r; e = lambda x: self.ex(x, d - 1, scope); way = r.random()
        if d <= 0 or way < .12: return self.leaf(t, scope)
        if way < .2: return Node("if", t, [e("B"), e(t), e(t)])
        if way < .28: x = r.choice(("I", L, M, "B", P)); v = self.name(); return Node("let", t, [e(x), self.ex(t, d - 1, [*scope, (v, x), (v, x)])], v)
        if way < .34: v = self.name(); return Node("match", t, [e(O), e(t), self.ex(t, d - 1, [*scope, (v, "I"), (v, "I")])], ["_", v])
        few = lambda: do("band", e("I"), num(r.choice((1, 3, 7)))) if r.random() < .7 else num(r.randint(-1, 5))
        return r.choice({
            "I": [*[lambda: do(r.choice(("+", "-", "w+", "w-", "sadd", "ssub", "band", "bxor")), e("I"), e("I"))] * 2, *[lambda: Node("get_or", t, [e(r.choice((L, M))), e("I"), e("I")])] * 3,
                  lambda: Node("list_len", t, [e(r.choice((L, LP, LO)))]), lambda: Node("map_len", t, [e(M)]), lambda: Node("bytes_len", t, [e(Y)]), *[lambda: Node("fold", t, [e(r.choice((L, L, Y))), e(t)], self.step(t, [t, "I"]))] * 2,
                  lambda: Node("fold", t, [e(L), e(t), e("I")], self.step(t, [t, "I", "I"])), lambda: Node("foldi", t, [e(L), e(t)], self.step(t, [t, "I", "I"])), lambda: Node("fold", t, [e(LP), e(t)], self.step(t, [t, P])),
                  lambda: Node("fold", t, [e(LO), e(t)], self.step(t, [t, O])), lambda: Node("part", t, [e(P)], f".{r.randrange(2)}"), lambda: Node("b2i", t, [e("B")])],
            "B": [*[lambda: do(r.choice(("<", "<=", "==")), e("I"), e("I"))] * 3, *[lambda: (lambda x: Node(r.choice(("==", "!=")), t, [e(x), e(x)]))(r.choice((L, L, M, O, Y, LP)))] * 5, lambda: do(r.choice("&|"), e(t), e(t)), lambda: Node("!", t, [e(t)])],
            L: [lambda: self.leaf(t, scope), lambda: Node("list_push", t, [e(t), e("I")]), *[lambda: Node("range", t, [e("I"), few()])] * 2, lambda: Node("map", t, [e(t)], self.step("I", ["I"])), lambda: Node("scan", t, [e(t), e("I")], self.step("I", ["I", "I"])),
                lambda: Node("filter", t, [e(t)], self.step("B", ["I"])), lambda: Node("map_keys", t, [e(M)]), lambda: Node("tabulate", t, [few()], self.step("I", ["I"]))],
            LP: [lambda: Node("map", t, [e(L)], self.step(P, ["I"])), lambda: self.leaf(t, scope)], LO: [lambda: self.leaf(t, scope)], Y: [lambda: self.leaf(t, scope)], P: [lambda: Node("tup", t, [e("I"), e("I")])],
            M: [*[lambda: Node("map_put", t, [e(t), e("I"), e("I")])] * 3, lambda: Node("map_del", t, [e(t), e("I")])],
            O: [lambda: Node("list_get", t, [e(L), e("I")]), lambda: Node("map_get", t, [e(M), e("I")]), lambda: Node("byte_at", t, [e(Y), e("I")]), lambda: self.leaf(t, scope)]}[t])()

    def sample(self, t):
        r, n = self.r, self.r.choice((0, 1, 1, 2, 3, 4, 17)); i = lambda: r.choice((0, 1, 2, 3, -1, MAX, MIN, r.randint(-9, 9)))
        return tuple(i() for _ in range(n)) if t == L else bytes(r.randint(0, 255) for _ in range(n)) if t == Y else tuple(sorted({i(): i() for _ in range(n)}.items()))


def runs(f, cases):
    """What the model gives for these inputs, or None where it stops. An input that the precondition excludes is left out."""
    out = []
    for c in cases:
        try:
            if not f.pre or Run().ev(f.pre, {"@": f, **{f"${i}": v for i, v in enumerate(c)}}): out.append(Run().call(f, c))
        except Trap: out.append(None)
    return out


def claims(name):
    """Claims about one function: the function with a contract, whether it is true, and whether that is certain."""
    if name in SMALL:
        f, posts = SMALL[name]
        more = {2: [()], 3: [((7, 8) if f.params[2:] == [L] else b"ab",)]}[len(f.params)]
        for post in posts: g = fn(name, f.params, f.body, f.ret, f.pre, post); yield g, None not in runs(g, [(*c, *x) for c in FOUR for x in more]), len(f.params) == 2
        return
    m = Make(name); more = m.r.choice((None, None, L, Y, M)); rest = [("$2", more)] * 2 if more else []; f = fn("f", ["I", "I", *([more] if more else [])], m.ex("I", m.r.choice((3, 4, 5)), [("a", "I"), ("a", "I"), ("b", "I"), *rest]))
    for v, i in ("b", 1), ("a", 0): f.body = Node("let", "I", [do("band", var(f"${i}"), num(3)), f.body], v)
    try: got = runs(f, [(*c, *x) for c in FOUR for x in ([(m.sample(more),) for _ in range(25)] if more else [()])])
    except Long: return
    yield f, None not in got, not more
    if None in got: return
    for op, edge in ("<=", max(got)), (">=", min(got)): yield fn("f", f.params, f.body, post=do(op, RET, num(edge))), True, not more; yield fn("f", f.params, f.body, post=do(op[0], RET, num(edge))), False, True


def small():
    """Functions of two numbers for what random ones rarely reach, some with an unknown list or bytes. Here too the model says what is true."""
    x, y = var("$0"), var("$1"); a, b = (do("band", v, num(3)) for v in (x, y)); both = functools.reduce(lambda p, q: do("&", p, q), [do(op, v, num(n)) for v in (x, y) for op, n in ((">=", 0), ("<=", 3))]); stop = do("/", num(1), num(0)); is_ = lambda n: do("==", RET, num(n))
    when = lambda c, t, e: Node("if", "I", [c, t, e]); put = lambda m, k, v: Node("map_put", M, [m, k, v]); one = put(Node("map_new", M), num(1), num(5)); gone = Node("map_del", M, [one, a]); get = lambda xs, i: Node("get_or", "I", [xs, i, num(9)]); written = lambda *v: Node("list", L, map(num, v))
    late = fn("late", ["I"], when(do("<", x, num(2)), x, num(99))); same = Node("==", "B", [Node("range", L, [num(0), a]), Node("tabulate", L, [a], late)]); odd = fn("odd", ["I"], do("==", do("band", x, num(1)), num(1)), "B"); add = fn("add", ["I", "I"], do("w+", x, y)); nth = fn("nth", ["I", "I", "I"], do("w+", x, y))
    unknown = Node("list_len", "I", [Node("filter", L, [Node("list", L, [x, y, num(1)])], odd)]); either = Node("if", L, [do("<", a, b), written(1, 2), written(4)]); last = when(do("&", do("==", x, num(3)), do("==", y, num(3))), stop, num(0)); total = lambda xs: Node("fold", "I", [xs, num(0)], add)
    return {
        "the last word on a key": (fn("f", ["I", "I"], get(put(one, a, num(7)), num(1))), [is_(5), is_(7), do("!=", RET, num(9))]), "a deleted key": (fn("f", ["I", "I"], get(gone, num(1))), [is_(5), is_(9), do(">=", RET, num(5))]),
        "how many keys are left": (fn("f", ["I", "I"], Node("map_len", "I", [Node("map_del", M, [put(one, num(2), a), num(1)])])), [is_(1), is_(2)]), "the same up to the end": (fn("f", ["I", "I"], Node("b2i", "I", [same])), [is_(0), is_(1), Node("==", "B", [is_(1), do("<", a, num(3))])]),
        "one of two lists": (fn("f", ["I", "I"], get(either, num(1))), [is_(2), is_(9), Node("==", "B", [is_(2), do("<", a, b)]), Node("==", "B", [is_(9), do("<", a, b)])]), "a loop over one of two lists": (fn("f", ["I", "I"], total(either)), [is_(3), is_(4), do("<=", RET, num(4))]),
        "an element past the end": (fn("f", ["I", "I"], get(Node("range", L, [num(0), a]), num(2))), [is_(2), is_(9), do(">=", RET, num(2))]),
        "up to three rounds": (fn("f", ["I", "I"], total(Node("tabulate", L, [a], fn("two", ["I"], num(2))))), [do("<=", RET, num(6)), do("<", RET, num(6)), do("==", RET, do("w*", a, num(2)))]),
        "an unknown list": (fn("f", ["I", "I", L], get(Node("var", L, a="$2"), a)), [is_(9), is_(7)]), "unknown bytes": (fn("f", ["I", "I", Y], Node("match", "I", [Node("byte_at", O, [Node("var", Y, a="$2"), a]), num(0), num(1)], ["_", "v"])), [is_(0), is_(1)]),
        "the number of a round": (fn("f", ["I", "I"], Node("foldi", "I", [written(7, 7, 7), num(0)], nth)), [is_(3), is_(6)]), "one of 16 inputs stops": (fn("f", ["I", "I"], when(do(">", unknown, num(3)), stop, last), pre=both), [None]),
        "no input stops": (fn("f", ["I", "I"], when(do(">", unknown, num(3)), stop, num(0)), pre=both), [None])}


SMALL = small()


def look(task):
    """What the judge says about the claims of some functions, or the first false claim that a wrong judge calls true."""
    wrong, names = task; count, bad = collections.Counter(), []
    for name in names:
        for f, true, sure in claims(name):
            said, why = judge(wrong).decide(f, 10); count[sure and true, said] += 1
            if said == "holds" and not true or said == "false" and true and sure: bad.append(f"{name}: the judge says {said} {why}, and that is wrong: {'true' if true else 'false'} for every input tried")
            if wrong and said == "holds" and not true: return wrong, count, bad
    return wrong, count, bad


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); ap.add_argument("seed", nargs="?", default="truth"); ap.add_argument("-n", type=int, default=400); ap.add_argument("--jobs", type=int, default=8); a = ap.parse_args()
    names = [*SMALL, *(f"{a.seed}/{i}" for i in range(a.n))]; tasks = [(w, names) for w in WRONG] + [("", names[i::20]) for i in range(20)]; count, bad, missed = collections.Counter(), [], []
    with cf.ProcessPoolExecutor(a.jobs, initializer=sys.setrecursionlimit, initargs=(20000,)) as pool:
        for wrong, c, b in pool.map(look, tasks):
            if not wrong: count += c; bad += b
            elif not b: missed.append(wrong)
    for x in bad: print("WRONG:", x)
    for x in missed: print("NOT NOTICED:", x)
    known, left = sum(v for (t, _), v in count.items() if t), count[True, "open"]
    print(f"{sum(count.values())} claims about {len(names)} functions: {len(bad)} wrong verdicts, {left} of {known} true ones left open; {len(WRONG) - len(missed)} of {len(WRONG)} wrong judges noticed"); sys.exit(bool(bad or missed) or left > known // 5)


if __name__ == "__main__": main()
