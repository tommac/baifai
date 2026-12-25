!b life
read(t)
  s = set()
  for (y line) in enumerate(t.split("/"))
    for (x c) in enumerate(line)
      need c in ".#" "bad character"
      if c == "#": s.add((x y))
  s
step(s)
  n = {}
  for (x y) in s
    for dx in (-1 0 1)
      for dy in (-1 0 1)
        if dx or dy: n[(x + dx y + dy)] = n.get((x + dx y + dy) 0) + 1
  {p for p in n if n[p] == 3 or n[p] == 2 and p in s}
draw(s w h) = "/".join("".join("#" if (x y) in s else "." for x in range(w)) for y in range(h))
period(t limit)
  s = read(t); seen = {}
  for i in range(limit + 1)
    k = tuple(sorted(s))
    if k in seen: return i - seen[k]
    seen[k] = i
    s = step(s)
  none
after(t n)
  w = max(len(l) for l in t.split("/"))
  s = read(t)
  for _ in range(n): s = step(s)
  draw(s w len(t.split("/")))
