!b u
f(a xs)
  r = ""
  if a == 1
    if len(xs) == 0: r = "none"
    else
      n = len(xs)
      r = "n {n}"
  elif a == 2
    if len(xs) > 3: r = "many"
    else
      n = xs[0]
      r = "x {n}"
  else
    n = "text"
    r = n
  r
g(p)
  (a s n) = p
  b (c d) = (a (s n))
  (b c d)
h(x)
  if x > 1
    if x > 2: y = 1
    else: y = 2
  else: y = 3
  y
? f(1 [5 6]) == "n 2"
? f(2 [5 6]) == "x 5"
? f(3 []) == "text"
? g((1 "a" 2)) == (1 "a" 2)
? map([1 2 3] h(it)) == [3 2 1]
nb(n)
  out = []
  for b in 0..<n
    o = []
    for m in ["D" "L"]
      if b > 0: o += [(m b)]
    out.append(o)
  t = 0
  for (m j) in out[1]: t += j
  (t out)
ms(xs)
  out = []
  for x in xs: out += [x]
  out
? nb(2) == (2 [[] [("D" 1) ("L" 1)]])
? ms([1 2]) == [1 2]
early(xs)
  for xs
    if it > 1: return it
  none
? early([1 5]) == 5
? early([1]) == none
? "abcdef"[1..<3] == "bc"
? [1 2 3 4][1..2] == [2 3]
? "aéb"[1] + "abc"[-1] == "éc"
