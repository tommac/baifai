!b names
rec S a b
rec I x
rec B y
rec U z
rec Bytes q
one T = L n | N s t
one R = l1 l2 | j3 j4
f(s) = s.a + 1
g(t)
  match t
    L n: n
    N s t: g(s) + g(t)
h(r)
  match r
    l1 x: x
    j3 x: 0 - x
cli_main(x) = x
main(x) = x
l_push(x) = x
l_x(l_y)
  r_0 = l_y + 1
  t_0 = r_0 + 1
  t_0
t_0(x) = x + 1
r_1(x) = x
test_0(x) = x
l5(x)
  l6 = 0
  for l7 in x
    if l7 > 1: l6 += l7
    else: l6 -= l7
  while l6 > 10
    l6 -= 1
  l6
j1(x j2)
  if x > j2: j3 = x
  else: j3 = j2
  j3
get(x) = x + 5
len(xs) = 7
fold(x) = x
match1(let if1 tup) = let + if1 + tup
show S(1 "x^")
show L(2)
show N(L(1) L(2))
show l1(4)
show set(["a"])
show [I(1) I(2)]
? f(S(1 "x")) == 2
? S(1 "") == S(1 "") and U("a").z == "a" and B(4).y == I(4).x and Bytes(1).q == 1
? "{S(1 "x")}" == "S(1 \"x\")"
? g(N(L(1) L(2))) == 3
? h(l1(4)) + h(j3(5)) == -1
? cli_main(1) + main(1) + l_push(1) + r_1(1) + test_0(1) + fold(1) == 6
? l_x(1) == 3
? t_0(1) == 2
? l5([1 2 3 40]) == 10
? j1(3 4) == 4
? get(1) == 6
? len([1]) == 7
? match1(1 2 3) == 6
