!b
need(c m)
  if not c: fail "own " + m
say(x log)
  log.append(x)
show(x) = "<" + str(x) + ">"
f(x)
  log = []
  say(x log)
  need(x > 0 "low")
  if x > 5: need(x < 9 "high")
  f"{show(x)}{len(log)}"
g(need)
  need -= 1
  need
h(x *rest)
  one two t = x + 1 x + 2 rest
  one += 1
  one two t
count(*xs) = len(xs)
A B = "ab" "cd"
? f(1) == "<1>1"
? f(0) fails "own low"
? f(9) fails "own high"
? g(3) == 2
? h(1 5 6) == (3 3 (5 6))
? count(g lambda b: b) == 2
? count(g lambda b: -b g) == 3
? count(3 lambda: 5 g) == 3
? A + "," + B == "ab,cd"
? reduce(int.__add__ [1 2 3]) == 6
? int.__floordiv__(-7 2) == -4
