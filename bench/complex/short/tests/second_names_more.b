!b second_names_more
a1()
  g = [[1 2] [3 4]]
  r = g[1]
  r[0] += 10
  r.append(5)
  g
a2()
  a = [1 2]
  b = a
  a.append(3)
  b
a3()
  a = [1 2]
  b = a
  a = a + [3]
  a b
a4()
  a = [1 2]
  b = a
  a += [3]
  a b
a5()
  d = {"x": [1]}
  v = d["x"]
  d["x"] = [9]
  v.append(2)
  d v
a6()
  d = {}
  for w in ["ab" "ac" "bd"]
    d.setdefault(w[0] []).append(w)
  l = d["a"]
  l.reverse()
  d
a7()
  rows = [[0] * 3 for _ in range(2)]
  for i r in enumerate(rows)
    for j in range(3)
      r[j] = i * 3 + j
  rows
a8()
  out = []
  cur = []
  for x in [1 2 0 3 0 4]
    if x == 0
      out.append(cur)
      cur = []
    else
      cur.append(x)
  out.append(cur)
  out
a9()
  out = [[]]
  for x in [1 2 0 3]
    if x == 0
      out.append([])
    else
      out[-1].append(x)
  out
a11()
  out = []
  path = [1]
  out.append(path[:])
  path.append(2)
  out.append(list(path))
  out
a13()
  q = [[3 0] [2 0]]
  q.sort()
  x = q[0]
  x[1] += 1
  q
a14()
  s = [[1] [2]]
  t = s.pop()
  t.append(3)
  s t
a15()
  g = [[1 2] [3 4]]
  h = g[:]
  h[0] = [9]
  g h
a16()
  g = [[1 2] [3 4]]
  a b = g
  a[0] = 5
  b[1] = 6
  g
a17()
  g = [[1 2] [3 4]]
  g[0] g[1] = g[1] g[0]
  g[0][0] = 8
  g
a18()
  d = {"a": {"n": 1} "b": {"n": 2}}
  for k v in d.items()
    v["n"] += len(k)
    v["m"] = 0
  d
a19()
  d = {"a": [3 1] "b": [2 0]}
  for v in d.values()
    v.sort()
  d
a20()
  s = {1 2}
  t = s
  t.add(3)
  sorted(s)
f(xs)
  xs.append(1)
  xs
a21()
  a = [0]
  b = f(a)
  b.append(2)
  a b
a22()
  a = [0]
  b = f(a)
  a b
a23()
  st = [[1 2]]
  top = st[-1]
  top[1] = 5
  st.append([3 4])
  top[0] = 6
  st
a25()
  old = {"a": 1}
  new = dict(old)
  new["a"] = 2
  old new
a26()
  a = [[0] * 2] * 2
  b = [r[:] for r in a]
  b[0][0] = 1
  a b
a27()
  n = 5
  m = n
  m += 1
  s = "a"
  t = s
  t += "b"
  n m s t
a29()
  xs = [1 2 3]
  ys = xs
  xs = [x * 2 for x in xs]
  xs.append(0)
  xs ys
a30()
  g = [[1] [2] [3]]
  for r in g
    if r[0] == 2
      r.append(9)
      break
  g
a31()
  g = {"x": [1]}
  k = "x"
  r = g[k]
  k = "y"
  r.append(2)
  g k
a32()
  g = [[1] [2]]
  i = 0
  r = g[i]
  i += 1
  r.append(i)
  g
a33()
  a = [1]
  for i in range(3)
    b = a
    b.append(i)
  a
a34()
  cur = [1]
  prev = cur
  for i in range(3)
    cur = [i]
    prev.append(i)
    prev = cur
  prev cur
a35()
  board = [[0 0] [0 0]]
  row = board[0]
  if sum(row) == 0
    row[1] = 4
  else
    row[0] = 3
  board
a36()
  w = {"p": [1 2]}
  for x in w["p"]
    if x == 1
      w["q"] = [x]
  w
