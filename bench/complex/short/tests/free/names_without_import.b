day(s) = s if isinstance(s date) else date.fromisoformat(s)
cents(x) = str(Decimal(str(x)).quantize(Decimal("0.01") rounding=ROUND_HALF_UP))
thirds(n) = sum(map(Fraction ["1/3"] * n))
match(b)
  t = b.upper()
  t + "!"
own(date)
  date + 1
? str(day("2024-02-03")) == "2024-02-03"
? day(day("2024-02-03")).year == 2024
? cents(1.005) == "1.01"
? thirds(3) == 1
? match("a") == "A!"
? own(2) == 3
? "{date}".replace("{date}" "x") == "x"
x = 3
r = []
match(x)
  3: r.append("t")
  _: r.append("n")
match (x)
  4: r.append("t")
  _: r.append("n")
? r == ["t" "n"]
