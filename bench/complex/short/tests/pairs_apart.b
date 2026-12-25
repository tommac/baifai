b pairs_apart
two(xs) = sort(xs a b: b a b: -a)
added(xs) = [a + b for a, b in xs]
each(xs)
  for a b in xs: emit a + b
by_second(xs) = sort(xs a b: b)
sums(xs) = map(xs a b: a + b)
placed(xs) = [i * a + b for (a b), i in enumerate(xs)]
placed_each(xs)
  for (a b) i in enumerate(xs): emit i * a + b
plain(xs) = [i + a for i, a in enumerate(xs)]
? two([(1 2) (3 1) (4 1)]) == [(4 1) (3 1) (1 2)]
? [added([(1 2)]) each([(1 2)]) sums([(1 2)])] == [[3] [3] [3]]
? by_second([(1 2) (3 1)]) == [(3 1) (1 2)]
? placed([(1 2) (3 4)]) == [2 7]
? placed_each([(1 2) (3 4)]) == [2 7]
? plain([5 6]) == [5 7]
