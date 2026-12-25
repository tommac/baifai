!b h
rec P x y
two(a b) = a - b
opt(n) = none if n < 0 else n
bad(xs) = xs[9]
outer(xs) = 1 + bad(xs)
change(p)
  p.x = 1
  p
twice(p)
  q = change(p)
  p.x + q.x
grid(n) = map(0..<n r: map(0..<n c: r * n + c))
rep(n)
  s = ""
  do n: s += "ab"
  s
? two(5 -3) == 8
? opt(-1) == none
? opt(2) == 2
? outer([1]) fails
? outer([1]) fails "no place 9"
? twice(P(5 0)) == 2
? (1 2) + (3 4) == (1 2 3 4)
? unique([2 1 2]) == [2 1]
? distinct([(1 2) (1 3)] .1)
? dict([P(1 2) P(3 4)] x y) == {1: 2 3: 4}
? group([1 2 3 4] it % 2) == {0: [2 4] 1: [1 3]}
? map([1 2] x: count([1 2 3] it > x)) == [2 1]
? get({"a": 1} "b" 0) == 0
? {"a": 1}.get("a") == 1
? get({"a": 1} "b") == none
? pairs({"b": 1 "a": 2}) == [("b" 1) ("a" 2)]
? del({"a": 1} "a") == {}
? find([5 6] 6) == 1
? find("abc" "z") == -1
? pad("a" 3) + pad("b" -3) == "  ab  "
? "a,b".split(",") == ["a" "b"]
? 1..3 == [1 2 3]
? -7 // 2 == -4
? -7 % 2 == 1
? grid(2) == [[0 1] [2 3]]
? rep(2) == "abab"
? [1] * 3 + [2] == [1 1 1 2]
? {1: 2} + {3: 4} == {1: 2 3: 4}
? join([1 2] ",") == "1,2"
? str(5) + "x" == "5x"
? min(3 1 2) == 1
? min([P(3 1) P(1 2)] x) == 1
? sum([]) == 0
? keys({2: 0 1: 0}) == [2 1]
? words(" a  b ") == ["a" "b"]
? "abc"[1:] == "bc"
? "b" in "abc"
? keep("a1b2" digits(it)) == ["1" "2"]
? (3 "x").1 == "x"
? max([]) fails "nothing"
? flat([[1] [2]]) == [1 2]
? tokens("a<=b" "<=") == ["a" "<=" "b"]
? not (1 == 2 or 3 < 2)
? keep([3 1 2] it > 1).sort() == [2 3]
? index(["a" "b"] "b") == 1
? "abc".index("c") == 2
? index([1] 2) fails "isn't there"
