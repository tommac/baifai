row(g)
  r = g[0]
  r[1] = 5
  r.append(7)
  g
rows(g)
  for r in g
    r[0] = 0
  g
swap(g i j)
  a = g[i]
  b = g[j]
  a[0] += 1
  b[0] += 2
  g
grow(n)
  out = []
  for i in range(n)
    line = []
    out.append(line)
    for j in range(i): line.append(j)
  out
same()
  a = [1]
  b = a
  b.append(2)
  a.append(3)
  (a b)
old(d k)
  o = d[k]
  d[k] += 1
  (o d[k])
bags(ws)
  d = {}
  for w in ws
    if w[0] not in d: d[w[0]] = []
    l = d[w[0]]
    l.append(w)
  d
nodes(es)
  d = {}
  for a, b in es
    for x in (a b)
      if x not in d: d[x] = {"n": [] "k": [""]}
    p = d[a]
    p["n"].append(b)
    q = d[b]
    q["k"][0] += a
  d
vals(d)
  for v in d.values(): v.append(0)
  for k, v in d.items(): v.append(len(k))
  for i, v in enumerate(d["a"]): d["a"][i] = v + 1
  d
last(xs)
  cur = xs[-1]
  xs.append([9])
  cur.append(4)
  xs
copy(g)
  h = [r[:] for r in g]
  for r in h: r[0] = 9
  (g h)
merge(xs)
  out = [[1 2]]
  for a, b in xs
    if a <= out[-1][1]: out[-1][1] = max(b out[-1][1])
    else: out.append([a b])
  out
swap_at(g i j)
  g[i] g[j] = g[j] g[i]
  g
fibs(n)
  a b = 0 1
  for i in range(n): a b = b a + b
  a
mixed()
  m = {"a": 1}
  x = [1 2 3]
  m["b"] x[-1] = x[0] m["a"] + 5
  p q = x[0] -1
  (m x p q)
low_first(xs)
  a b = xs[0] xs[1]
  if a > b: a b = b a
  (a b)
chained()
  x = y = []
  x.append(1)
  y.append(2)
  (x y)
? row([[1 2] [3 4]]) == [[1 5 7] [3 4]]
? rows([[1 2] [3 4]]) == [[0 2] [0 4]]
? swap([[1] [2]] 0 1) == [[2] [4]]
? grow(3) == [[] [0] [0 1]]
? same() == ([1 2 3] [1 2 3])
? old({"a": 1} "a") == (1 2)
? bags(["ab" "ac" "b"]) == {"a": ["ab" "ac"] "b": ["b"]}
? nodes([("a" "b") ("b" "c")]) == {"a": {"n": ["b"] "k": [""]} "b": {"n": ["c"] "k": ["a"]} "c": {"n": [] "k": ["b"]}}
? vals({"a": [1]}) == {"a": [2 1 2]}
? last([[1] [2]]) == [[1] [2 4] [9]]
? copy([[1 2]]) == ([[1 2]] [[9 2]])
? merge([(2 5) (7 8)]) == [[1 5] [7 8]]
? swap_at([1 2 3] 0 2) == [3 2 1]
? fibs(10) == 55
? mixed() == ({"a": 1 "b": 1} [1 2 6] 1 -1)
? low_first([5 3]) == (3 5)
? chained() == ([1 2] [1 2])
