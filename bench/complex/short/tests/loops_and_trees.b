!b m
one Expr = Num n | Neg x | Add a b | Nil
value(e)
  match e
    Num n: n
    Neg x: -value(x)
    Add a b: value(a) + value(b)
    else: 0
isneg(e)
  match e
    Neg x: true
    else: false
collatz(n)
  k = 0
  while n != 1
    n = n // 2 if n % 2 == 0 else 3 * n + 1
    k += 1
  k
order(n)
  q = [1]
  out = []
  while q
    x = pop(q 0)
    out += x
    if 2 * x <= n: q += 2 * x
    if 2 * x + 1 <= n: q += 2 * x + 1
  out
find(xs lim=3)
  i = 0
  while true
    if xs[i] > lim: ret i
    i += 1
up(n)
  k = 0
  while k < n: k += 1
  k
walk(n) 
  k = 0
  while k < n: k += walk(k) + 1
  k
? value(Add(Num(4) Neg(Num(1)))) == 3
? value(Nil) == 0
? isneg(Neg(Num(1)))
? collatz(27) == 111
? order(6) == [1 2 3 4 5 6]
? find([1 2 3 4]) == 3
? find([1 2 3 4] 1) == 1
? find([1]) fails "no place 1"
? walk(3) == 3
? set([1 2]) + set([3]) - set([2]) == set([3 1])
? up(9000) == 9000
rec P name w
heavy(ps name) = keep(ps it.name != name and 1 < w < 9 <= 9)
double(x) = 2 * x
joinup(xs)
  out = [0]
  out += xs
  out += 7
  out
drain(q)
  t = 0
  while q
    a b = pop(q 0)
    t = 10 * t + b
  t
? map(heavy([P("a" 1) P("b" 2) P("c" 3) P("d" 9)] "c") name) == ["b"]
? map([1 2] double) == [2 4]
? joinup([1 2]) == [0 1 2 7]
? drain(set([(2 5) (1 7)])) == 75
