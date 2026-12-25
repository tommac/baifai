!b r
# recursion through a loop, and a tree kept in a list
rec Node name kids
depth(ns i)
  best = 0
  for k in ns[i].kids
    best = max(best depth(ns k))
  best + 1
total(ns i) = 1 + sum(ns[i].kids total(ns it))
perms(xs)
  if len(xs) < 2: ret [xs]
  for i x in xs
    for perms(xs[:i] + xs[i + 1:])
      emit [x] + it
spin(n) = spin(n + 1)
N = [Node("a" [1 2]) Node("b" [3]) Node("c" []) Node("d" [])]
? depth(N 0) == 3
? total(N 0) == 4
? len(perms([1 2 3 4])) == 24
? perms([1 2 3])[1] == [1 3 2]
? spin(1) fails "the recursion is too deep"
