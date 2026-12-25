!b maze
from collections import deque
D = {"N": (0 -1) "E": (1 0) "S": (0 1) "W": (-1 0)}
grid(text)
  g = [list(l) for l in text.strip().split("\n")]
  need g and all(len(r) == len(g[0]) for r in g) "ragged"
  g
find(g c)
  for y, row in enumerate(g)
    for x, v in enumerate(row)
      if v == c: return (x y)
  fail "no {c}"
path(text)
  g = grid(text)
  a = find(g "S"); b = find(g "E")
  q = deque([a]); prev = {a: none}
  while q
    p = q.popleft()
    if p == b: break
    (x y) = p
    for d, (dx dy) in D.items()
      n = (x + dx, y + dy)
      if 0 <= n[0] < len(g[0]) and 0 <= n[1] < len(g) and g[n[1]][n[0]] != "#" and n not in prev
        prev[n] = (p d)
        q.append(n)
  if b not in prev: return none
  out = ""
  while prev[b] is not none
    (b d) = prev[b]
    out = d + out
  out
