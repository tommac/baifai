!b sheet
cell(s) = re.fullmatch(r"([A-Z])(\d+)" s) is not none
value(cells name seen)
  need name not in seen "circle at {name}"
  if name not in cells: return 0
  e = cells[name]
  if not e.startswith("="): return int(e)
  total = 0; sign = 1
  for part in re.findall(r"[+-]|[A-Z]\d+|\d+" e[1:])
    if part == "+": sign = 1
    elif part == "-": sign = -1
    else
      total += sign * (value(cells part seen + [name]) if cell(part) else int(part))
  total
sheet(text)
  cells = {}
  for line in text.splitlines()
    if not line.strip(): continue
    (k v) = line.split(":" 1)
    need cell(k.strip()) "bad cell {k}"
    cells[k.strip()] = v.strip()
  {k: value(cells k []) for k in cells}
show_sheet(text)
  r = sheet(text)
  w = max((len(k) for k in r) default=0)
  "\n".join(f"{k:>{w}} {v}" for (k v) in sorted(r.items()))
