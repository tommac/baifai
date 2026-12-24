!b headers
day(d) = need d >= 0 "bad day {d}"
next(d)
  day(d)
  d+1
half(n) =
  need n%2==0
  n//2
kind(n) = match n
  0: "zero"
  1..9: "digit"
  else: "many"
sign(n) = if n > 0: 1
elif n < 0: -1
else: 0
evens(n) = for i in 0..n
  if i%2 == 0: emit i
span(a b)
  s = 0
  for d in a+1..b: s += d
  s
tight(a b) = [a+b a-b a*b a//b a%b -a a -b (a)-1 a-(-b)]
place(xs i) = xs[i+1]-xs[i]
bad(x) = fail "no {x}"
? next(1) == 2
? day(-1) fails "bad day -1"
? half(6) == 3
? half(5) fails "need"
? map([0 5 12] kind) == ["zero" "digit" "many"]
? map([5 -5 0] sign) == [1 -1 0]
? evens(5) == [0 2 4]
? span(2 5) == 12
? tight(7 2) == [9 5 14 3 1 -7 7 -2 6 9]
? place([3 8 1] 0) == 5
? bad(3) fails "no 3"
