!b made_up
# values of every kind, for the calls that a program makes up itself
one Tree = Leaf n | Node a b
rec P name tags best
KINDS = {"book": 14 "film": 3}
depth(t)
  match t
    Leaf n: n
    Node a b: 1 + max(depth(a) depth(b))
label(p) = "{p.name}{len(p.tags)}" + ("!" if p.best == none else "?")
both(s m) = [x for x in s if x in m]
size(b xs) = len(xs) if b else -1
total(q) = q[0] + q[1]
named(x) = x or "nothing"
down(n)                              # no end below 0
  while n != 0: n -= 1
  "done"
due(kinds days)
  out = []; t = 0
  for (d k) in days
    need d >= t "too early"
    t = d
    out += ["due {d + KINDS[kinds[k]]}"]
  (out {k: len(v) for (k v) in kinds.items()})
? due({"A": "book"} [(1 "A")]) == (["due 15"] {"A": 4})
? depth(Node(Leaf(1) Leaf(2))) == 3
show (depth(Node(Leaf(1) Leaf(2))) label(P("a" {"x"} none)) both({1, 2} {1: "a"}) size(true [[1]]) total((1 2)) named("") down(3))
show due({"A": "book"} [(1 "A")])
