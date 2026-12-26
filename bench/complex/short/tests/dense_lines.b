!b dense_lines
# several statements on a line, chained and swapped assignments, and loops over a list that grows
counts(n)
  p = s = 0; ds = []; m = {}      # each its own list
  for i in 0..<n: p += 1; s += i; ds += i
  if p > 2: m["p"] = p; p = 0
  else: p = 9; s = 8
  (p s ds m)
swap(xs)
  xs[0], xs[-1] = xs[-1], xs[0]
  a, b = xs[0], xs[1]
  a, b = b, a
  (xs a b)
split(s) = s.split(";")
grow(n)
  q = [1]
  for x in q
    if x < n: q.append(x + 1)
  q
paths(n)
  q = [(1 "")]; seen = {1}
  for x, p in q
    if x == n: return p
    for y in (x + 1 x * 2)
      if y not in seen and y <= n: seen.add(y); q += [(y p + ("+" if y == x + 1 else "*"))]
  "none"
bare(n)
  q = [1]
  for q
    if it >= n: break
    if it % 2 == 0: q += it + 3; continue
    q += it + 1
  q
text(s)                            # a text never grows under its loop
  for c in s: s += c
  s
nested(n)
  q = [n]; out = []
  for x in q
    for y in 1..<x
      if y == x - 1: q += y
    out += x
  out
pair(n): return n, -n
? counts(4) == (0 6 [0 1 2 3] {"p": 4})
? counts(2) == (9 8 [0 1] {})
? swap([1 2 3]) == ([3 2 1] 2 3)
? swap([5 7]) == ([7 5] 5 7)
? split("a;b") == ["a" "b"]
? grow(5) == [1 2 3 4 5]
? len(paths(6)) == 3
? paths(1) == ""
? bare(9) == [1 2 5 6 9]
? text("ab") == "abab"
? nested(4) == [4 3 2 1]
? pair(3) == (3 -3)
? sum((1, 2)) == 3
? all(len(x) > 1 for x in ("ab", "cd"))
