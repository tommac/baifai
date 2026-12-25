!b as_python
rec P name n
f(m)
  out = []
  for k v in m.items(): out += k + v
  for i x in enumerate([5 6]): out += i * x
  for (i x) in enumerate([5 6]): out += i * x
  out
g(m k) = m.get(k) or 7
h(a b) = a or b
isbig(x) = x > 1
nested(ps)
  for ps: emit count([1 2 3] it > n)
? f({1: 2 3: 4}) == [3 7 0 6 0 6]
? [g({1: 0 2: 5} 1) g({1: 0 2: 5} 2) g({1: 0} 3)] == [7 5 7]
? h("" "x") == "x"
? h([1] []) == [1]
? (0 or 5) == 5
? (3 and 4) == 4
? (true or false) and not ("" or "")
? "abcabc".count("bc") == 2
? [1 2 1].count(1) == 2
? count([1 2 3] it % 2) == 2
? count([1 2 3] isbig) == 2
? count([P("a" 1) P("b" 0)] n) == 1
? count([true false true] true) == 2
? nested([P("a" 1) P("b" 0)]) == [2 3]
? count({"a": 1} "a") == 1
? dict([(1 2) (3 4)]) == {1: 2 3: 4}
? dict([1 2] (it it * 2)) == {1: 2 2: 4}
? dict([1 2] x: (x x * 2)) == {1: 2 2: 4}
? dict([1 2] x: x x * 2) == {1: 2 2: 4}
? dict({1: 0 2: 5} k v: (v k)) == {0: 1 5: 2}
? dict([P("a" 1)] name) == {"a": P("a" 1)}
? dict([P("a" 1)] name n) == {"a": 1}
? group([1 2 3] it % 2) == {0: [2] 1: [1 3]}
? group([1 2 3] x: x % 2 -x) == {0: [-2] 1: [-1 -3]}
? sum({1: 2 3: 4}.items() k v: k * v) == 14
? {1: 2}.items() == [(1 2)]
? {1: 2}.values() == [2]
? enumerate("ab") == [(0 "a") (1 "b")]
? "abc".startswith("ab") and "abc".endswith("c") and " a ".strip() == "a"
? "a b".split() == ["a" "b"]
? ",".join(["a" "b"]) == "a,b"
? join(["a" "b"] ",") == "a,b"
? join("ab" "-") == "a-b"
? sorted([2 1]) == [1 2]
? reversed([2 1]) == [1 2]
? list("ab") == ["a" "b"]
? list(range(3)) == [0 1 2]
? range(2 4) == [2 3]
? filter([1 2] it > 1) == [2]
? "a1".isalnum() and "1".isdigit() and "a".isalpha()
? sum([true false true]) == 2
? 1 + (2 > 1) == 2
? true + true == 2
? sort([3 1 2] x: x % 2 -x) == [2 3 1]
? min([3 1 2] x: x % 2 x) == (0 2)
? map([1 2] x: x x + 1) == [(1 2) (2 3)]
? distinct([(1 2) (1 3)] (a b): a b)
? keep({1: 0 2: 5} k v: v > 0) == {2: 5}
? keep({1: 0 2: 5}.items() k v: v > 0) == [(2 5)]
? keep({1: 0 2: 5} it > 1) == [2]
? keep([5 0] i x: x) == [(0 5)]
number(xs)
  for i x in enumerate(xs 1): say "{i}. {x}"
numbers(xs)
  for i (a b) in enumerate(xs 1): emit (i a + b)
? number(["a" "b"]) == "1. a\n2. b"
? numbers([(1 2) (3 4)]) == [(1 3) (2 7)]
? enumerate("ab" 5) == [(5 "a") (6 "b")]
? map(enumerate([7 8] 1) (i x): i * x) == [7 16]
z2(xs ys)
  for a b in zip(xs ys): emit a * b
s2(m)
  for k v in sorted(m.items() .1): emit "{k}{v}"
e2(ps)
  for i p in enumerate(ps): emit i + p.0
c2(cells)
  for x y in cells: emit x * y
? z2([1 2] [3 4]) == [3 8]
? s2({"a": 2 "b": 1}) == ["b1" "a2"]
? e2([(5 1) (6 1)]) == [5 7]
? c2(set([(2 3) (4 5)])) == [6 20]
? map(zip([1 2] [3 4]) a b: a * b) == [3 8]
? map(rev(pairs({1: 2 3: 4})) k v: k + v) == [7 3]
ranks(m)
  for i (k v) in sort(pairs(m) -.1): emit "{i}{k}{v}"
both2(is ps)
  for i (a b) in zip(is ps): emit i * (a + b)
? ranks({"a": 1 "b": 2}) == ["0b2" "1a1"]
? both2([2 3] [(1 2) (3 4)]) == [6 21]
host(s)
  (a b) = split(s ":")
  "{b}/{a}"
swap(xs)
  a b = xs
  [b a]
day(s)
  m = re.fullmatch(r"(\d+)-(\d+)" s)
  need m "no date"
  (y d) = m.groups()
  int(y) + int(d)
path(s)
  (a sep b) = s.partition("/")
  (a sep b)
clock(n)
  (h m) = divmod(n 60)
  (h m)
? host("a:80") == "80/a"
? host("a:80:1") fails "3 values for 2 names"
? host("a") fails "1 values for 2 names"
? swap([1 2]) == [2 1]
? day("12-30") == 42
? day("x") fails "no date"
? path("a/b/c") == ("a" "/" "b/c")
? path("é") == ("é" "" "")
? clock(135) == (2 15)
? divmod(-7 2) == (-4 1)
? divmod(1 0) fails "division by zero"
