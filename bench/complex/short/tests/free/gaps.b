!b gaps
def r1():
    def runs(spans, k):
        ev = sorted([(s, -1) for s, e in spans] + [(e, 1) for s, e in spans])
        out = []
        c = 0
        a = 0
        for t, x in ev:
            p = c
            c -= x
            if p < k <= c:
                a = t
            elif c < k <= p:
                out.append((a, t))
        return out
    v = [(0, 100), (0, 50), (50, 100), (160, 200), (259, 300), (300, 320), (310, 330)]
    return (runs(v, 2), runs(v, 1))
def r2():
    r = []
    for g in [[1, 2], [3, 9], []]:
        for x in g:
            if x > 5:
                r.append("big")
                break
        else:
            r.append("small")
    return r
def r3():
    i = 0
    while i < 5:
        i += 1
        if i == 9:
            break
    else:
        i = 100
    return i
def r4():
    s = frozenset()
    t = s | {3}
    return (len(s), sorted(t), 3 in t)
def r5():
    return "{:02d}:{:02d}".format(*divmod(125, 60))
def seq(text, p, d):
    out = []
    while p < len(text) and text[p] != ")":
        k = 2
        if text[p] == "(":
            u, p = seq(text, p + 1, d + 1)
        else:
            u = [text[p]]
        p += 1
        out += u * k
    return out, p
def r6():
    return seq("a(bc)", 0, 0)[0]
def rep(text):
    p = 0
    def go(d):
        nonlocal p
        out = []
        while p < len(text):
            c = text[p]
            if c == ")":
                break
            if c in "ab":
                p += 1
                u = [c]
            else:
                p += 1
                u = go(d + 1)
                p += 1
            out += u * 2
        return out
    return go(0)
def r7():
    return rep("a(b)")
def r8():
    def f(c, w):
        if w:
            if c in ("(", "-"):
                return "x"
        return c
    return [f("(", True), f("a", True)]
def r9():
    U = {chr(c): chr(c + 32) for c in range(65, 91)}
    return "AbC dE".translate(str.maketrans(U)) + "abc".translate(str.maketrans({"a": "", "b": "xy"}))
def r10():
    r = []
    for n in range(2, 12):
        for d in range(2, n):
            if n % d == 0:
                break
        else:
            r.append(n)
            continue
        r.append(-n)
    return r
def r11():
    def find(xs, v):
        for i, x in enumerate(xs):
            if x == v:
                return i
        else:
            return -1
    return (find([1, 2], 2), find([1, 2], 5))
def r12():
    for x in []:
        pass
    else:
        x = 5
    return x
def r13():
    n = 3
    for i in range(4):
        if i % 2 == 0:
            continue
        for j in range(3):
            if j == 9: break
        else:
            n += 1
    else:
        n *= 10
    return n
def r14():
    return "{}-{}-{x}".format(1, *(2, 3), x="z")
def s1():
    return re.findall(r"[a-z.]+", "Ab.c", flags=re.I) + re.findall(r"a.", "a\n", re.S) + [re.sub("b", "x", "aB", flags=re.I)]
def s2():
    h = ["a", "b", "c"]
    best = None
    def go(i, u, p):
        nonlocal best
        if i == len(h):
            l = [c for c in h if not any(c in m for m in p)]
            k = (len(l), len(p))
            if best is None or k < best:
                best = k
            return
        go(i + 1, u, p)
        go(i + 1, u, p + [[h[i]]])
    go(0, [], [])
    return best
def s3():
    a = [[]]
    for m in [["a"], ["b"]]:
        a += [x + [m] for x in a if not any(c in y for y in x for c in m)]
    return a
def s4():
    n = 0
    for x in [3, 5]:
        n += x > 4
        n = n + (x == 3)
    return n
def s5():
    def g(k):
        return k > 1
    def h(k):
        return k
    r = 0
    for f in (g, h):
        r += f(5)
    return r
def s6():
    r = []
    for a, x in [(1, True), (2, False)]:
        v = x
        if r and r[-1][1] == v:
            r[-1] = (r[-1][0], v)
        else:
            r.append((a, v))
    return r
def s7():
    t = [0, 0, 0]
    t[1] = 2 > 1
    return sum(t)
def s8():
    x = 1 if True else False
    return [x + 1, max(3 > 2, 0), sum([3 > 2, 1 > 2, 4 > 1])]
def s9():
    t = "a(bc)"
    p = 0
    def group(d):
        nonlocal p
        o = []
        c = 0
        while p < len(t):
            h = t[p]
            if h == ')':
                break
            p += 1
            if h == '(':
                s, k = group(d + 1)
                if not k:
                    return [], 0
                p += 1
            else:
                s = [h]
            c += 1
            o += s
        return o, c
    return group(0)
def s10():
    return [1 == True, (3 > 2) > 0, (3 > 2) != 1, 0 < (1 > 0) < 2, 1 == (2 > 3)]
def s11():
    r = 0
    for x in [1, 2]:
        r = x > 1
    return r
def s12():
    d = {}
    for w in ["a", "b", "a"]:
        d[w] = d.get(w, 0) + (w == "a")
    return d
