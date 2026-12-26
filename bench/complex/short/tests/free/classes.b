!b classes
def c1():
    class Stack:
        def __init__(self): self.xs = []
        def push(self, x): self.xs.append(x); return self
        def pop(self):
            if not self.xs: raise IndexError("empty")
            return self.xs.pop()
        def __len__(self): return len(self.xs)
        def __iter__(self): return iter(self.xs)
        def __contains__(self, x): return x in self.xs
        def __getitem__(self, i): return self.xs[i]
        def __bool__(self): return True
    s = Stack().push(1).push(2).push(3)
    out = [s.pop(), len(s), list(s), 2 in s, 9 in s, s[0], bool(s)]
    try:
        s.pop(); s.pop(); s.pop()
    except IndexError as e: out.append(str(e))
    return out
def c2():
    class V:
        def __init__(self, x, y): self.x, self.y = x, y
        def __add__(self, o): return V(self.x + o.x, self.y + o.y)
        def __sub__(self, o): return V(self.x - o.x, self.y - o.y)
        def __mul__(self, k): return V(self.x * k, self.y * k)
        def __rmul__(self, k): return self * k
        def __neg__(self): return V(-self.x, -self.y)
        def __eq__(self, o): return isinstance(o, V) and (self.x, self.y) == (o.x, o.y)
        def __hash__(self): return hash((self.x, self.y))
        def __repr__(self): return f"V({self.x}, {self.y})"
        def __abs__(self): return math.sqrt(self.x ** 2 + self.y ** 2)
    a, b = V(1, 2), V(3, 4)
    return [a + b, a - b, a * 3, 3 * a, -a, a == V(1, 2), a != b, abs(b), len({a, V(1, 2), b}), str(a), f"{b!r:>10}|"]
def c3():
    @dataclass(order=True)
    class Card:
        rank: int
        suit: str = "S"
        tags: list = field(default_factory=list, compare=False)
        def label(self): return f"{self.rank}{self.suit}"
    cs = [Card(3, "H"), Card(1), Card(3, "D")]
    cs[0].tags.append("x")
    return [sorted(cs), max(cs).label(), Card(1) == Card(1), cs[1].tags]
def c4():
    class A:
        n = 0
        def __init__(self): A.n += 1; self.id = A.n
        @classmethod
        def make(cls, k): return [cls() for _ in range(k)]
        @staticmethod
        def twice(x): return x * 2
        @property
        def name(self): return f"a{self.id}"
        def kind(self): return type(self).__name__
    class B(A):
        def kind(self): return "sub " + super().kind()
    xs = A.make(2) + B.make(1)
    return [[x.name for x in xs], A.twice(4), [x.kind() for x in xs], isinstance(xs[2], A), issubclass(B, A), A.n, B.n]
