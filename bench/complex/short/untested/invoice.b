!b invoice
rec Item name qty cents
money(c) = f"{'-' if c < 0 else ''}{abs(c) // 100}.{abs(c) % 100:02d}"
parse(lines)
  items = []
  for n, l in enumerate(lines, 1)
    m = re.match(r"^(\d+)x\s+(.+?)\s+@\s+(\d+)\.(\d\d)$" l)
    if not m: raise ValueError(f"line {n}: cannot read")
    items.append(Item(m.group(2), int(m.group(1)), int(m.group(3)) * 100 + int(m.group(4))))
  items
total(lines, percent)
  net = sum(i.qty * i.cents for i in parse(lines))
  off = net * percent // 100
  tax = ((net - off) * 19 + 50) // 100
  {"net": net, "off": off, "tax": tax, "sum": net - off + tax}
bill(lines, percent)
  items = parse(lines)
  w = max([len(i.name) for i in items], default=4)
  rows = [f"{i.name:<{w}} {i.qty:>3} {money(i.qty * i.cents):>9}" for i in items]
  t = total(lines, percent)
  rows += [f"{k:<{w}} {'':>3} {money(t[k]):>9}" for k in ["net", "off", "tax", "sum"] if t[k] != 0]
  "\n".join(rows)
