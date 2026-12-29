!b dense11
from functools import cache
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
? best([3 3 4]) == (4 1 [3])
