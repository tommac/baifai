!b
dist(g s)
  d = {s: 0}
  h = [(0 s)]
  while h
    (c u) = heappop(h)
    for v w in g[u]
      if c + w < d.get(v 999)
        d[v] = c + w
        heappush(h (c + w v))
  d
sorted_in(xs)
  h = []
  for x in xs: insort(h (x "a"))
  h
places(xs x) = (bisect(sorted(xs) (x "b")) bisect_left(sorted(xs) (x "b")))
? dist({"a": [("b" 2) ("c" 5)] "b": [("c" 1)] "c": []} "a") == {"a": 0 "b": 2 "c": 3}
? sorted_in([3 1 2]) == [(1 "a") (2 "a") (3 "a")]
? places([(1 "a") (2 "b") (2 "c")] 2) == (2 1)
