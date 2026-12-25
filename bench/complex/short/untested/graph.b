!b graph
build(edges)
  g = {}
  for (a b w) in edges
    need w > 0 and a != b "bad edge"
    g.setdefault(a {})[b] = w
    g.setdefault(b {})[a] = w
  g
route(edges a b)
  g = build(edges)
  need a in g and b in g "unknown place"
  best = {a: 0}; prev = {}; todo = {a}
  while todo
    x = min(todo best[it])
    todo.remove(x)
    if x == b: break
    for (y w) in g[x].items()
      if y not in best or best[x] + w < best[y]
        best[y] = best[x] + w; prev[y] = x; todo.add(y)
  if b not in best: return none
  p = [b]
  while p[-1] != a: p += prev[p[-1]]
  (best[b] p[::-1])
parts(edges)
  g = build(edges); seen = set(); r = []
  for x in g
    if x in seen: continue
    group = []; st = [x]; seen.add(x)
    while st
      y = st.pop(); group += [y]
      for z in g[y]
        if z not in seen: seen.add(z); st += [z]
    r += sorted(group)
  r