a37()
  acc = {"bob": {"bal": 5 "log": 0} "al": {"bal": 7 "log": 0}}
  a = acc["bob"]
  b = acc["al"]
  a["bal"] -= 2
  b["bal"] += 2
  a["log"] += 1
  acc
b3()
  xs = [1 2 3]
  t = 0
  for x in xs
    x += 1
    t += x
  t xs
b4()
  prev = [1 0 0]
  for i in range(3)
    cur = [1] + [0] * 2
    for j in range(1 3)
      cur[j] = prev[j] + cur[j - 1]
    prev = cur
  prev
b5()
  prev = [1 0 0]
  cur = [0 0 0]
  for i in range(3)
    for j in range(3)
      cur[j] = prev[j] + (cur[j - 1] if j else 0)
    prev cur = cur prev
  prev
b6()
  g = [[1 2] [3 4]]
  n = [r[:] for r in g]
  n[0][1] = 9
  n[1].append(5)
  g n
b8()
  par = {"a": "a" "b": "a" "c": "b"}
  x = "c"
  while par[x] != x
    par[x] = par[par[x]]
    x = par[x]
  x par
b9()
  g = {}
  for a b in [("x" "y") ("y" "z")]
    g.setdefault(a []).append(b)
    g.setdefault(b []).append(a)
  seen = {"x"}
  q = ["x"]
  out = []
  while q
    n = q.pop(0)
    out.append(n)
    for m in g[n]
      if m not in seen
        seen.add(m)
        q.append(m)
  out
add(d k)
  d[k] = d.get(k 0) + 1
  d
bump(r)
  r[0] += 1
b10()
  g = [[1] [2]]
  for r in g
    bump(r)
  bump(g[0])
  x = g[1]
  bump(x)
  g
b12()
  inv = {"a": [5 2] "b": [1 9]}
  lot = min(inv["a"] inv["b"])
  lot inv
b13()
  accts = {"a": 10 "b": 5}
  hist = []
  for f t n in [("a" "b" 3) ("b" "a" 9)]
    if accts[f] < n
      continue
    before = dict(accts)
    accts[f] -= n
    accts[t] += n
    hist.append((before accts[f]))
  hist accts
b15()
  board = [[0] * 3 for _ in range(3)]
  moves = [(0 0) (1 1)]
  states = []
  for r c in moves
    board[r][c] = 1
    states.append([row[:] for row in board])
  states
b17()
  words = ["b" "a"]
  s = words
  s.sort()
  words
b18()
  cols = [[1 2] [3 4] []]
  a b c = cols
  c.append(a.pop())
  c.append(b.pop())
  cols
b19()
  t = [[] [] []]
  t[0] = [3 2 1]
  mv(n a b c)
    if n == 0
      return
    mv(n - 1 a c b)
    t[b].append(t[a].pop())
    mv(n - 1 c b a)
  mv(3 0 1 2)
  t
b20()
  d = {"k": {"v": [1]}}
  e = d["k"]
  f = e["v"]
  f.append(2)
  d
b21()
  xs = [[1] [2] [3]]
  while len(xs) > 1
    a = xs.pop(0)
    b = xs.pop(0)
    a.extend(b)
    xs.append(a)
  xs
b22()
  best = []
  cur = []
  for x in [1 2 0 3]
    if x
      cur.append(x)
      if len(cur) > len(best)
        best = cur[:]
    else
      cur = []
  best
b23()
  best = []
  cur = []
  for x in [1 2 0 3]
    if x
      cur = cur + [x]
      if len(cur) > len(best)
        best = cur
    else
      cur = []
  best
b24()
  ts = {"r1": {"free": 2} "r2": {"free": 5}}
  got = []
  for n in [2 4]
    fit = [k for k in ts if ts[k]["free"] >= n]
    k = min(fit)
    ts[k]["free"] -= n
    got.append(k)
  got ts
b28()
  acc = {}
  for k v in [("a" 1) ("b" 2) ("a" 3)]
    e = acc.setdefault(k [0 0])
    e[0] += 1
    e[1] += v
  acc
