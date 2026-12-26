!b programs
def m1():
    class Shape(ABC):
        @abstractmethod
        def area(self) -> float: ...
        def describe(self) -> str: return f"{self.__class__.__name__} with area {self.area():.2f}"
    class Circle(Shape):
        def __init__(self, r: float) -> None: self.r = r
        def area(self) -> float: return math.pi * self.r ** 2
    class Rect(Shape):
        def __init__(self, w, h): self.w, self.h = w, h
        def area(self): return self.w * self.h
    shapes: List[Shape] = [Circle(1.5), Rect(2, 3.5)]
    return [s.describe() for s in shapes] + [f"{sum(s.area() for s in shapes):.3f}"]
def m2():
    class Account:
        def __init__(self, owner, balance=0):
            self.owner = owner
            self._balance = balance
            self.history = []
        @property
        def balance(self): return self._balance
        @balance.setter
        def balance(self, v):
            if v < 0: raise ValueError("negative")
            self._balance = v
        def withdraw(self, n):
            if n > self._balance: raise ValueError(f"insufficient funds: {self._balance} < {n}")
            self._balance -= n
            self.history.append(("w", n))
    a = Account("x", 100)
    a.withdraw(30); a.balance = 50
    out = [a.balance, a.history]
    for n in (60, -1):
        try:
            if n < 0: a.balance = n
            else: a.withdraw(n)
        except ValueError as e: out.append(str(e))
    return out
def m3():
    tokens = re.findall(r"\s*(?:(\d+\.?\d*)|(.))", "3 + 4.5 * (2 - 1)")
    pos = 0
    def peek(): return tokens[pos] if pos < len(tokens) else (None, None)
    def expr():
        nonlocal pos
        v = term()
        while peek()[1] in ("+", "-"):
            op = tokens[pos][1]; pos += 1
            r = term()
            v = v + r if op == "+" else v - r
        return v
    def term():
        nonlocal pos
        v = atom()
        while peek()[1] in ("*", "/"):
            op = tokens[pos][1]; pos += 1
            r = atom()
            v = v * r if op == "*" else v / r
        return v
    def atom():
        nonlocal pos
        n, o = tokens[pos]; pos += 1
        if o == "(":
            v = expr(); pos += 1
            return v
        return float(n)
    return expr()
def m4():
    graph = {"a": {"b": 1, "c": 4}, "b": {"c": 2, "d": 5}, "c": {"d": 1}, "d": {}}
    dist = {k: float("inf") for k in graph}
    dist["a"] = 0
    pq = [(0, "a")]; prev = {}
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist[u]: continue
        for v, w in graph[u].items():
            nd = d + w
            if nd < dist[v]:
                dist[v] = nd; prev[v] = u
                heapq.heappush(pq, (nd, v))
    path = []; cur = "d"
    while cur is not None:
        path.append(cur); cur = prev.get(cur)
    return dist, path[::-1]
def m5():
    class Color(Enum):
        RED = auto()
        GREEN = auto()
        def next(self):
            m = list(Color)
            return m[(m.index(self) + 1) % len(m)]
    return [Color.RED.next().name, Color.GREEN.next().value, Color["RED"].name, Color.RED is Color.RED, str(Color.RED), repr(Color.GREEN), {Color.RED: 1}[Color.RED], [c.value for c in Color]]
def m6():
    def timed(f):
        calls = []
        @wraps(f)
        def inner(*a, **k):
            calls.append(a)
            return f(*a, **k)
        inner.calls = calls
        return inner
    @timed
    def add(a, b=1): return a + b
    add(1); add(2, b=5)
    return [add(3), add.calls, add.__name__]
def m7():
    text = """the cat sat
on the mat
the end"""
    c = Counter(text.split())
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    w = max(map(len, c))
    table = "\n".join(f"{k:<{w}} {v:>3}" for k, v in sorted(c.items(), key=lambda t: (-t[1], t[0])))
    return [lines, table, c.most_common(1)[0]]
def m8():
    @dataclass
    class Item:
        name: str
        price: float
        qty: int = 1
        @property
        def total(self): return self.price * self.qty
    @dataclass
    class Cart:
        items: List[Item] = field(default_factory=list)
        def add(self, *a, **k): self.items.append(Item(*a, **k)); return self
        def __len__(self): return len(self.items)
        def total(self): return sum(i.total for i in self.items)
    c = Cart().add("a", 1.25, 4).add("b", 2.0).add(name="c", price=0.1, qty=3)
    r = replace(c.items[0], qty=1)
    return [len(c), round(c.total(), 2), r.total, asdict(r), c.items[1].name, sorted(c.items, key=lambda i: i.price)[0].name]
