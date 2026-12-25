b ends_without_a_value
f(xs) 
  for x n in xs
    if x == 2: return n
g(a)
  if a > 2: return "big"
h(a)
  need a > 0
  if a > 100: fail "big"
k(a)
  h(a)
  a
m(a)
  while a > 0
    if a % 7 == 0: return a
    a -= 1
? f([(1 5) (2 7)]) == 7
? g(3) == "big"
? g(1) == none
? k(3) == 3
? m(16) == 14
? m(6) == none
