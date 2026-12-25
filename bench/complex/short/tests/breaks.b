!b breaks
evens(xs)
  for xs
    if it % 2: continue
    emit it
first(xs k)
  r = none
  for i x in xs
    if x > k
      r = i
      break
  r
collatz(n)
  k = 0
  while true
    if n == 1: break
    n = n // 2 if n % 2 == 0 else 3 * n + 1
    k += 1
  k
walk(s)
  out = []
  depth = 0
  for c in s
    match c
      "(": depth += 1
      ")"
        if depth == 0: break
        depth -= 1
        continue
      " ": continue
      else: out += [c * (depth + 1)]
    out += ["."]
  (out depth)
pairs2(n)
  for i in 0..<n
    for j in 0..<n
      if j == i: break
      if (i + j) % 2 == 0: continue
      emit (i j)
    if i == 3: break
label(xs)
  for xs
    emit match it
      1: "one"
      2: "two"
      9: break
      else: continue
find2(m k)
  while k in m
    k = m[k]
    if k > 10: return "big"
    if k == 5: break
  "end {k}"
tries(n)
  c = 0
  do n
    if c >= 3: break
    c += 1
  c
total(xs)
  s = 0
  for xs
    if it < 0: break
    if it == 0
      s += 100
      continue
    s += it
  s
early(xs)
  for xs
    if it == 7: return "seven"
    if it == 8: break
  "none"
? evens([1 2 3 4]) == [2 4]
? first([1 5 9] 4) == 1
? first([1 5 9] 10) == none
? collatz(6) == 8
? walk("a(b c)d) e") == (["a" "." "." "bb" "." "cc" "." "d" "."] 0)
? pairs2(9) == [(1 0) (2 1) (3 0) (3 2)]
? label([1 5 2 9 1]) == ["one" "two"]
? find2({1: 2 2: 5 5: 6} 1) == "end 5"
? find2({1: 2 2: 50} 1) == "big"
? tries(10) == 3
? total([1 0 2 -1 50]) == 103
? map([[1 7 8] [8 7] []] early) == ["seven" "none" "none"]
