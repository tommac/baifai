!b dense8
first_seen(xs)
  d = {}
  for x in xs: d[x] = d.get(x 0) + 1
  list(d.items())
names(s)
  out = {}
  for w in s.split()
    k = w[0]
    out.setdefault(k []).append(w)
  out
listing(s) = [k + ":" + " ".join(v) for k v in names(s).items()]
order_of(xs) = list({x: x * 2 for x in xs})
last_wins(ps)
  d = dict(ps)
  d["z"] = 1
  del d["b"]
  d["b"] = 5
  list(d)
merged(a b) = list({**a, **b}.items())
top(d) = max(d key=d.get)
ties(d) = sorted(d key=lambda k: -d[k])
same(a b) = a == b and list(a) != list(b)
nested(xs)
  g = {}
  for (a b c) in xs: g.setdefault(a {})[b] = c
  [(a list(m.items())) for a m in g.items()]
eq_nested(xs ys)
  f = {"x": dict(xs)}
  g = {"x": dict(ys)}
  r = [k for k in f["x"]]
  (f == g r)
counts(s) = list(Counter(s).items())
dedupe(xs) = list(dict.fromkeys(xs))
text(d) = "{d}"
rec Shop name stock
shop()
  s = Shop("a" {"pen": 2 "ink": 1})
  s.stock["cap"] = 4
  s.stock["pen"] -= 1
  list(s.stock.items())
upd(d)
  d.update({"q": 1 "a": 9})
  d.pop("m")
  list(d.items())
group_by(xs) = list(group(xs it % 3).items())
? first_seen(["b" "a" "b" "c"]) == [("b" 2) ("a" 1) ("c" 1)]
? names("pie bun pea bar") == {"b": ["bun" "bar"] "p": ["pie" "pea"]}
? listing("pie bun pea bar") == ["p:pie pea" "b:bun bar"]
? order_of([3 1 2]) == [3 1 2]
? last_wins([("b" 1) ("a" 2) ("b" 3)]) == ["a" "z" "b"]
? merged({"x": 1 "b": 2} {"b": 3 "a": 4}) == [("x" 1) ("b" 3) ("a" 4)]
? top({"z": 2 "a": 2 "m": 1}) == "z"
? ties({"z": 2 "a": 2 "m": 3}) == ["m" "z" "a"]
? same({"z": 2 "a": 1} {"a": 1 "z": 2})
? nested([("q" 2 1) ("a" 1 1) ("q" 1 5)]) == [("q" [(2 1) (1 5)]) ("a" [(1 1)])]
? eq_nested([("k" 1) ("j" 2)] [("j" 2) ("k" 1)]) == (true ["k" "j"])
? eq_nested([("k" 1) ("j" 2)] [("j" 3) ("k" 1)]) == (false ["k" "j"])
? counts("banana") == [("b" 1) ("a" 3) ("n" 2)]
? dedupe([3 1 3 2]) == [3 1 2]
? shop() == [("pen" 1) ("ink" 1) ("cap" 4)]
? upd({"m": 1 "z": 2 "a": 3}) == [("z" 2) ("a" 9) ("q" 1)]
? group_by([5 3 4 6]) == [(2 [5]) (0 [3 6]) (1 [4])]
? {"a": {"x": 1 "b": 2}} == {"a": {"b": 2 "x": 1}}
? 3 in {5 1 3 2}
