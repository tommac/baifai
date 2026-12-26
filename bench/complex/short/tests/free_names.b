!b free_names
rec P a b
show(t) = "<" + str(t) + ">"
rec(n)
  if n == 0: return (0 1)
  r = rec(n - 1)
  (r.0 + n r.1 * 2)
go(n) = show(rec(n))
sets(a b xs)
  p = {a b}
  for x in xs: p.add(x)
  sorted(p)
maps(a b) = {a: b}
group_up(xs)
  d = {}
  for (n s e) in xs: d[n] += [(s e)]
  for n, iv in d.items()
    for s, e in sort(iv): emit (n s e)
least(a b) = (min((a b)) max((a, b, 3)))
first(xs n) = (find(xs it > n) find(xs x: x == n) find(xs n))
second(xs) = sort(xs.keys() c: -xs[c] c: c)
low(s) = s.translate(str.maketrans("ABC" "abc" "-"))
low2(s)
  t = str.maketrans("ab", "xy")
  s.translate(t)
two(xs) = sort(xs a b: b a b: -a)
? go(3) == "<(6, 8)>"
? sets(5 1 [3]) == [1 3 5]
? maps(5 1) == {5: 1}
? group_up([("a" 3 4) ("b" 1 2) ("a" 1 2)]) == [("a" 1 2) ("a" 3 4) ("b" 1 2)]
? least(4 2) == (2 4)
? first([1 5 7] 5) == (2 1 1)
? first([1 5 7] 9) == (-1 -1 -1)
? second({"a": 1 "b": 3 "c": 3}) == ["b" "c" "a"]
? low("A-BxC") == "abxc"
? low2("cab") == "cxy"
? two([(1 2) (3 1) (4 1)]) == [(4 1) (3 1) (1 2)]
