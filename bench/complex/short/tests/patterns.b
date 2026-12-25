!b q
check(entries)
  for i (id ps) in enumerate(entries)
    net = 0
    for a s n in ps
      if a == "": emit "{i}.{id}: bad"
      net += n if s == "D" else -n
    if net != 0: emit "{id} off by {net}"
nets(ps) = sum(ps a s n: n if s == "D" else -n)
one(ps) = map(ps (a b): a + b)
two(ps) = map(ps i (a b): a * i + b)
deep(xs)
  r = 0
  for (a (b c)) in xs: r += a * b - c
  r
inv(m)
  o = {}
  for (k v) in pairs(m): o[v] = k
  o
? check([("x" [("" "D" 1) ("b" "C" 3)])]) == ["0.x: bad" "x off by -2"]
? nets([("a" "D" 5) ("b" "C" 2)]) == 3
? one([(1 2) (3 4)]) == [3 7]
? two([(1 2) (3 4)]) == [2 7]
? deep([(2 (3 4))]) == 2
? inv({"a": 1}) == {1: "a"}