def u1():
    text = "a(b)c"
    i = 0
    def seq(depth):
        nonlocal i
        out = []
        while True:
            if i >= len(text) or text[i] == ")":
                return out
            c = text[i]
            i += 1
            if c == "(":
                g = seq(depth + 1)
                i += 1
            else:
                g = [c]
            out += g * 2
    return seq(0), i
def u2():
    def first(s):
        i = 0
        while True:
            if s[i] == "x":
                return [i]
            i += 1
    return first("abx") + [7]
def u3():
    o = []
    for m in re.finditer(r"(\d+)|([a-z])| +", "12a b"):
        n, w = m.groups()
        if n is not None and n in "0123": o.append(n)
        elif w is not None and w in "abc" and len(w) == 1: o.append(w)
        elif w is None or w in "xyz": o.append("-")
    return o
def u4():
    r = []
    for s in ["a", "b", "q"]:
        m = re.match(r"(a)|(b)", s)
        if m is None or m[1] is None or m[1] == "z": r.append("no")
        elif m[1] is not None and m[1] in "abc" and len(m[1]) == 1: r.append("yes" + m[1])
    return r
def u5():
    o = [(a if n == "" else a + "#" + n) for a, n in re.findall(r"([a-z]+)([0-9]+)?", "ab12c")]
    m = re.fullmatch(r"([0-9]{4})(-[0-9]{2})?", "2024")
    return o, m[1], int((m[2] or "-0")[1:])
def u6():
    d = {"a": None, "b": 3}
    def f(k):
        v = d.get(k)
        return v is not None and v + 1 > 3, v is None or v + 1 < 3
    return f("a"), f("b"), f("c")
def x1():
    d = {"a": None, "b": 3}
    return [d.get(k) is None for k in "abc"], [d.get(k) or 7 for k in "abc"], ["y" if d.get(k) else "n" for k in "abc"]
def x2():
    d = {}
    d["b"] = 3
    d["a"] = None
    r = []
    for k in "abc":
        v = d.get(k)
        if v is None: r.append("none")
        else: r.append(str(v + 1))
    return r
def x3():
    def h(xs):
        return next((x for x in xs if x != 3), None) is None
    return h([3, None, 4]), h([3, 5, None])
def x4():
    d = {"a": None, "b": "q"}
    return d.get("a"), d.get("b"), d.get("z"), str(d.get("a")), f"{d.get('b')}"
def x5():
    seen = {}
    def f(k):
        if k in seen: return seen[k]
        seen[k] = None if k < 2 else k * 2
        return seen[k]
    return f(1), f(3), f(1), seen.get(1), seen.get(3), seen.get(4)
def x6():
    d = {"a": [None, 2]}
    p = d.get("a")
    q = d["a"][0]
    return p[1], q is None, d.get("b") is None
def x7():
    d = {"a": 0}
    d["c"] = None
    e = d.pop("c", None)
    f = d.pop("z", None)
    return e is None, f is None, d
? str(r1()) == "([(0, 100), (300, 300), (310, 320)], [(0, 100), (160, 200), (259, 330)])"
? str(r2()) == "['small', 'big', 'small']"
? str(r3()) == "100"
? str(r4()) == "(0, [3], True)"
? str(r5()) == "02:05"
? str(r6()) == "['a', 'a', 'b', 'b', 'c', 'c', 'b', 'b', 'c', 'c']"
? str(r7()) == "['a', 'a', 'b', 'b', 'b', 'b']"
? str(r8()) == "['x', 'a']"
? str(r9()) == "abc dexyc"
? str(r10()) == "[2, 3, -4, 5, -6, 7, -8, -9, -10, 11]"
? str(r11()) == "(1, -1)"
? str(r12()) == "5"
? str(r13()) == "50"
? str(r14()) == "1-2-z"
? str(s1()) == "['Ab.c', 'a\\n', 'ax']"
? str(s2()) == "(0, 3)"
? str(s3()) == "[[], [['a']], [['b']], [['a'], ['b']]]"
? str(s4()) == "2"
? str(s5()) == "6"
? str(s6()) == "[(1, True), (2, False)]"
? str(s7()) == "1"
? str(s8()) == "[2, True, 2]"
? str(s9()) == "(['a', 'b', 'c'], 2)"
? str(s10()) == "[True, True, False, True, False]"
? str(s11()) == "True"
? str(s12()) == f"{{'a': 2, 'b': 0}}"
? str(u1()) == "(['a', 'a', 'b', 'b', 'b', 'b', 'c', 'c'], 5)"
? str(u2()) == "[2, 7]"
? str(u3()) == "['12', 'a', '-', 'b']"
? str(u4()) == "['yesa', 'no', 'no']"
? str(u5()) == "(['ab#12', 'c'], '2024', 0)"
? str(u6()) == "((False, True), (True, False), (False, True))"
? str(x1()) == "([True, False, True], [7, 3, 7], ['n', 'y', 'n'])"
? str(x2()) == "['none', '4', 'none']"
? str(x3()) == "(True, False)"
? str(x4()) == "(None, 'q', None, 'None', 'q')"
? str(x5()) == "(None, 6, None, None, 6, None)"
? str(x6()) == "(2, True, True)"
? str(x7()) == f"(True, True, {{'a': 0}})"
