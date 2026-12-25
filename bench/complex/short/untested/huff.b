!b huff
one Tree = Leaf ch n | Fork n a b
weight(t)
  match t
    Leaf _ n: n
    Fork n _ _: n
build(s)
  need s "empty"
  c = {}
  for x in s: c[x] = c.get(x 0) + 1
  ts = [Leaf(k v) for (k v) in sorted(c.items() key=lambda p: (p[1] p[0]))]
  while len(ts) > 1
    a = ts.pop(0); b = ts.pop(0)
    w = weight(a) + weight(b)
    i = 0
    while i < len(ts) and weight(ts[i]) <= w: i += 1
    ts.insert(i Fork(w a b))
  ts[0]
codes(t p)
  match t
    Leaf ch _: {ch: (p or "0")}
    Fork _ a b: {**codes(a p + "0") **codes(b p + "1")}
encode(s)
  m = codes(build(s) "")
  "".join(m[c] for c in s)
decode(bits s)
  m = {v: k for (k v) in codes(build(s) "").items()}
  out = ""; cur = ""
  for b in bits
    cur += b
    if cur in m: out += m[cur]; cur = ""
  need cur == "" "bits left"
  out
