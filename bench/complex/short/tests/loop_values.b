!b loop_values
# a loop gives a variable the list of its emits, or without an emit the last value of each round
# a program's own flat, first, sort and get don't change what comprehensions, max and pop do
flat(es) = [p for (id ps) in es for p in ps]
first(x) = 5
sort(x) = "s"
rounds(es)
  t = 0
  r = for (id ps) in es
    if id == "z": continue
    t += len(ps)
    emit match id
      "a": "A"
      else: "B{t}"
  r
doubled(es)
  q = for p in flat(es): p * 2
  q
pairs(n)
  w = for x in 1..9
    if x == n: break
    for y in 1..x: emit (x y)
  w
halves(n)
  r = while n > 1
    n //= 2
    emit n
  r
last(b)
  xs = [3 1 2]
  y = xs.pop()
  need b in (2 3) "two or three"
  (y xs)
queue(ts m)                          # what a condition says about q counts for the lines before it, too
  q = {}
  for t in ts
    if len(q.get(t [])) > 0 and q[t][0] != m: q[t] = q[t][1:]
    q[t] += [m]
  q
? rounds([("a" [1 2]) ("z" [9]) ("b" [3])]) == ["A" "B3"]
? rounds([]) == []
? doubled([("a" [1 2]) ("b" [3])]) == [2 4 6]
? pairs(3) == [(1 1) (2 1) (2 2)]
? pairs(1) == []
? halves(9) == [4 2 1]
? last(2) == (2 [3 1])
? last(4) fails "two or three"
? (first(0) sort(2)) == (5 "s")
? max([("a" [1]) ("b" [1 2])] key=lambda e: len(e[1])) == ("b" [1 2])
? queue(["a" "a"] "x") == {"a": ["x" "x"]}
? unique([3 1 3 2 1]) == [3 1 2]
? unique(["a" "bb" "c"] key=len) == ["a" "bb"]
? unique([(1 2) (1 3)] .0) == [(1 2)]
? distinct([1 2])
? not distinct(["a" "b"] len)
