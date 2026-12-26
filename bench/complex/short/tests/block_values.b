!b block_values
one T = L n | N a b
f(a n)
  r = match a
    "x" "y": 1
    "z"
      if n > 2: 7
      elif n == 2
        n += 1
        n
      else: 0
    else: -1
  r
g(xs)
  out = []
  for xs
    out += if it > 2: ["big"]
    elif it < 0: ["neg"]
    else
      m = it * 2
      ["small {m}"]
  out
h(xs)
  for xs
    emit if it % 2: it
  
k(xs)
  t = 0
  for xs
    t += match it
      0..3: 1
      -5 9: 100
    say if it == 9: "nine"
    else: "{t}"
q(xs)
  d = {}
  d["a"] = if len(xs) > 1: pop(xs)
  else: 0
  d["b"] = if xs: sort(xs)[0]
  else: -1
  (d xs)
e(t)
  v = match t
    L n: n
    N a b: e(a) + e(b)
  v * 2
w(n)
  return match n
    1: "one"
    2: "two"
    else: "many"
z(b)
  match b
    true: "yes"
    false: "no"
u(xs x)
  remove(xs x)
  xs
early(n)
  x = if n > 5: return 0
  else: n
  x + 1
? [f("x" 0) f("y" 0) f("z" 3) f("z" 2) f("z" 1) f("q" 0)] == [1 1 7 3 0 -1]
? g([3 -1 1]) == ["big" "neg" "small 2"]
? h([1 2 3]) == [1 3]
? k([0 9 -5 3 4]) == "1\nnine\n201\n202\n202"
? q([3 1 2]) == ({"a": 2 "b": 1} [3 1])
? q([3]) == ({"a": 0 "b": 3} [3])
? e(N(L(1) L(2))) == 12
? map([1 2 3] w(it)) == ["one" "two" "many"]
? [z(true) z(false)] == ["yes" "no"]
? u([3 1 3] 3) == [1 3]
? u(set([1 2]) 2) == set([1])
? u([1] 2) fails "isn't there"
? [early(9) early(1)] == [0 2]
chain(n)
  if n > 2: "big"
  else if n > 1: "two"
  else if n < 0: fail "negative {n}"
  else: "small"
pick(a)
  match a
    "x": 1
    "y"
      if a == "z": return 5
      2
    else: fail(a)
one1(xs) = xs[0] if xs else fail("no element")
later(n)
  r = if n > 0: n
  else: fail "not positive"
  r * 2
union(xs)
  s = set([])
  for xs: s += set([it])
  t = set([])
  for xs: t += it
  (s t)
? map([3 2 1] chain) == ["big" "two" "small"]
? chain(-1) fails "negative -1"
? [pick("x") pick("y")] == [1 2]
? pick("q") fails "q"
? one1([4]) == 4
? one1([]) fails "no element"
? later(2) == 4
? later(0) fails "not positive"
? union([1 2 1]) == (set([1 2]) set([1 2]))
