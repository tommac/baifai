!b seats
rec Booking name row first last
book(rows width taken name n)
  need 1 <= n <= width "bad group"
  best = none
  for r in range(rows)
    used = set()
    for t in taken
      if t.row == r: used |= set(range(t.first t.last + 1))
    for c in range(width - n + 1)
      if any(c + i in used for i in range(n)): continue
      d = abs(2 * c + n - width)
      if best is none or (d r c) < best: best = (d r c)
  if best is none: return none
  (_ r c) = best
  Booking(name r c c + n - 1)
fill(rows width groups)
  taken = []; lost = []
  for (name n) in groups
    b = book(rows width taken name n)
    if b is none: lost.append(name)
    else: taken.append(b)
  ([(b.name b.row b.first) for b in taken] lost)
show_map(rows width groups)
  (placed _) = fill(rows width groups)
  size = dict(groups)
  grid = [["." for _ in range(width)] for _ in range(rows)]
  for (name r c) in placed
    for i in range(size[name]): grid[r][c + i] = name[0].upper()
  "\n".join("".join(row) for row in grid)
