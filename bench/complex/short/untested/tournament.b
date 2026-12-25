!b tournament
read(lines)
  t = {}
  for line in lines
    parts = [p.strip() for p in line.split("-")]
    need len(parts) == 2 "bad line: {line}"
    (l r) = parts
    (a ga) = l.rsplit(" " 1)
    (gb b) = r.split(" " 1)
    need ga.isdigit() and gb.isdigit() "bad score"
    need a != b "same team"
    for (x mine other) in [(a int(ga) int(gb)) (b int(gb) int(ga))]
      row = t.setdefault(x [0 0 0 0 0])
      row[0] += 1
      if mine > other: row[1] += 1
      elif mine == other: row[2] += 1
      row[3] += mine; row[4] += other
      t[x] = row
  t
standing(lines)
  t = read(lines)

  names = sorted(t key=lambda n: (-pts(t n) t[n][4] - t[n][3] n))
  [(n pts(t n) t[n][3] - t[n][4]) for n in names]
pts(t n) = t[n][1] * 3 + t[n][2]