def m9():
    grid = [list("#.#"), list("..."), list("#.#")]
    def flood(r, c, seen=None):
        seen = seen if seen is not None else set()
        if not (0 <= r < 3 and 0 <= c < 3) or grid[r][c] == "#" or (r, c) in seen: return seen
        seen.add((r, c))
        for dr, dc in ((0, 1), (1, 0), (0, -1), (-1, 0)): flood(r + dr, c + dc, seen)
        return seen
    s = flood(1, 1)
    return [len(s), sorted(s), ["".join(r) for r in zip(*grid)], [[*row][::-1] for row in grid][0]]
def m10():
    def solve(n):
        sols = []
        def place(r, cols, d1, d2, acc):
            if r == n: sols.append(acc[:]); return
            for c in range(n):
                if c in cols or r + c in d1 or r - c in d2: continue
                place(r + 1, cols | {c}, d1 | {r + c}, d2 | {r - c}, acc + [c])
        place(0, set(), set(), set(), [])
        return sols
    return [len(solve(6)), solve(4)]
def m11():
    @lru_cache(None)
    def lcs(a, b):
        if not a or not b: return ""
        if a[0] == b[0]: return a[0] + lcs(a[1:], b[1:])
        x, y = lcs(a[1:], b), lcs(a, b[1:])
        return x if len(x) >= len(y) else y
    return lcs("AGGTAB", "GXTXAYB")
def m12():
    class Matrix:
        def __init__(self, rows): self.rows = [list(r) for r in rows]
        def __matmul__(self, o): return Matrix([[sum(a * b for a, b in zip(r, c)) for c in zip(*o.rows)] for r in self.rows])
        def __getitem__(self, ij): i, j = ij; return self.rows[i][j]
        def __setitem__(self, ij, v): self.rows[ij[0]][ij[1]] = v
        def __eq__(self, o): return self.rows == o.rows
        def __repr__(self): return "Matrix(" + ", ".join(map(str, self.rows)) + ")"
    m = Matrix([[1, 2], [3, 4]]); i = Matrix([[1, 0], [0, 1]])
    m[0, 0] = 5
    return [m @ i == m, m[1, 0], repr(m @ m)]
def m13():
    def parse(s):
        i = 0
        def val():
            nonlocal i
            while s[i] in " \n": i += 1
            if s[i] == "[":
                i += 1; out = []
                while True:
                    while s[i] in " ,": i += 1
                    if s[i] == "]": i += 1; return out
                    out.append(val())
            if s[i] == '"':
                j = s.index('"', i + 1); r = s[i + 1:j]; i = j + 1; return r
            j = i
            while j < len(s) and (s[j].isdigit() or s[j] in "-."): j += 1
            t = s[i:j]; i = j
            return float(t) if "." in t else int(t)
        return val()
    return parse('[1, [2.5, "x y"], [], -3]')
def m14():
    data = [("eng", "ann", 100), ("ops", "bob", 80), ("eng", "cat", 120)]
    by = defaultdict(list)
    for d, n, s in data: by[d].append((n, s))
    out = {}
    for d in sorted(by):
        ss = [s for _, s in by[d]]
        out[d] = {"n": len(ss), "avg": sum(ss) / len(ss), "top": max(by[d], key=lambda t: t[1])[0]}
    return out
def m15():
    out = []
    def log(msg, *args, sep=" ", end="\n"): out.append(sep.join(map(str, (msg, *args))) + end)
    log("a", 1, 2.5, None, [1, "x"]); log("b", sep="-"); log("c", "d", sep="-", end="")
    return out
def m16():
    s = "Hello, World"
    vowels = sum(1 for c in s if c.lower() in "aeiou")
    caesar = "".join(chr((ord(c) - 65 + 3) % 26 + 65) if c.isupper() else chr((ord(c) - 97 + 3) % 26 + 97) if c.islower() else c for c in s)
    rle = "".join(f"{k}{len(list(g))}" for k, g in itertools.groupby("aaabbc"))
    return [vowels, caesar, rle, s[-5:], s.lower().count("l"), "-".join(reversed("abc")), s.split(", "), " ".join(w.capitalize() for w in "foo bar".split()), s.encode() == s.encode(), all(c.isalpha() or c in ", " for c in s)]
