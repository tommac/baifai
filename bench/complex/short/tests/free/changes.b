!b changes
postfix(s)
  t = [" "] + list(s)[::-1]; o = []
  chain(ops f)
    f()
    while t[-1] in ops
      c = t.pop(); f(); o.append(c)
  one()
    o.append(t.pop())
  chain("+-" one)
  o t
twice(n)
  o = []
  add()
    o.append(n)
  again(g)
    g(); g()
  again(add)
  o
fixed(xs)
  fix(r)
    r.append(9)
    len(r)
  n = [x for x in map(fix xs)]
  (n xs)
grow(xs y)
  xs += y
  xs
pushed(n)
  o = [(1 2)]
  o += (n n + 1)
  o += "ab"
  o += {7: 8}
  o
? postfix("a+b") == (["a" "b" "+"] [" "])
? postfix("a+b-c") == (["a" "b" "+" "c" "-"] [" "])
? twice(3) == [3 3]
? fixed([[1] [2 3]]) == ([2 3] [[1 9] [2 3 9]])
? grow([1] [2 3]) == [1 2 3]
? grow(["x"] "bc") == ["x" "b" "c"]
? grow([] (1 "a")) == [1 "a"]
? pushed(4) == [(1 2) 4 5 "a" "b" 7]
