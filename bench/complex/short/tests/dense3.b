!b dense3
first_big(xs n)
  best = None
  for x in xs:
    if x > n and (best is None or x < best): best = x
  best
rows(xs)
  r = [("a" 1 None)]
  for x in xs: r.append(("b" x x * 2))
  r
pick(xs t)
  best = min(((x i) for i x in enumerate(xs) if x >= t) default=None)
  best and (best[1] best[0] - t)
pick2(xs t)
  a s = min(((x "p{i}") for i x in enumerate(xs) if x >= t) default=(0 None))
  s and (s a - t)
kind(x)
  if isinstance(x bool): return "bool"
  if isinstance(x (int str)): return "one"
  "list" if isinstance(x list) else "?"
low(s) = s.translate({c: c + 32 for c in range(65 91)})
low2(s) = s.translate(str.maketrans(string.ascii_uppercase string.ascii_lowercase))
three(a b c) = [x + y * z for x y z in zip(a b c)]
ext(p d) = (*p d)
ext2(p d)
  q = (p[0] p[1])
  *q d
cat(p q) = (p q) + (q "x")
less(a b)
  a = set(a)
  a.difference_update(b)
  sorted(a)
full(n) = "L" + " FULL" * (n == 0)
dots(s) = [m[0] for m in re.finditer(r"a.b|[.]" s re.S)]
nocase(s) = re.findall("ab." s re.I)
inn(x xs)
  y = xs[0] if x > 3 else None
  y in xs[1:]
mix(a b) = [a None b]
? first_big([4 9 7] 5) == 7
? first_big([4 9 7] 10) == None
? rows([3]) == [("a" 1 None) ("b" 3 6)]
? pick([5 3 9] 4) == (0 1)
? pick([5 3 9] 10) == None
? pick2([5 3 9] 4) == ("p0" 1)
? [kind(1 == 1) kind(4) kind("a") kind([1])] == ["bool" "one" "one" "list"]
? low("AbZ1") == "abz1"
? low2("AbZ1") == "abz1"
? three([1 2] [3 4] [5 6]) == [16 26]
? ext((1 2) 3) == (1 2 3)
? ext2((1 2) "x") == (1 2 "x")
? cat(1 2) == (1 2 2 "x")
? less([3 1 2] [1]) == [2 3]
? [full(0) full(2)] == ["L FULL" "L"]
? dots("a\nb.acb") == ["a\nb" "." "acb"]
? nocase("xABcabd") == ["ABc" "abd"]
? [inn(4 [1 2 1]) inn(3 [1 2 1])] == [True False]
? mix(1 2) == [1 None 2]
