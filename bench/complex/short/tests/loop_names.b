!b loop_names
rec P a b
f(es)
  o = []
  for es (d a): o += [a]
  for es (d a)
    o += ["{d}{a}"]
  for {"k": "v"} k v: o += [k + v]
  for i (e) in enumerate(es): o += ["{i}{e.1}"]
  for (e) in es: o += [e.1]
  for es: o += [it.1]
  o
g(m) = [k + v for (k) (v) in m.items()]
part(p) = p.b == none
keep_none(m k) = P(1 m.get(k))
? f([(2 "x")]) == ["x" "2x" "kv" "0x" "x" "x"]
? g({"a": "b"}) == ["ab"]
? (part(P(1 7)) part(P(1 none))) == (false true)
? keep_none({"k": 5} "k") == P(1 5)
? part(P(2 none))
? keep_none({"k": 5} "z").b == none
