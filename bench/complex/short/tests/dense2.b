!b dense2
add_to(xs v)
  xs.append(v)
twice(xs v)
  add_to(xs v)
  add_to(xs v + 1)
  len(xs)
use_it(n)
  r = []
  k = twice(r n)
  add_to(r k)
  r
tree(edges)
  kids = {}
  for a b in edges: kids.setdefault(a []).append(b)
  out = []
  walk(n d)
    out.append((d n))
    for k in kids.get(n []): walk(k d + 1)
  walk("a" 0)
  out
count_up(n)
  c = 0
  step(k)
    nonlocal c
    c += k
    c
  for i in range(n): step(i)
  c * 10 + step(1)
area(shapes)
  sq = lambda x: x * x
  sum(sq(s) for s in shapes)
in_order(ws)
  rank(w) = (-len(w) w)
  sorted(ws key=rank)
parse(s)
  toks = re.findall(r"\d+|[-+*/()]" s)
  i = 0
  peek() = toks[i] if i < len(toks) else ""
  take()
    nonlocal i
    i += 1
    toks[i - 1]
  atom()
    t = take()
    if t == "(":
      v = expr()
      take()
      return v
    int(t)
  term()
    v = atom()
    while peek() in ("*" "/"):
      if take() == "*": v *= atom()
      else: v //= atom()
    v
  expr()
    v = term()
    while peek() in ("+" "-"):
      v = v + term() if take() == "+" else v - term()
    v
  expr()
@lru_cache(None)
fib(n) = n if n < 2 else fib(n - 1) + fib(n - 2)
paths(w h)
  @cache
  go(x y)
    if x == w and y == h: return 1
    r = 0
    if x < w: r += go(x + 1 y)
    if y < h: r += go(x y + 1)
    r
  go(0 0)
fill(g x y c)
  if (x y) in g and g[x y] == 0:
    g[x y] = c
    for dx dy in ((0 1) (1 0) (0 -1) (-1 0)): fill(g x + dx y + dy c)
regions(w h walls)
  g = {(x y): 1 if (x y) in walls else 0 for x in range(w) for y in range(h)}
  c = 1
  for p in sorted(g):
    if g[p] == 0:
      c += 1
      fill(g p[0] p[1] c)
  c - 1
evens(n)
  for i in range(n):
    if i % 2 == 0: yield i
say_all(xs)
  show_one(x) = f"<{x}:{len(xs)}>"
  "".join(show_one(x) for x in xs) + f"{show_one(9)}"
acc(d k v)
  d[k] = d.get(k 0) + v
totals(ps)
  d = {}
  for k v in ps: acc(d k v)
  d
? use_it(5) == [5 6 2]
? tree([("a" "b") ("a" "c") ("b" "d")]) == [(0 "a") (1 "b") (2 "d") (1 "c")]
? count_up(5) == 111
? area([1 2 3]) == 14
? in_order(["a" "ccc" "bbb" "dd"]) == ["bbb" "ccc" "dd" "a"]
? parse("2*(3+4)-10/5") == 12
? fib(50) == 12586269025
? paths(10 10) == 184756
? regions(5 3 [(1 0) (1 1) (1 2) (3 1)]) == 2
? list(evens(7)) == [0 2 4 6]
? say_all([4 5]) == "<4:2><5:2><9:2>"
? totals([("a" 2) ("b" 3) ("a" 4)]) == {"a": 6 "b": 3}
flat(t)
  for x in t:
    yield x
    if x > 2: yield from evens(x)
? list(flat([1 5 2])) == [1 5 0 2 4 2]