def c5():
    class E1(Exception): pass
    class E2(E1):
        def __init__(self, code): super().__init__(f"code {code}"); self.code = code
    out = []
    for f in (lambda: 1 // 0, lambda: [][1], lambda: {}["k"], lambda: int("z"), lambda: None.x, lambda: "a" + 1, lambda: (_ for _ in ()).throw(E1("q")) if False else (1).foo):
        try: f()
        except (ZeroDivisionError, IndexError) as e: out.append(type(e).__name__ + ":" + str(e))
        except KeyError as e: out.append(repr(e) + str(e) + str(e.args[0]))
        except Exception as e: out.append(type(e).__name__)
    try:
        try: raise E2(7)
        except E1 as e: out.append((str(e), e.code)); raise
        finally: out.append("fin")
    except E2 as e: out.append("again " + str(e))
    else: out.append("no")
    return out
def c6():
    def g(n):
        a, b = 0, 1
        for _ in range(n):
            yield a
            a, b = b, a + b
    def h():
        yield from g(3)
        yield 99
    it = g(5)
    return [list(g(8)), list(h()), next(it), next(it), sum(it), next(it, "end"), [x for x in g(6) if x % 2]]
def c7():
    class Color(Enum):
        RED = 1
        BLUE = 2
    P = namedtuple("P", "x y")
    p = P(1, y=2)
    class Q(NamedTuple):
        a: int
        b: str = "z"
    q = Q(5)
    return [Color.RED.name, Color.BLUE.value, [c.name for c in Color], Color(2) == Color.BLUE, p, p.x + p[1], p._replace(x=9), p == (1, 2), q, q.b, tuple(q)]
def c8():
    return [0.1 + 0.2, 1 / 3, 2.5 // 1, -7.5 % 2, 1e20, 1e-7, 123456789.123, 5.0, 3.0 * 2, 10 / 5, round(2.675, 2), round(1.5), round(0.5), float("1.50"), int(3.99), int(-3.99), 1.0 == 1, 7 // 2.0, 2 ** 0.5, 4 ** -1, abs(-2.5)]
def c9():
    x = 1234.5678
    return [f"{x:.2f}", f"{x:,.1f}", f"{x:>12.3f}|", f"{x:<12.1f}|", f"{x:^12.1f}|", f"{x:e}", f"{x:.3g}", f"{x:g}", f"{0.256:.1%}", f"{42:08b}", f"{255:#x}", f"{-5:+d}", f"{5:+d}", f"{3:.2f}", f"{1e10:g}", f"{0.00001:g}", f"{True}", f"{None}", f"{'ab':*^6}", f"{12:<5}|", f"{x!r}", f"{[1, 'a']}", f"{1000000:_}"]
def c10():
    return ["%d items" % 3, "%s-%s" % ("a", 1), "%5.1f|%-5d|%05d" % (2.25, 7, 42), "%x %o %e" % (255, 8, 12345.678), "%%", "%r" % "q", "%(a)s %(b)d" % {"a": "x", "b": 2}, "%3s|%-3s|" % ("a", "b")]
def c11():
    return ["{} {}".format(1, "b"), "{1} {0}".format(1, 2), "{x:>4}|{y:.2f}".format(x=3, y=1.0), "{0[1]} {0[0]}".format([5, 6]), "{:,}".format(1234567), "{{}}".format(), "{!r}".format("z")]
def c12():
    return ["a,b,,c".split(","), " a b  c ".split(), "a b c".split(" ", 1), "a.b.c".rsplit(".", 1), "abc".center(7, "*"), "x".zfill(3), "-5".zfill(4), "Hello World".swapcase(), "hello world".title(), "a-b_c".translate(str.maketrans("-_", "  ")), "aXbX".replace("X", "", 1), "abcabc".rfind("b"), "abc".find("z"), "tEST".capitalize(), "a\tb".expandtabs(4), "abc".isalpha(), "ab1".isalnum(), "12".isdigit(), "".isdigit(), "  ".isspace(), "one\ntwo\n".splitlines(), "k=v=w".partition("="), "ab" < "b", "abc"[::-1], "abcdef"[1:-1:2], "a" * 3, "x" in "xyz", "banana".count("an"), "abc".startswith(("x", "a")), "Straße".upper(), "é".upper(), "ÀΣЖ".lower()]
def c13():
    d = {"b": 1, "a": 2}
    d["c"] = 3; d.setdefault("z", []).append(1); d.pop("b"); d.update({"a": 5}, q=9)
    e = dict(zip("xyz", range(3)))
    return [d, list(d), sorted(d), d.get("nope"), d.get("nope", 0), "a" in d, e | {"x": 7}, {v: k for k, v in e.items()}, dict([("m", 1)]), len(d), max(e, key=e.get), min(e.items(), key=lambda t: -t[1]), list(e.items())[1], {**e, "w": 0}, e == {"z": 2, "y": 1, "x": 0}, dict.fromkeys("ab", 0), d.popitem(), list(reversed(e))]
def c14():
    a = {1, 2, 3}; b = {3, 4}
    return [sorted(a | b), sorted(a & b), sorted(a - b), sorted(a ^ b), a <= {1, 2, 3, 4}, a < a, a.isdisjoint({9}), a.union([7], (8,)) == {1, 2, 3, 7, 8}, len(a), 2 in a, sorted(a.difference(b, [1])), frozenset([1, 2]) == {1, 2}, {frozenset([1]): 2}[frozenset([1])]]
def c15():
    dd = defaultdict(list); dd["a"].append(1); dd["b"]
    c = Counter("mississippi")
    c2 = Counter(a=3, b=1)
    c2.subtract({"a": 1})
    return [dict(dd), len(dd), c.most_common(2), c["zz"], sum(c.values()), sorted((Counter("aab") + Counter("ab")).items()), sorted((Counter("aab") - Counter("ab")).items()), sorted(c2.items()), sorted(Counter("aab") & Counter("abb")), sorted(c.elements())[:3], c == Counter("ssssiiiippm")]
def c16():
    q = deque([1, 2, 3], maxlen=3); q.append(4); q.appendleft(0)
    r = deque(range(5)); r.rotate(2); x = r.popleft(); r.extendleft([7, 8])
    return [list(q), list(r), x, q[0], len(q), 3 in q, list(reversed(r)), r[-1]]
def c17():
    it = itertools
    return [list(it.chain([1], (2, 3), "a")), list(it.product([1, 2], "ab")), list(it.permutations([1, 2, 3], 2)), list(it.combinations("abcd", 3)), [(k, list(g)) for k, g in it.groupby("aabbca")], list(it.accumulate([1, 2, 3, 4])), list(it.accumulate([3, 1, 4, 1], max)), list(it.islice(it.count(5, 2), 3)), list(it.takewhile(lambda x: x < 3, [1, 2, 3, 1])), list(it.dropwhile(lambda x: x < 3, [1, 2, 3, 1])), list(it.zip_longest([1, 2], "a", fillvalue="-")), list(it.pairwise([1, 2, 3])), list(it.chain.from_iterable([[1], [2, 3]])), list(it.starmap(pow, [(2, 3), (3, 2)])), list(it.repeat(7, 2)), list(it.islice(it.cycle("ab"), 5)), list(it.compress("abc", [1, 0, 1])), list(it.product("ab", repeat=2)), list(it.combinations_with_replacement([1, 2], 2))]
def c18():
    f = functools.reduce(lambda a, b: a * b, [1, 2, 3, 4], 1)
    p = functools.partial(int, base=2)
    cm = sorted(["b", "a", "c"], key=functools.cmp_to_key(lambda a, b: (a < b) - (a > b)))
    @functools.lru_cache(maxsize=None)
    def fib(n): return n if n < 2 else fib(n - 1) + fib(n - 2)
    return [f, p("101"), cm, fib(60), sorted([(1, "b"), (0, "c")], key=operator.itemgetter(1)), list(map(operator.add, [1, 2], [3, 4]))]
def c19():
    h = [5, 2, 8, 1]; heapq.heapify(h); heapq.heappush(h, 0); a = heapq.heappop(h); xs = [1, 3, 3, 5]
    bisect.insort(xs, 4)
    return [a, h, heapq.nlargest(2, h), heapq.nsmallest(2, h), bisect.bisect_left(xs, 3), bisect.bisect_right(xs, 3), bisect.bisect(xs, 9), xs, heapq.heappushpop(h, 3), h]
def c20():
    return [re.findall(r"(\w)(\d)", "a1b2"), re.sub(r"\s+", " ", "a   b \n c"), re.split(r"[,;]\s*", "a, b;c"), re.match(r"(\d+)-(\d+)", "10-20x").groups(), re.search(r"b+", "aabbb").group(), bool(re.fullmatch(r"[a-z]+", "abc1")), re.sub(r"(\w+) (\w+)", r"\2 \1", "hello world"), re.sub(r"\d", lambda m: str(int(m.group()) * 2), "a1b5"), [m.start() for m in re.finditer("a", "banana")], re.match(r"(?P<y>\d{4})-(?P<m>\d\d)", "2024-05").groupdict(), re.search(r"(a)|(b)", "b").groups(), re.compile(r"^x", re.M).findall("x\nx"), re.search("z", "abc"), re.sub("(?i)A", "z", "aA"), re.findall(r"a|b", "cab"), re.escape("a.b*c")]
def c21():
    return [math.gcd(12, 18), math.lcm(4, 6), math.isqrt(17), math.factorial(10), math.comb(5, 2), math.perm(5, 2), math.floor(-1.5), math.ceil(1.2), math.sqrt(16), math.inf > 10**9, math.prod([2, 3, 4]), math.hypot(3, 4), math.trunc(-2.7), math.isclose(0.1 + 0.2, 0.3), math.fabs(-3), math.pi, math.log2(8) if False else 3]
def c22():
    xs = [5, 3, 8]
    xs.sort(reverse=True); xs.insert(1, 9); xs.extend((1, 2)); xs.remove(3); i = xs.index(1); xs += [0]; del xs[0]; ys = xs[:]; ys[1:3] = [70, 71, 72]; zs = xs.copy(); zs.reverse(); zs.clear()
    return [xs, i, ys, zs, xs * 2, [0] * 3, xs[-2:], xs[10:], xs[::2], [1, 2] < [1, 3], [1] + [2], xs.count(9), any(x > 8 for x in xs), all(xs), sum(xs, 10), [[0] * 2 for _ in range(2)]]
def c23():
    a, *b, c = [1, 2, 3, 4]; (d, e), f = (5, 6), 7; g = h = []; g.append(1)
    m = [[0] * 3 for _ in range(2)]; m[0][1] = 5; m[1] = m[0]; m[1][2] = 6
    x, y = 1, 2; x, y = y, x
    return [a, b, c, d, e, f, h, m, x, y, [*b, *"xy"], {**{"a": 1}}, (lambda *a, **k: (a, k))(1, 2, z=3)]
def c24():
    def f(a, b=2, *args, c=3, **kw): return (a, b, args, c, kw)
    out = [f(1), f(1, 5, 6, 7, c=8, d=9), f(*[1, 2, 3], **{"c": 4})]
    try: f()
    except TypeError as e: out.append("TypeError")
    try: f(1, a=2)
    except TypeError as e: out.append("dup")
    return out
def c25():
    out = []
    for i in range(10):
        if i == 2: continue
        if i == 5: break
        out.append(i)
    else: out.append("none")
    n = 0
    while n < 3: n += 1
    else: out.append("else")
    for x in []: pass
    else: out.append("empty")
    return out + [n, i]
def c26():
    count = 0
    def inc():
        nonlocal count
        count += 1
        return count
    fs = [lambda x, i=i: x + i for i in range(3)]
    gs = [lambda: i for i in range(3)]
    return [inc(), inc(), count, [f(10) for f in fs], [g() for g in gs]]
def c27():
    def f(x):
        match x:
            case 0: return "zero"
            case [a, b]: return f"two {a} {b}"
            case [a, *r]: return f"list {a} {r}"
            case {"k": v}: return f"map {v}"
            case str(): return "text"
            case int() | float(): return "num"
            case None: return "none"
            case _: return "other"
    return [f(0), f([1, 2]), f([1, 2, 3]), f("s"), f(5), f(2.5), f(None), f((7, 8)), f(True)]
def c28():
    return [bool([]), bool("0"), not 0, None is None, 1 < 2 < 3, 1 < 3 < 2, 5 if [] else 6, [] or "d", 0 and 1 / 0, "a" and "b", 3 & 5, 3 | 5, 3 ^ 5, ~3, 1 << 5, 100 >> 3, True + True, isinstance(True, int), type(1).__name__, type("s") == str, type([]) is list, 5 != 5.0, hex(255), bin(5), oct(8), chr(65), ord("a"), 1_000]
def c29():
    a = [1, [2, 3]]; b = a; c = a[:]; d = copy.deepcopy(a); b.append(4); a[1].append(9)
    return [a, b, c, d, a is b, a is c, a == b, id(a) == id(b)]
def c30():
    s = "the quick brown the lazy the end"
    w = {}
    for x in s.split(): w[x] = w.get(x, 0) + 1
    return [sorted(w.items(), key=lambda kv: (-kv[1], kv[0]))[:3], " ".join(sorted(set(s.split()), key=len)[:0]), max(w.values()), list(enumerate("ab", 1)), list(zip([1, 2], "ab", (True, False))), list(map(str, [1, 2])), list(filter(None, [0, 1, "", "a"])), sorted("bca", reverse=True), list(range(10, 0, -3)), range(5)[2], len(range(0, 10, 3)), 4 in range(0, 10, 2), sum(x * x for x in range(4)), min(3, 1, 2), max("ab", "b"), max([], default=0), abs(-3), pow(2, 10, 1000), divmod(17, 5), round(-2.5), str(1.0), repr("it's"), repr('a"b')]
def c31():
    def walk(t, d=0):
        if isinstance(t, dict): return max((walk(v, d + 1) for v in t.values()), default=d)
        return d
    tree = {"a": {"b": {"c": 1}}, "d": 2}
    def flat(x): return [z for y in x for z in (flat(y) if isinstance(y, list) else [y])]
    return [walk(tree), flat([1, [2, [3, [4]]]]), [[j for j in range(i)] for i in range(4)], [(i, j) for i in range(3) for j in range(i) if (i + j) % 2]]
def c32():
    class Node:
        def __init__(self, v, nxt=None): self.v = v; self.next = nxt
    class L:
        def __init__(self): self.head = None; self.n = 0
        def add(self, v):
            node = Node(v)
            if not self.head: self.head = node
            else:
                cur = self.head
                while cur.next: cur = cur.next
                cur.next = node
            self.n += 1
        def rev(self):
            prev, cur = None, self.head
            while cur: cur.next, prev, cur = prev, cur, cur.next
            self.head = prev
        def __iter__(self):
            c = self.head
            while c: yield c.v; c = c.next
        def __str__(self): return "->".join(map(str, self))
    l = L()
    for i in range(4): l.add(i)
    a = str(l); l.rev()
    return [a, str(l), list(l), l.n, f"{l}"]
def c33():
    class It:
        def __init__(self, n): self.n = n; self.i = 0
        def __iter__(self): return self
        def __next__(self):
            if self.i >= self.n: raise StopIteration
            self.i += 1
            return self.i
    class T:
        def __lt__(self, o): return self.k < o.k
        def __init__(self, k): self.k = k
        def __call__(self, z): return self.k * z
        def __enter__(self): return self
    ts = sorted([T(3), T(1), T(2)])
    return [list(It(3)), sum(It(4)), [t.k for t in ts], ts[0](5), max(ts).k if False else 3, 2 in It(3)]
def c34():
    return [string.ascii_lowercase[:3], string.digits, "".join(chr(ord(c) + 1) for c in "HAL"), "a" "b", ("x"
        "y"), "tab\tq", 'q"q', "\u00e9", "\x41", r"\d", len("héllo"), "naïve"[2], ord("€"), "ß".isalpha(), sorted(["b", "B", "a", "A"]), sorted(["b", "B", "a"], key=str.lower), "abc" > "abd", "Zebra" < "apple"]
def c35():
    x = [3, 1, 2]
    y = sorted(x)
    x.append(0)
    t = (1, [2])
    t[1].append(3)
    s = "abc"
    s += "d"
    n = 10
    n //= 3; n **= 2; n -= 1; n *= 2; n %= 7
    f = 1.5
    f += 1
    b = 6
    b &= 3; b |= 8; b ^= 1; b <<= 2; b >>= 1
    return [x, y, t, s, n, f, b]
def c36():
    try: raise ValueError("bad", 3)
    except ValueError as e: a = (e.args, str(e), repr(e))
    try: raise KeyError("k")
    except LookupError as e: b = (type(e).__name__, str(e))
    try: assert 1 == 2, "no way"
    except AssertionError as e: c = str(e)
    try: raise RuntimeError
    except RuntimeError as e: d = (str(e), repr(e))
    def f():
        try: return "try"
        finally: a_ = 1
    def g():
        for i in range(3):
            try:
                if i == 1: continue
                if i == 2: break
            finally: out.append(i)
    out = []
    g()
    return [a, b, c, d, f(), out]
? str(c1()) == "[3, 2, [1, 2], True, False, 1, True, 'empty']"
? str(c2()) == "[V(4, 6), V(-2, -2), V(3, 6), V(3, 6), V(-1, -2), True, True, 5.0, 2, 'V(1, 2)', '   V(3, 4)|']"
? str(c3()) == "[[c3.<locals>.Card(rank=1, suit='S', tags=[]), c3.<locals>.Card(rank=3, suit='D', tags=[]), c3.<locals>.Card(rank=3, suit='H', tags=['x'])], '3H', True, []]"
? str(c4()) == "[['a1', 'a2', 'a3'], 8, ['A', 'A', 'sub B'], True, True, 3, 3]"
? str(c5()) == "['ZeroDivisionError:integer division or modulo by zero', 'IndexError:list index out of range', \"KeyError('k')'k'k\", 'ValueError', 'AttributeError', 'TypeError', 'AttributeError', ('code 7', 7), 'fin', 'again code 7']"
? str(c6()) == "[[0, 1, 1, 2, 3, 5, 8, 13], [0, 1, 1, 99], 0, 1, 6, 'end', [1, 1, 3, 5]]"
? str(c7()) == "['RED', 2, ['RED', 'BLUE'], True, P(x=1, y=2), 3, P(x=9, y=2), True, Q(a=5, b='z'), 'z', (5, 'z')]"
? str(c8()) == "[0.30000000000000004, 0.3333333333333333, 2.0, 0.5, 1e+20, 1e-07, 123456789.123, 5.0, 6.0, 2.0, 2.67, 2, 0, 1.5, 3, -3, True, 3.0, 1.4142135623730951, 0.25, 2.5]"
? str(c9()) == "['1234.57', '1,234.6', '    1234.568|', '1234.6      |', '   1234.6   |', '1.234568e+03', '1.23e+03', '1234.57', '25.6%', '00101010', '0xff', '-5', '+5', '3.00', '1e+10', '1e-05', 'True', 'None', '**ab**', '12   |', '1234.5678', \"[1, 'a']\", '1_000_000']"
? str(c10()) == "['3 items', 'a-1', '  2.2|7    |00042', 'ff 10 1.234568e+04', '%%', \"'q'\", 'x 2', '  a|b  |']"
? str(c11()) == f"['1 b', '2 1', '   3|1.00', '6 5', '1,234,567', '{{}}', \"'z'\"]"
? str(c12()) == "[['a', 'b', '', 'c'], ['a', 'b', 'c'], ['a', 'b c'], ['a.b', 'c'], '**abc**', '00x', '-005', 'hELLO wORLD', 'Hello World', 'a b c', 'abX', 4, -1, 'Test', 'a   b', True, True, True, False, True, ['one', 'two'], ('k', '=', 'v=w'), True, 'cba', 'bd', 'aaa', True, 2, True, 'STRASSE', 'É', 'àσж']"
? str(c13()) == f"[{{'a': 5, 'c': 3, 'z': [1]}}, ['a', 'c', 'z', 'q'], ['a', 'c', 'q', 'z'], None, 0, True, {{'x': 7, 'y': 1, 'z': 2}}, {{0: 'x', 1: 'y', 2: 'z'}}, {{'m': 1}}, 4, 'z', ('z', 2), ('y', 1), {{'x': 0, 'y': 1, 'z': 2, 'w': 0}}, True, {{'a': 0, 'b': 0}}, ('q', 9), ['z', 'y', 'x']]"
? str(c14()) == "[[1, 2, 3, 4], [3], [1, 2], [1, 2, 4], True, False, True, True, 3, True, [2], True, 2]"
? str(c15()) == f"[{{'a': [1], 'b': []}}, 2, [('i', 4), ('s', 4)], 0, 11, [('a', 3), ('b', 2)], [('a', 1)], [('a', 2), ('b', 1)], ['a', 'b'], ['i', 'i', 'i'], True]"
? str(c16()) == "[[0, 2, 3], [8, 7, 4, 0, 1, 2], 3, 0, 3, True, [2, 1, 0, 4, 7, 8], 2]"
? str(c17()) == "[[1, 2, 3, 'a'], [(1, 'a'), (1, 'b'), (2, 'a'), (2, 'b')], [(1, 2), (1, 3), (2, 1), (2, 3), (3, 1), (3, 2)], [('a', 'b', 'c'), ('a', 'b', 'd'), ('a', 'c', 'd'), ('b', 'c', 'd')], [('a', ['a', 'a']), ('b', ['b', 'b']), ('c', ['c']), ('a', ['a'])], [1, 3, 6, 10], [3, 3, 4, 4], [5, 7, 9], [1, 2], [3, 1], [(1, 'a'), (2, '-')], [(1, 2), (2, 3)], [1, 2, 3], [8, 9], [7, 7], ['a', 'b', 'a', 'b', 'a'], ['a', 'c'], [('a', 'a'), ('a', 'b'), ('b', 'a'), ('b', 'b')], [(1, 1), (1, 2), (2, 2)]]"
? str(c18()) == "[24, 5, ['c', 'b', 'a'], 1548008755920, [(1, 'b'), (0, 'c')], [4, 6]]"
? str(c19()) == "[0, [2, 3, 8, 5], [8, 5], [1, 2], 1, 3, 5, [1, 3, 3, 4, 5], 1, [2, 3, 8, 5]]"
? str(c20()) == f"[[('a', '1'), ('b', '2')], 'a b c', ['a', 'b', 'c'], ('10', '20'), 'bbb', False, 'world hello', 'a2b10', [1, 3, 5], {{'y': '2024', 'm': '05'}}, (None, 'b'), ['x', 'x'], None, 'zz', ['a', 'b'], 'a\\\\.b\\\\*c']"
? str(c21()) == "[6, 12, 4, 3628800, 10, 20, -2, 2, 4.0, True, 24, 5.0, -2, True, 3.0, 3.141592653589793, 3]"
? str(c22()) == "[[9, 5, 1, 2, 0], 3, [9, 70, 71, 72, 2, 0], [], [9, 5, 1, 2, 0, 9, 5, 1, 2, 0], [0, 0, 0], [2, 0], [], [9, 1, 0], True, [1, 2], 1, True, False, 27, [[0, 0], [0, 0]]]"
? str(c23()) == f"[1, [2, 3], 4, 5, 6, 7, [1], [[0, 5, 6], [0, 5, 6]], 2, 1, [2, 3, 'x', 'y'], {{'a': 1}}, ((1, 2), {{'z': 3}})]"
? str(c24()) == f"[(1, 2, (), 3, {{}}), (1, 5, (6, 7), 8, {{'d': 9}}), (1, 2, (3,), 4, {{}}), 'TypeError', 'dup']"
? str(c25()) == "[0, 1, 3, 4, 'else', 'empty', 3, 5]"
? str(c26()) == "[1, 2, 2, [10, 11, 12], [2, 2, 2]]"
? str(c27()) == "['zero', 'two 1 2', 'list 1 [2, 3]', 'text', 'num', 'num', 'none', 'two 7 8', 'num']"
? str(c28()) == "[False, True, True, True, True, False, 6, 'd', 0, 'b', 1, 7, 6, -4, 32, 12, 2, True, 'int', True, True, False, '0xff', '0b101', '0o10', 'A', 97, 1000]"
? str(c29()) == "[[1, [2, 3, 9], 4], [1, [2, 3, 9], 4], [1, [2, 3, 9]], [1, [2, 3]], True, False, True, True]"
? str(c30()) == "[[('the', 3), ('brown', 1), ('end', 1)], '', 3, [(1, 'a'), (2, 'b')], [(1, 'a', True), (2, 'b', False)], ['1', '2'], [1, 'a'], ['c', 'b', 'a'], [10, 7, 4, 1], 2, 4, True, 14, 1, 'b', 0, 3, 24, (3, 2), -2, '1.0', '\"it\\'s\"', '\\'a\"b\\'']"
? str(c31()) == "[3, [1, 2, 3, 4], [[], [0], [0, 1], [0, 1, 2]], [(1, 0), (2, 1)]]"
? str(c32()) == "['0->1->2->3', '3->2->1->0', [3, 2, 1, 0], 4, '3->2->1->0']"
? str(c33()) == "[[1, 2, 3], 10, [1, 2, 3], 5, 3, True]"
? str(c34()) == "['abc', '0123456789', 'IBM', 'ab', 'xy', 'tab\\tq', 'q\"q', 'é', 'A', '\\\\d', 5, 'ï', 8364, True, ['A', 'B', 'a', 'b'], ['a', 'b', 'B'], False, True]"
? str(c35()) == "[[3, 1, 2, 0], [1, 2, 3], (1, [2, 3]), 'abcd', 2, 2.5, 22]"
? str(c36()) == "[(('bad', 3), \"('bad', 3)\", \"ValueError('bad', 3)\"), ('KeyError', \"'k'\"), 'no way', ('', 'RuntimeError()'), 'try', [0, 1, 2]]"
