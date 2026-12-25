!b early_values
sgn(x)
  if x < 0
    -1
  y = x * 2
  y
first(xs)
  for x in xs
    if x > 2
      x
  0
peek(t p) t[p] if p < len(t) else ''
free(g y x) 0 <= y < len(g) and 0 <= x < len(g[0]) and g[y][x] != '#'
scan(t)
  p = 0
  look() t[p] if p < len(t) else ''
  r = []
  while True
    c = look()
    if c == ''
      r
    p += 1
    r.append(c)
kind(x)
  match x
    0
      "zero"
    1
      "one"
  y = x + 1
  "big" if y > 3 else "small"
safe(s)
  try
    v = int(s)
  except ValueError
    -1
  v * 2
part(xs i)
  if i < len(xs)
    xs[i]
  else
    if i > 9
      xs[0]
  "none"
idle(xs)
  r = []
  for x in xs
    if x
      ...
    else
      [r.append(1) for _ in range(2)]
    if x > 1: r.append(x)
  for x in xs
    x
  len(r)
shown(xs)
  for x in xs
    show x len(xs)
  show("end")
  show = 3
  show + 1
? [sgn(-3) sgn(4)] == [-1 8]
? [first([1 5 7]) first([1])] == [5 0]
? [peek("ab" 0) peek("ab" 5) free(["#."] 0 1) free(["#."] 0 0)] == ["a" "" True False]
? scan("abc") == ["a" "b" "c"]
? [kind(0) kind(1) kind(2) kind(5)] == ["zero" "one" "small" "big"]
? [safe("4") safe("x")] == [8 -1]
? [part([4 5] 1) part([4 5] 2) part([4 5] 12)] == [5 "none" 4]
? idle([0 1 2]) == 3
? shown([1]) == 4