b29()
  tm = {}
  for h a x y in [("A" "B" 2 1) ("B" "A" 0 0)]
    for t f g in ((h x y) (a y x))
      r = tm.setdefault(t {"p": 0 "gf": 0})
      r["gf"] += f
      r["p"] += 3 if f > g else 1 if f == g else 0
  tm
b30()
  q = [[0 5] [1 3]]
  t = 0
  done = []
  while q
    p = q.pop(0)
    p[1] -= 2
    t += 2
    if p[1] > 0
      q.append(p)
    else
      done.append((p[0] t))
  done
b31()
  xs = [3 1 2]
  ys = sorted(xs)
  ys.append(9)
  xs ys
b33()
  s = "ab"
  t = s
  s += "c"
  k = [s t]
  k[0] = "z"
  s t k
b34()
  d = {}
  d = add(d "x")
  d = add(d "x")
  e = add(d "y")
  d e
b35()
  cells = {(0 0) (0 1)}
  new = set(cells)
  new.discard((0 0))
  cells = new
  cells.add((5 5))
  sorted(cells)
b37()
  stack = [("a" [])]
  res = []
  while stack
    n path = stack.pop()
    path = path + [n]
    res.append(path)
    if len(path) < 3
      stack.append((n + "x" path))
  res
b38()
  lines = [["x"] []]
  cur = lines[-1]
  cur.append("y")
  cur += ["z"]
  lines
b39()
  m = {"a": [1 2]}
  l = m["a"]
  l = l + [3]
  l.append(4)
  m l
b40()
  grid = [".." "##"]
  rows = [list(r) for r in grid]
  rows[0][0] = "#"
  ["".join(r) for r in rows] grid
c1()
  g = {}
  for k v in [("a" 3) ("a" 2) ("b" 1)]
    old = g.get(k [])
    old += [v]
    g[k] = old
  g
c4()
  g = {"a": 1}
  old = g.get("a" 0)
  old += 2
  if old > 5
    g["a"] = old
  g old
g1()
  a = [[1] [2] [3]]
  t = a[0]
  a[0] = a[2]
  a[2] = t
  a[0].append(9)
  a[2].append(8)
  a
g2()
  a b = [1] [2]
  t = a
  a = b
  b = t
  a.append(5)
  b.append(6)
  a b
g3()
  a = [[1] [2] [3]]
  t = a[0]
  a[0] = a[2]
  a[2] = t
  t.append(7)
  a
g4()
  bs = [{"n": 1} {"n": 2} {"n": 3}]
  out = []
  for b in bs
    if b["n"] > 1
      b["n"] = 7
      out.append(b)
  out bs
g6()
  g = [[1] [2] [3]]
  out = []
  for i in range(3)
    g[i].append(i)
    out.append(g[i])
  out g
rot(d n)
  p = d[n:]
  p.reverse()
  p + d[:n]
g9()
  s = [1 2 3 4]
  d = rot(s 2)
  d s rot(d 1)
h1()
  edge = {1}
  seen = edge
  n = 0
  while edge and n < 5
    edge = {x + 1 for x in edge} - seen
    seen |= edge
    n += 1
  sorted(seen) edge
h3()
  cur = [1]
  prev = cur
  cur = []
  prev.append(2)
  cur.append(3)
  prev cur
h4()
  a = [1]
  b = a
  b = [5]
  a.append(2)
  a b
h6()
  prev = [1 1]
  for i in range(3)
    cur = [0] * 2
    for j in range(2)
      cur[j] = prev[j] + i
    prev = cur
  prev
push(xs x)
  xs.append(x)
  xs
d1()
  a = []
  b = push(a 1)
  a b
d2()
  a = []
  push(a 1)
  push(a 2)
  a
d3()
  a = []
  a = push(a 1)
  a = push(a 2)
  a
put(d k v)
  d[k] = v
  d
