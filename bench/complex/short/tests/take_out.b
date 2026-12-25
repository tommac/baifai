!b take_out
take(xs i)
  x = pop(xs i)
  (x xs)
drop(xs x)
  pop(xs find(xs x))
  xs
last2(xs)
  a = pop(xs)
  b = pop(xs)
  (a b xs)
queue(n)
  q = [n]
  out = []
  while q
    x = pop(q 0)
    out += x
    if x > 0: q += x // 2
  out
mp(m k)
  v = pop(m k)
  (v m)
st(s)
  x = pop(s 0)
  (x s)
dl(xs)
  del(xs 1)
  del xs[0]
  xs
nested(m)
  x = pop(m["a"] 1)
  (x m)
? take([4 5 6] 1) == (5 [4 6])
? take([4 5 6] 0) == (4 [5 6])
? take([4 5 6] -1) == (6 [4 5])
? take([4] 3) fails "no place 3"
? drop(["a" "b" "c"] "b") == ["a" "c"]
? last2([1 2 3]) == (3 2 [1])
? queue(4) == [4 2 1 0]
? mp({"x": 1 "y": 2} "y") == (2 {"x": 1})
? mp({0: 1 5: 2} 5) == (2 {0: 1})
? mp({"x": 1} "z") fails "no key 'z'"
? st(set([3 1 2])) == (1 set([2 3]))
? dl([1 2 3 4]) == [3 4]
? nested({"a": [1 2 3]}) == (2 {"a": [1 3]})
? del(set([1 2]) 1) == set([2])
