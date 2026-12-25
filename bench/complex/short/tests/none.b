!b n
rec P name age
pick(xs k)
  best = none
  for x in xs
    if x > k
      if best == none or x < best: best = x
  best
two(k)
  r = none
  if k > 0: r = "a"
  elif k < -5: r = "b"
  r
next(x) = none if x > 3 else x + 1
walk(x)
  n = 0
  while next(x) != none
    x = next(x)
    n += 1
  (x n)
oldest(ps)
  b = none
  for p in ps
    if b == none: b = p
    elif p.age > b.age: b = p
  "nobody" if b == none else b.name
? pick([5 9 7] 5) == 7
? pick([5] 5) == none
? two(1) == "a"
? two(-9) == "b"
? two(0) == none
? walk(1) == (4 3)
? oldest([P("a" 1) P("b" 3)]) == "b"
? oldest([]) == "nobody"
? next(2) + 1 == 4
? next(9) + 1 == 4 fails "none"
trail(up x)
  out = []
  while x != none
    out += x
    x = up.get(x)
  out
seen(up x)
  out = []
  for i in 0..<3
    y = up.get(x)
    if y == none: ret out
    out += y
    x = y
  out
must(up x)
  y = up.get(x)
  need y != none "no {x}"
  [y]
tern(up x)
  y = up.get(x)
  [0] if y == none else [y]
nest(up x)
  y = up.get(x)
  if y != none
    do 2
      if y != none: y = up.get(y)
  y
? trail({1: 2 2: 3} 1) == [1 2 3]
? seen({1: 2 2: 3} 1) == [2 3]
? must({1: 2} 1) == [2]
? must({1: 2} 2) fails "no 2"
? tern({1: 2} 1) == [2]
? tern({1: 2} 5) == [0]
? nest({1: 2 2: 3} 1) == none
? nest({1: 2 2: 3 3: 4} 1) == 4