d4()
  d = {}
  e = put(d "x" 1)
  e["y"] = 2
  sorted(d)
grow(g)
  r = g[0]
  r.append(7)
  g
d5()
  g = [[1] [2]]
  grow(g)
  g
d6()
  g = [[1] [2]]
  h = grow(g)
  h
silent(g)
  r = g[0]
  r.append(7)
d7()
  g = [[1] [2]]
  silent(g)
  g
deep(g)
  for r in g
    r.append(0)
  len(g)
d8()
  g = [[1] [2]]
  n = deep(g)
  n g
d9()
  a = [1]
  len(push(a 2)) len(a)
d10()
  a = [1]
  for i in range(3)
    a = push(a i)
  a
add1(xs y)
  xs += [y]
e2()
  a = [0]
  add1(a 4)
  a
fresh(xs)
  xs = list(xs)
  xs += [1]
  xs
e3()
  a = [0]
  b = fresh(a)
  a b
more(xs ys)
  xs += ys
  xs
e4()
  a = [0]
  a = more(a [1])
  a = more(a [2])
  a
e7()
  t = 5
  bump(n)
    n += 1
    return n
  bump(t) t
pop2(st)
  st.pop() + st.pop()
f1()
  [pop2([1 2 x]) for x in range(3)]
f4()
  rows = [[1 2 3] [4 5 6]]
  [pop2(r[:]) for r in rows] rows
f6()
  a = [1 2 3 4 5]
  if len(a) > 3 and pop2(a) > 3
    a.append(0)
  a
f7()
  a = [3 1 2]
  b = sorted(a key=lambda x: pop2([x 0]))
  a b
f8()
  rows = [[1 2 3] [4 5 6]]
  [pop2(r) for r in rows]
