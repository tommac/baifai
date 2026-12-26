!b dense9
runs(xs f)
  out = []
  k = None
  for x in xs
    v = f(x)
    if v != k: out.append((v 1))
    else: out[-1] = (v out[-1][1] + 1)
    k = v
  out
parity(xs) = runs(xs lambda n: n % 2)
over(xs k) = runs(xs lambda n: n > k)
half(n) = n // 2
halves(xs) = runs(xs half)
truths(xs) = runs(xs bool)
fold(t leaf node)
  if len(t) == 1: return leaf(t[0])
  node(fold(t[:1] leaf node) fold(t[1:] leaf node))
total(t) = fold(t lambda a: a lambda a b: a + b)
shape(t k) = fold(t lambda a: str(a + k) lambda a b: "({a} {b})")
best(xs key=lambda x: -x) = sorted(xs key=key)
twice(f x) = f(f(x))
quad(x k)
  def up(v): return v + k
  twice(up x)
low(s) = re.sub("[A-Z]" lambda m: m[0].lower() s.strip())
swap(s) = re.sub(r"(\w)-(\w)" lambda m: m.group(2) + "-" + m[1] s)
star(m) = "*" * len(m.group())
hide(s) = re.sub(r"\d+" star s)
last(xs)
  for x in xs: pass
  x
upto(xs k)
  for x in xs
    if x > k: break
  x
known(xs)
  x = 100
  for x in xs: pass
  x
pair_last(ps)
  a = 0
  for a b in ps
    b += 1
  a
again(xs)
  s = 0
  for i in range(3)
    for x in xs
      s += x
    s += x * 10
  s
spans(ev k)
  r = []
  c = 0
  for i,(t,d) in enumerate(ev)
    n = c + d
    if c < k <= n: a = t
    if n < k <= c: r.append((a t))
    c = n
  r
branch(x)
  if x > 1: k = "big"
  k
clock(t l) = ("{}:{:02d}".format(t // 60 t % 60) max(0 t - l))
fill(a b) = "{1}{{}}{0:>4}{n}".format(a b n=a + 1)
sums(xs) = list(accumulate(xs initial=5))
flip(x) = (~x ~0)
i = 7
top() = i
? parity([1 3 2 5]) == [(1 2) (0 1) (1 1)]
? over([1 3 2 5] 2) == [(false 1) (true 1) (false 1) (true 1)]
? halves([2 3 4]) == [(1 2) (2 1)]
? truths([0 0 4]) == [(false 2) (true 1)]
? total([1 2 3]) == 6
? shape([1 2 3] 1) == "(2 (3 4))"
? best([1 3 2]) == [3 2 1]
? best([1 3 2] lambda x: x) == [1 2 3]
? best(["bb" "a"] key=len) == ["a" "bb"]
? quad(1 5) == 11
? low(" Red BeaN ") == "red bean"
? swap("a-b c-d") == "b-a d-c"
? hide("a12 b345") == "a** b***"
? last([4 5 6]) == 6
? last([]) == 6 fails
? upto([1 5 9] 3) == 5
? known([]) == 100
? known([3 4]) == 4
? pair_last([(1 2) (3 4)]) == 3
? again([1 2]) == 69
? spans([(5 1) (9 -1) (12 1) (20 -1)] 1) == [(5 9) (12 20)]
? branch(2) == "big"
? branch(1) == "big" fails
? clock(65 5) == ("1:05" 60)
? fill(3 "x") == f"x{{}}   34"
? sums([1 2]) == [5 6 8]
? flip(4) == (-5 -1)
? top() == 7
