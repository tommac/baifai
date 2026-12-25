!b dense6
f(s memo)
  if not s: return []
  if s in memo: return memo[s]
  r = [s[0] * 2] + f(s[1:] memo)
  memo[s] = r
  r
? f([1 2 3] {}) == [2 4 6]
solve(rest by memo)
  if not rest
    return (0 0 [])
  if rest in memo
    return memo[rest]
  first = rest[0]
  sub = solve(rest[1:] by memo)
  best = (sub[0] + first sub[1] sub[2])
  for meld in by.get(first [])
    if set(rest).issuperset(meld)
      after = tuple(i for i in rest if i not in meld)
      sub = solve(after by memo)
      best = min(best (sub[0] sub[1] + 1 [meld] + sub[2]))
  memo[rest] = best
  best
go(ids)
  by = {}
  for n in range(2 4)
    for meld in itertools.combinations(ids n)
      by.setdefault(meld[0] []).append(meld)
  solve(tuple(ids) by {})
? go([5]) == (5 0 [])
? go([1 2 3])[0] == 0
tick(xs)
  xs.append(1)
  emit 5
  emit 6
g2()
  a = [0]
  n = list(tick(a))
  (a n)
? g2() == ([0 1] [5 6])
rec Pay a b n
settle(bal)
  while any(bal bal[it] != 0)
    a = sort(bal bal[it] it)[0]
    b = sort(bal -bal[it] it)[0]
    n = min([-bal[a] bal[b]])
    bal[a] += n
    bal[b] -= n
    emit Pay(a b n)
g(b) = settle(b)
f3(n)
  d = {"x": n "y": -n}
  settle(d)
? f3(3) == [Pay("y" "x" 3)]
? g({"x": 3 "y": -3}) == [Pay("y" "x" 3)]
report(d)
  d["n"] = 3
  for k in d: say k
  say "end"
both()
  d = {"a": 1}
  t = report(d)
  (t len(d))
? both() == ("a\nn\nend" 2)
