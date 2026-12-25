!b o
process(evs)
  loans = {}
  msgs = []
  for e in evs
    mine = e.1 in loans and loans[e.1].0 == e.0
    msg = ""
    if mine: msg = "has"
    elif count(vals(loans) it.0 == e.0) > 1: msg = "limit"
    else
      due = len(e.1)
      loans[e.1] = (e.0 due)
      msg = "due {due}"
    msgs += [msg]
  (msgs loans)
rows(n)
  out = []
  for i in 1..n
    row = []
    for j in 1..i: row += j
    out += [row]
  out
dels(m)
  for k in keys(m)
    if k % 2 == 0: del(m k)
  del m[1]
  m
srt(xs)
  sort(xs -it)
  xs.append(0)
  xs
seen(xs)
  s = set([])
  for x in xs: s.add(x)
  s
bad(xs)
  if len(xs) > 5: ret "no"
  "ok"
check(x)
  need x > 0 "low"
  true
use(x)
  check(x)
  x
groups(ps)
  g = {}
  best = {}
  for p in ps
    k v = p
    if k in g and g[k][0] > v: best[k] = g[k][:]
    old = get(g k [])
    old += [v]
    g[k] = old
  (g best)
? process([("a" "xy") ("a" "xy") ("a" "z") ("a" "q")]) == (["due 2" "has" "due 1" "limit"] {"xy": ("a" 2) "z": ("a" 1)})
? rows(3) == [[1] [1 2] [1 2 3]]
? dels({1: 1 2: 2 3: 3 4: 4}) == {3: 3}
? srt([1 3 2]) == [3 2 1 0]
? seen([2 1 2]) == set([1 2])
? bad([1]) == "ok"
? use(2) == 2
? use(0) fails "low"
? groups([("a" 3) ("a" 2)]) == ({"a": [3 2]} {"a": [3]})
