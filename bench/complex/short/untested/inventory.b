!b inventory
rec Lot sku qty day
UNIT = {"box": 12 "pack": 6 "each": 1}
parse_line(s)
  m = re.fullmatch(r"(\d+) (box|pack|each) ([A-Z]{2}\d+)" s.strip())
  need m "bad line: {s}"
  (m[3] int(m[1]) * UNIT[m[2]])
receive(lots day text)
  out = lots[:]
  for line in text.split(";")
    (sku n) = parse_line(line)
    need n > 0 "nothing received"
    out += Lot(sku n day)
  sort(out .sku .day)
pick(lots sku n)
  need n > 0 "bad amount"
  need sum(l.qty for l in lots if l.sku == sku) >= n "not enough {sku}"
  rest = n; taken = []; left = []
  for l in lots
    if l.sku != sku or rest == 0: left += l
    else
      k = min(l.qty rest); rest -= k; taken += [(l.day k)]
      if l.qty > k: left += Lot(sku l.qty - k l.day)
  (taken left)
value(lots prices)
  t = {}
  for l in lots
    need l.sku in prices "no price for {l.sku}"
    t[l.sku] += l.qty * prices[l.sku]
  sort(t.items() -.1 .0)