? str(a1()) == "[[1, 2], [13, 4, 5]]"
? str(a2()) == "[1, 2, 3]"
? str(a3()) == "([1, 2, 3], [1, 2])"
? str(a4()) == "([1, 2, 3], [1, 2, 3])"
? str(a5()) == f"({{'x': [9]}}, [1, 2])"
? str(a6()) == f"{{'a': ['ac', 'ab'], 'b': ['bd']}}"
? str(a7()) == "[[0, 1, 2], [3, 4, 5]]"
? str(a8()) == "[[1, 2], [3], [4]]"
? str(a9()) == "[[1, 2], [3]]"
? str(a11()) == "[[1], [1, 2]]"
? str(a13()) == "[[2, 1], [3, 0]]"
? str(a14()) == "([[1]], [2, 3])"
? str(a15()) == "([[1, 2], [3, 4]], [[9], [3, 4]])"
? str(a16()) == "[[5, 2], [3, 6]]"
? str(a17()) == "[[8, 4], [1, 2]]"
? str(a18()) == f"{{'a': {{'n': 2, 'm': 0}}, 'b': {{'n': 3, 'm': 0}}}}"
? str(a19()) == f"{{'a': [1, 3], 'b': [0, 2]}}"
? str(a20()) == "[1, 2, 3]"
? str(a21()) == "([0, 1, 2], [0, 1, 2])"
? str(a22()) == "([0, 1], [0, 1])"
? str(a23()) == "[[6, 5], [3, 4]]"
? str(a25()) == f"({{'a': 1}}, {{'a': 2}})"
? str(a26()) == "([[0, 0], [0, 0]], [[1, 0], [0, 0]])"
? str(a27()) == "(5, 6, 'a', 'ab')"
? str(a29()) == "([2, 4, 6, 0], [1, 2, 3])"
? str(a30()) == "[[1], [2, 9], [3]]"
? str(a31()) == f"({{'x': [1, 2]}}, 'y')"
? str(a32()) == "[[1, 1], [2]]"
? str(a33()) == "[1, 0, 1, 2]"
? str(a34()) == "([2], [2])"
? str(a35()) == "[[0, 4], [0, 0]]"
? str(a36()) == f"{{'p': [1, 2], 'q': [1]}}"
? str(a37()) == f"{{'bob': {{'bal': 3, 'log': 1}}, 'al': {{'bal': 9, 'log': 0}}}}"
? str(b3()) == "(9, [1, 2, 3])"
? str(b4()) == "[1, 3, 6]"
? str(b5()) == "[1, 3, 6]"
? str(b6()) == "([[1, 2], [3, 4]], [[1, 9], [3, 4, 5]])"
? str(b8()) == f"('a', {{'a': 'a', 'b': 'a', 'c': 'a'}})"
? str(b9()) == "['x', 'y', 'z']"
? str(b10()) == "[[3], [4]]"
? str(b12()) == f"([1, 9], {{'a': [5, 2], 'b': [1, 9]}})"
? str(b13()) == f"([({{'a': 10, 'b': 5}}, 7)], {{'a': 7, 'b': 8}})"
? str(b15()) == "[[[1, 0, 0], [0, 0, 0], [0, 0, 0]], [[1, 0, 0], [0, 1, 0], [0, 0, 0]]]"
? str(b17()) == "['a', 'b']"
? str(b18()) == "[[1], [3], [2, 4]]"
? str(b19()) == "[[], [3, 2, 1], []]"
? str(b20()) == f"{{'k': {{'v': [1, 2]}}}}"
? str(b21()) == "[[3, 1, 2]]"
? str(b22()) == "[1, 2]"
? str(b23()) == "[1, 2]"
? str(b24()) == f"(['r1', 'r2'], {{'r1': {{'free': 0}}, 'r2': {{'free': 1}}}})"
? str(b28()) == f"{{'a': [2, 4], 'b': [1, 2]}}"
? str(b29()) == f"{{'A': {{'p': 4, 'gf': 2}}, 'B': {{'p': 1, 'gf': 1}}}}"
? str(b30()) == "[(1, 8), (0, 10)]"
? str(b31()) == "([3, 1, 2], [1, 2, 3, 9])"
? str(b33()) == "('abc', 'ab', ['z', 'ab'])"
? str(b34()) == f"({{'x': 2, 'y': 1}}, {{'x': 2, 'y': 1}})"
? str(b35()) == "[(0, 1), (5, 5)]"
? str(b37()) == "[['a'], ['a', 'ax'], ['a', 'ax', 'axx']]"
? str(b38()) == "[['x'], ['y', 'z']]"
? str(b39()) == f"({{'a': [1, 2]}}, [1, 2, 3, 4])"
? str(b40()) == "(['#.', '##'], ['..', '##'])"
? str(c1()) == f"{{'a': [3, 2], 'b': [1]}}"
? str(c4()) == f"({{'a': 1}}, 3)"
? str(g1()) == "[[3, 9], [2], [1, 8]]"
? str(g2()) == "([2, 5], [1, 6])"
? str(g3()) == "[[3], [2], [1, 7]]"
? str(g4()) == f"([{{'n': 7}}, {{'n': 7}}], [{{'n': 1}}, {{'n': 7}}, {{'n': 7}}])"
? str(g6()) == "([[1, 0], [2, 1], [3, 2]], [[1, 0], [2, 1], [3, 2]])"
? str(g9()) == "([4, 3, 1, 2], [1, 2, 3, 4], [2, 1, 3, 4])"
? str(h1()) == f"([1, 2, 3, 4, 5, 6], {{6}})"
? str(h3()) == "([1, 2], [3])"
? str(h4()) == "([1, 2], [5])"
? str(h6()) == "[4, 4]"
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
? str(e2()) == "[0, 4]"
? str(e3()) == "([0], [0, 1])"
? str(e4()) == "[0, 1, 2]"
? str(e7()) == "(6, 5)"
? str(f1()) == "[2, 3, 4]"
? str(f4()) == "([5, 11], [[1, 2, 3], [4, 5, 6]])"
? str(f6()) == "[1, 2, 3, 0]"
? str(f7()) == "([3, 1, 2], [1, 2, 3])"
? str(f8()) == "[5, 11]"
