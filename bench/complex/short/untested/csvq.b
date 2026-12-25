!b csvq
parse(t)
  rows = []; row = []; cur = ""; q = false; i = 0
  while i < len(t)
    c = t[i]
    if q
      if c == "\"" and i + 1 < len(t) and t[i + 1] == "\"": cur += "\""; i += 1
      elif c == "\"": q = false
      else: cur += c
    elif c == "\"": q = true
    elif c == ",": row.append(cur); cur = ""
    elif c == "\n": row.append(cur); rows.append(row); row = []; cur = ""
    else: cur += c
    i += 1
  need not q "open quote"
  if cur or row: row.append(cur); rows.append(row)
  rows
table(t)
  r = parse(t)
  need r "no header"
  head = r[0]
  need len(set(head)) == len(head) "double name"
  out = []
  for row in r[1:]
    need len(row) == len(head) "row has {len(row)} of {len(head)} cells"
    out.append(dict(zip(head row)))
  out
total(t col)
  s = 0
  for r in table(t)
    need col in r "no column {col}"
    v = r[col].strip()
    if v == "": continue
    need re.fullmatch(r"-?\d+" v) "not a number: {v}"
    s += int(v)
  s
