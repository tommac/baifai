!b orders
# a file without calls or tests: `b` has to find the types and telling calls for every function by itself
KINDS = {"tool": 3 "food": 1}
one Ex = Num n | Var s | Neg a | Add a b
ev(e env)
  match e
    Num n: n
    Var s
      need s in env "unknown {s}"
      env[s]
    Neg a: -ev(a env)
    Add a b: ev(a env) + ev(b env)
bad(orders)
  seen = set()
  for i (id lines) in enumerate(orders 1)
    if id in seen: emit "{i}: twice"
    seen.add(id)
    if not lines: emit "{i}: empty"
    for (kind side n) in lines
      if kind not in KINDS: emit "{i}: no {kind}"
      elif side != "in" and side != "out": emit "{i}: which way?"
      elif n < 1 or n > 1000000: emit "{i}: how many?"
    t = sum(lines (k s n): n if s == "in" else -n)
    if t: emit "{i}: off by {t}"
stock(orders all)
  need not bad(orders) "bad orders"
  r = {}
  for (id lines) in orders
    for (kind side n) in lines
      if all or n > 1: r[kind] += n if side == "in" else -n
  r
price(orders limit all)
  need limit >= 1 "bad limit"
  sum(stock(orders all).items() (k n): min(abs(n) limit) * KINDS[k])
turn(row)
  need re.fullmatch(r"[ab]*0[ab]*" row) != none "bad row"
  i = row.find("0")
  row[:i][::-1] + "0" + row[i+1:][::-1]
kinds() = len(KINDS)
