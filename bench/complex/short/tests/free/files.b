!b files
def push(xs, x):
    xs.append(x)
    return xs
def put(d, k, v):
    d[k] = v
    return d
def grow(g):
    r = g[0]
    r.append(7)
    return g
def silent(g):
    r = g[0]
    r.append(7)
def deep(g):
    for r in g:
        r.append(0)
    return len(g)
def d1():
    a = []
    b = push(a, 1)
    return a, b
def d2():
    a = []
    push(a, 1)
    push(a, 2)
    return a
def d3():
    a = []
    a = push(a, 1)
    a = push(a, 2)
    return a
def d4():
    d = {}
    e = put(d, "x", 1)
    e["y"] = 2
    return sorted(d)
def d5():
    g = [[1], [2]]
    grow(g)
    return g
def d6():
    g = [[1], [2]]
    h = grow(g)
    return h
def d7():
    g = [[1], [2]]
    silent(g)
    return g
def d8():
    g = [[1], [2]]
    n = deep(g)
    return n, g
def d9():
    a = [1]
    return len(push(a, 2)), len(a)
def d10():
    a = [1]
    for i in range(3):
        a = push(a, i)
    return a
def d11():
    a = [1]
    b = [push(a, 2), push(a, 3)]
    return b
def addall(xs, ys):
    xs += ys
def add1(xs, y):
    xs += [y]
def fresh(xs):
    xs = list(xs)
    xs += [1]
    return xs
def more(xs, ys):
    xs += ys
    return xs
def through(xs):
    more(xs, [5])
    return len(xs)
def e1():
    a = [0]
    addall(a, [1, 2])
    return a
def e2():
    a = [0]
    add1(a, 4)
    return a
def e3():
    a = [0]
    b = fresh(a)
    return a, b
def e4():
    a = [0]
    a = more(a, [1])
    a = more(a, [2])
    return a
def e5():
    a = [0]
    n = through(a)
    return n, a
def e6():
    a = [0]
    return through(a)
def e7():
    t = 5
    def bump(n):
        n += 1
        return n
    return bump(t), t
def pop2(st):
    return st.pop() + st.pop()
def f1():
    return [pop2([1, 2, x]) for x in range(3)]
def f2():
    a = [1, 2, 3, 4]
    return [pop2(a) for x in range(2)], a
def f3():
    rows = [[1, 2, 3], [4, 5, 6]]
    s = [pop2(r) for r in rows]
    return s, rows
def f4():
    rows = [[1, 2, 3], [4, 5, 6]]
    return [pop2(r[:]) for r in rows], rows
def f5():
    rows = [[1], [4]]
    for r in rows:
        addall(r, [9])
    return rows
def f6():
    a = [1, 2, 3, 4, 5]
    if len(a) > 3 and pop2(a) > 3:
        a.append(0)
    return a
def f7():
    a = [3, 1, 2]
    b = sorted(a, key=lambda x: pop2([x, 0]))
    return a, b
def f8():
    rows = [[1, 2, 3], [4, 5, 6]]
    return [pop2(r) for r in rows]
? str(d1()) == "([1], [1])"
? str(d2()) == "[1, 2]"
? str(d3()) == "[1, 2]"
? str(d4()) == "['x', 'y']"
? str(d5()) == "[[1, 7], [2]]"
? str(d6()) == "[[1, 7], [2]]"
? str(d7()) == "[[1, 7], [2]]"
? str(d8()) == "(2, [[1, 0], [2, 0]])"
? str(d9()) == "(2, 2)"
? str(d10()) == "[1, 0, 1, 2]"
? str(d11()) == "[[1, 2, 3], [1, 2, 3]]"
? str(e1()) == "[0, 1, 2]"
? str(e2()) == "[0, 4]"
? str(e3()) == "([0], [0, 1])"
? str(e4()) == "[0, 1, 2]"
? str(e5()) == "(2, [0, 5])"
? str(e6()) == "2"
? str(e7()) == "(6, 5)"
? str(f1()) == "[2, 3, 4]"
? str(f2()) == "([7, 3], [])"
? str(f3()) == "([5, 11], [[1], [4]])"
? str(f4()) == "([5, 11], [[1, 2, 3], [4, 5, 6]])"
? str(f5()) == "[[1, 9], [4, 9]]"
? str(f6()) == "[1, 2, 3, 0]"
? str(f7()) == "([3, 1, 2], [1, 2, 3])"
? str(f8()) == "[5, 11]"
