!b own_match
match(g d)
  if g > d
    return 1
  g + d
run(x)
  match(x 3)
  y = match(x 2)
  y + match(1 1)
kind(x)
  match(x)
    3: "three"
    n if n < 0: "below"
    _: "other"
? run(1) == 5
? run(5) == 3
? kind(3) + kind(-2) + kind(9) == "threebelowother"
