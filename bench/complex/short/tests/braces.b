!b braces
# behind `in` stands a set, whatever the number of its elements
act(a) = a in {"borrow" "return" "reserve" "cancel"}
side(s) = 1 if s not in {"D" "C"} else 0
small(xs) = [x for x in xs if x in {1 2 3 4}]
low(s) = s.lower() in {"x" "y"}
keys(k) = k in {"a": 1, "b": 2}
near(n) = n - 1 in {1 2} or n in {7}
f()
  o = []
  for x in {3 1 2 5}: o += x
  o
g()
  o = []
  for k v in {"a": 1 "b": 2}: o += ["{k}{v}"]
  o
h() = ["{k}{v}" for (k v) in {"a": 1 "b": 2}]
two(a) = {"a": 1 "b": 2}[a]
? [act(a) for a in ["borrow" "return" "reserve" "cancel" "eat"]] == [true true true true false]
? (side("D") side("C") side("x")) == (0 0 1)
? small([1 2 3 4 5 2]) == [1 2 3 4 2]
? (low("X") low("Y") low("z")) == (true true false)
? (keys("a") keys("b") keys("1")) == (true true false)
? (near(2) near(3) near(4) near(7)) == (true true false true)
? f() == [1 2 3 5]
? g() == ["a1" "b2"]
? h() == ["a1" "b2"]
? two("b") == 2
emptied(xs)
  m = {"a": 1}; m.clear(); s = {""}; s.clear(); r = [[1] [2]]; r[0].clear()
  for xs: m[it] += 1; s.add(it)
  (m s r)
? emptied(["x" "y" "x"]) == ({"x": 2 "y": 1} set(["x" "y"]) [[] [2]])