def m17():
    class Tree:
        def __init__(self): self.root = None
        class Node:
            def __init__(self, k): self.k = k; self.l = self.r = None
        def insert(self, k):
            if self.root is None: self.root = Tree.Node(k); return True
            n = self.root
            while True:
                if k == n.k: return False
                if k < n.k:
                    if n.l is None: n.l = Tree.Node(k); return True
                    n = n.l
                else:
                    if n.r is None: n.r = Tree.Node(k); return True
                    n = n.r
        def walk(self):
            def go(n):
                if n:
                    yield from go(n.l); yield n.k; yield from go(n.r)
            return list(go(self.root))
        def height(self):
            def h(n): return 0 if n is None else 1 + max(h(n.l), h(n.r))
            return h(self.root)
    t = Tree()
    r = [t.insert(k) for k in (5, 2, 8, 2, 9, 1)]
    return [r, t.walk(), t.height()]
def m18():
    inventory = {}
    log = []
    for line in "add apple 5\nsell apple 3\nsell pear 1\nadd apple x\nsell apple 9".split("\n"):
        cmd, name, q = line.split()
        try:
            q = int(q)
            if cmd == "add": inventory[name] = inventory.get(name, 0) + q
            elif cmd == "sell":
                if inventory[name] < q: raise RuntimeError(f"only {inventory[name]} {name}")
                inventory[name] -= q
        except KeyError as e: log.append(f"no such item {e}")
        except ValueError as e: log.append(f"bad: {e}")
        except RuntimeError as e: log.append(e.args[0])
        else: log.append("ok")
    return inventory, log
def m19():
    x = 10
    s = f"{x:>5}|{x:<5}|{x:^5}|{x:05}|{x:x}|{x:b}|{x / 3:.3f}|{x!r}|{'a' if x > 5 else 'b'}|{x=}|{[i for i in range(3)]}|{ {'k': 1}['k'] }|{x:,}|{-x:+}|{0.5:%}"
    w = 8
    return [s, f"{'t':-^{w}}", f"{3.14159:.{2}f}", f"{{}}", f"{'q':>{w - 3}}"]
def m20():
    xs = [3, 1, 2]
    a = sorted(xs, reverse=True); b = xs[::-1]; c = [x for x in xs if x > 1 and x < 3 or x == 1]
    while xs: xs.pop()
    n, r = divmod(100, 7); lo, *mid, hi = sorted([5, 3, 9, 1])
    swap = {v: k for k, v in {"a": 1}.items()}
    t = (1,) + (2, 3); u = t * 2; v = t[1:]
    return [a, b, c, xs, n, r, lo, mid, hi, swap, u, v, 7 in t, t.index(2), t.count(1), not xs, len(u), hash((1, 2)) == hash((1, 2)), 0 if xs else -1]
def m21():
    class LRU:
        def __init__(self, cap): self.cap = cap; self.d = OrderedDict()
        def get(self, k):
            if k not in self.d: return -1
            self.d.move_to_end(k)
            return self.d[k]
        def put(self, k, v):
            if k in self.d: self.d.move_to_end(k)
            self.d[k] = v
            if len(self.d) > self.cap: self.d.popitem(last=False)
    c = LRU(2); c.put(1, 1); c.put(2, 2); a = c.get(1); c.put(3, 3)
    return [a, c.get(2), c.get(3), list(c.d)]
def m22():
    class Err(Exception):
        def __init__(self, line, msg):
            super().__init__(msg); self.line = line
        def __str__(self): return f"line {self.line}: {self.args[0]}"
    def check(ls):
        for i, l in enumerate(ls, 1):
            if l.count("(") != l.count(")"): raise Err(i, "unbalanced")
        return "fine"
    out = [check(["(a)"])]
    try: check(["()", "(("])
    except Err as e: out += [str(e), e.line, isinstance(e, Exception)]
    return out
def m23():
    seen, dup = set(), []
    for x in [1, 2, 1, 3, 2]: (dup.append(x) if x in seen else seen.add(x))
    primes = [n for n in range(2, 30) if all(n % d for d in range(2, int(n ** 0.5) + 1))]
    pascal = [[1]]
    for _ in range(4): pascal.append([1] + [a + b for a, b in zip(pascal[-1], pascal[-1][1:])] + [1])
    fizz = ["Fizz" * (i % 3 == 0) + "Buzz" * (i % 5 == 0) or i for i in range(1, 16)]
    return [dup, primes, pascal, fizz, sum(map(int, str(2 ** 40))), "".join(sorted("hello")), int("1010", 2), int("ff", base=16), bin(10)[2:].zfill(8)]
