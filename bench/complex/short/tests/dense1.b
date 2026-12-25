!b dense1
swap(a b) = b a
two(a) = a[0], a[1]
grid(w h)
  d = {}
  for x in range(w)
    for y in range(h): d[x y] = x * y
  d[w - 1 h - 1] d
say_it(t) = "bad {t!r} {t!s}"
sign(n)
  if n > 0: "plus" else "other"
sign2(n)
  if n > 0: return "plus"
  elif n < 0: return "minus" else: return "zero"
kind(x)
  y = 0
  if x: y = 1 if x > 5 else 2 else: y = 3
  y
one T = Num n | Add a b | Nil
val(t)
  match t
    case Num(n): n
    case Add(a, b): val(a) + val(b)
    case Nil: 0
word(w)
  match w
    case "a" | "b": 1
    case "c": 2
    case _: 3
num(m) = int(m or 1)
all_of(s) = re.findall(r"\d+|[\s\S]" s)
not_blank(s) = re.findall(r"[^\S\n]+|[\S\n]+" s)
least(xs)
  b = math.inf
  for x in xs: b = min(b x)
  b
least2(xs) = min(float("inf") *xs)
runs(s) = [(k len(list(g))) for k, g in groupby(s)]
bits(n) = n.bit_length() n.bit_count()
add3(a b c) = a + b * 10 + c * 100
spread(p c) = add3(*p c)
grow(xs)
  t = ()
  for x in xs: t = (x *t)
  t + (9,)
heap(xs)
  h = []
  for x in xs: heapq.heappush(h x)
  r = []
  while h: r.append(heapq.heappop(h))
  r
? swap(1 2) == (2 1)
? two([5 6 7]) == (5 6)
? grid(3 3)[0] == 4
? grid(2 2)[1] == {(0 0): 0 (0 1): 0 (1 0): 0 (1 1): 1}
? say_it("a'b") == "bad \"a'b\" a'b"
? say_it("ab\n") == "bad 'ab\\n' ab\n"
? [sign(1) sign(0)] == ["plus" "other"]
? [sign2(1) sign2(0) sign2(-4)] == ["plus" "zero" "minus"]
? [kind(0) kind(3) kind(9)] == [3 2 1]
? val(Add(Num(4) Add(Num(5) Nil))) == 9
? [word("a") word("b") word("c") word("d")] == [1 1 2 3]
? [num("") num("12")] == [1 12]
? all_of("12 a\n") == ["12" " " "a" "\n"]
? not_blank("a b\n c") == ["a" " " "b\n" " " "c"]
? least([4 2 8]) == 2
? runs("aabbba") == [("a" 2) ("b" 3) ("a" 1)]
? bits(10) == (4 2)
? spread((1 2) 3) == 321
? grow([1 2 3]) == [3 2 1 9]
? heap([5 1 4 1]) == [1 1 4 5]
? least2([3 -2 7]) == -2
