!b dense10
from functools import cache
wrap(x m) = "({x[0]})" if x[1] < m else x[0]
tidy(ts)
  k = []
  for t in ts
    if t == "+" or t == "*"
      m = 1 if t == "+" else 2
      b = wrap(k.pop() m + 1)
      x = wrap(k.pop() m) + t + b
      k.append((x m))
    else
      k.append((t 9))
  k[0][0]
best(xs)
  @cache
  def go(t)
    if not t: return (0 0 [])
    g = go(t[1:])
    b = (g[0] + t[0] g[1] g[2])
    if len(t) > 1 and t[0] == t[1]
      g = go(t[2:])
      b = min(b (g[0] g[1] + 1 [t[0]] + g[2]))
    b
  go(tuple(xs))
picks(xs) = [[]] + [[m] + r for i m in enumerate(xs) for r in picks([x for x in xs[i+1:] if x > m])]
marks(iv)
  d = Counter()
  for s e in iv
    d[s] += 1
    d[e] -= 1
  d
at(iv t) = marks(iv)[t]
run(iv)
  d = marks(iv)
  [d[t] for t in range(4)]
back(k) = [(u *(a b)[::-1]) for u a b in k]
rest(t) = tuple(t[1:])
three() = (1 "a" 2)
opts() = dict(b=1 a=2)
more(d) = dict(d c=3)
srt(xs key=lambda x: -x lim=2)
  xs.sort(key=key)
  xs[:lim]
? tidy(["a" "b" "+" "c" "*"]) == "(a+b)*c"
? best([3 3 4]) == (4 1 [3])
? picks([1 3 2]) == [[] [1] [1 3] [1 2] [3] [2]]
? run([(1 3) (2 3)]) == [0 1 1 -2]
? back([("x" 1 "b")]) == [("x" "b" 1)]
? rest(three()) == ("a" 2)
? opts() == {"b": 1 "a": 2}
? list(more({"z": 1})) == ["z" "c"]
? srt([1 3 2]) == [3 2]
? srt([1 3 2] key=lambda x: x) == [1 2]
? srt([1 3 2] lim=1) == [3]