def m24():
    def gen():
        x = yield_count = 0
        while True:
            yield_count += 1
            yield yield_count * 2
    g = gen() if False else iter([2, 4, 6])
    it = iter("ab")
    try:
        while True: next(it)
    except StopIteration: done = True
    chunk = lambda l, n: [l[i:i + n] for i in range(0, len(l), n)]
    return [next(g), next(g), done, chunk([1, 2, 3, 4, 5], 2), list(zip(*[iter(range(6))] * 2)), next((i for i in itertools.count(1) if i * i > 50), None), list(itertools.takewhile(lambda i: i < 4, itertools.count())), [i for i, _ in zip(itertools.count(10), "ab")]]
def m25():
    roman = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
    def to(n):
        r = ""
        for v, s in roman:
            while n >= v: r += s; n -= v
        return r
    def back(s):
        d = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
        return sum(-d[a] if d[a] < d.get(b, 0) else d[a] for a, b in zip(s, s[1:] + " "))
    return [to(1994), back("MCMXCIV"), [to(i) for i in (4, 9, 14)]]
? str(m1()) == "['Circle with area 7.07', 'Rect with area 7.00', '14.069']"
? str(m2()) == "[50, [('w', 30)], 'insufficient funds: 50 < 60', 'negative']"
? str(m3()) == "7.5"
? str(m4()) == f"({{'a': 0, 'b': 1, 'c': 3, 'd': 4}}, ['a', 'b', 'c', 'd'])"
? str(m5()) == "['GREEN', 1, 'RED', True, 'Color.RED', '<Color.GREEN: 2>', 1, [1, 2]]"
? str(m6()) == "[4, [(1,), (2,), (3,)], 'add']"
? str(m7()) == "[['the cat sat', 'on the mat', 'the end'], 'the   3\\ncat   1\\nend   1\\nmat   1\\non    1\\nsat   1', ('the', 3)]"
? str(m8()) == f"[3, 7.3, 1.25, {{'name': 'a', 'price': 1.25, 'qty': 1}}, 'b', 'c']"
? str(m9()) == "[5, [(0, 1), (1, 0), (1, 1), (1, 2), (2, 1)], ['#.#', '...', '#.#'], ['#', '.', '#']]"
? str(m10()) == "[4, [[1, 3, 0, 2], [2, 0, 3, 1]]]"
? str(m11()) == "GTAB"
? str(m12()) == "[True, 3, 'Matrix([31, 18], [27, 22])']"
? str(m13()) == "[1, [2.5, 'x y'], [], -3]"
? str(m14()) == f"{{'eng': {{'n': 2, 'avg': 110.0, 'top': 'cat'}}, 'ops': {{'n': 1, 'avg': 80.0, 'top': 'bob'}}}}"
? str(m15()) == "[\"a 1 2.5 None [1, 'x']\\n\", 'b\\n', 'c-d']"
? str(m16()) == "[3, 'Khoor, Zruog', 'a3b2c1', 'World', 3, 'c-b-a', ['Hello', 'World'], 'Foo Bar', True, True]"
? str(m17()) == "[[True, True, True, False, True, True], [1, 2, 5, 8, 9], 3]"
? str(m18()) == f"({{'apple': 2}}, ['ok', 'ok', \"no such item 'pear'\", \"bad: invalid literal for int() with base 10: 'x'\", 'only 2 apple'])"
? str(m19()) == f"['   10|10   | 10  |00010|a|1010|3.333|10|a|x=10|[0, 1, 2]|1|10|-10|50.000000%', '---t----', '3.14', '{{}}', '    q']"
? str(m20()) == f"[[3, 2, 1], [2, 1, 3], [1, 2], [], 14, 2, 1, [3, 5], 9, {{1: 'a'}}, (1, 2, 3, 1, 2, 3), (2, 3), False, 1, 1, True, 6, True, -1]"
? str(m21()) == "[1, -1, 3, [1, 3]]"
? str(m22()) == "['fine', 'line 2: unbalanced', 2, True]"
? str(m23()) == "[[1, 2], [2, 3, 5, 7, 11, 13, 17, 19, 23, 29], [[1], [1, 1], [1, 2, 1], [1, 3, 3, 1], [1, 4, 6, 4, 1]], [1, 2, 'Fizz', 4, 'Buzz', 'Fizz', 7, 8, 'Fizz', 'Buzz', 11, 'Fizz', 13, 14, 'FizzBuzz'], 61, 'ehllo', 10, 255, '00001010']"
? str(m24()) == "[2, 4, True, [[1, 2], [3, 4], [5]], [(0, 1), (2, 3), (4, 5)], 8, [0, 1, 2, 3], [10, 11]]"
? str(m25()) == "['MCMXCIV', 1994, ['IV', 'IX', 'XIV']]"
