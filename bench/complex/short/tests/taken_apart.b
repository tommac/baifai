!b taken_apart
k1()
  t = 0
  for s e in [[1 4] [6 9]]
    t += e - s
  t
k2()
  x = [3 5]
  a b = x
  a * 10 + b
k4()
  [("g" "ml" "pc").index(u) for u in ["pc" "g"]]
k5()
  r = []
  for a b in [(1 4) (2 6)]
    for e in ((a 1) (b -1))
      r.append(e)
  r
k6()
  sorted(e for a b in [(1 4) (2 6)] for e in ((a 1) (b -1)))
k8()
  p = (0 0)
  1 if p else 2
k9()
  ["ab".isascii() "é".isascii() "".isascii()]
k10()
  m = [[1 4] [6 9]]
  m[-1][1] = 12
  [(s e) for s e in m]
k11()
  {"a": sum(e - s for s e in [[1 4] [6 9]])}
k12()
  len((1 2 3)) + sum((1 2 3)) + max((4 9 2))
m1()
  [bool(re.fullmatch(r"(?:[1-9][0-9]?(?=[FBLR(])|[FBLR() ])*" t)) for t in ["3F" "3 F" "12(F)" "3" "" "F2B"]]
m2()
  re.findall(r"(?<!\d)0" "0 10 00 a0") + re.sub(r"(?<=[a-z])(?=[A-Z])" "_" "helloWorldAbC").split("_") + re.findall(r"\d+(?!x)" "12x 34 5x6")
m3()
  [bool(re.search(r"a(?!b)" t)) for t in ["ab" "a" "ac" "abab a"]] + [bool(re.search(r"(?<=a)$" t)) for t in ["ba" "ab" ""]]
m4()
  r = []
  for i (a b) in enumerate([[1 2] [3 4]])
    r.append(i * a + b)
  for (a b) c in [([1 2] 3) ([4 5] 6)]
    r.append(a * b * c)
  r
m5()
  g = [[[1] [2]] [[3] [4]]]
  for a b in g
    a.append(9)
    b += [8]
  g
m7()
  d = {"x": [1 2] "y": [3 4]}
  [k + str(a + b) for k (a b) in d.items()]
m8()
  [x for t in [(1 2 3) (4 5 6)] for x in t] + list((7 8)) + sorted((3 1 2)) + [(5 6 5).count(5)]
n1()
  d = {"E": (0 1) "W": (0 -1)}
  r c p = 0 3 ""
  while (r c) != (0 0)
    for k (y x) in d.items()
      if c + x < c
        break
    p += k
    r += y
    c += x
  p
n2()
  for i (a b) in enumerate([(1 2) (3 4)])
    pass
  (i a b)
n3()
  for (a b) c in [((1 2) 3) ((4 5) 6)]
    if a == 1
      break
  a + b * c
n4()
  t = 0
  for a b in [[1 2] [3 4]]
    t += a
  (t a b)
n5()
  r = []
  for g in [[[1 2] [2 3]] [[7 8]]]
    for s e in g
      r.append(s)
  r
n6()
  r = {}
  for k v in [["a" "b"] ["c" "d"]]
    r[k] = v
  r
n7()
  {k: v for k v in [["a" "b"] ["c" "d"]]}
n8()
  dict([["a" "b"] ["c" "d"]])
n10()
  g = [[1 2 3] [4 5 6]]
  [(i sum(row)) for i row in enumerate(g)]
n11()
  [b + a for a b in ["ab" "cd"]]
n13()
  d = dict(["ab" "cd"])
  a b = "xy"
  (d a b)
n14()
  h(g)
    t = 0
    for s e in g
      t += e * 10 + s
    return t
  h([[1 2] [3 4]])
n15()
  sorted({a: b for a b in ["ab" "cd"]}.items())
r1()
  runs(spans k)
    ev = sorted([(s -1) for s e in spans] + [(e 1) for s e in spans])
    out = []
    c = 0
    a = 0
    for t x in ev
      p = c
      c -= x
      if p < k <= c
        a = t
      elif c < k <= p
        out.append((a t))
    return out
  v = [(0 100) (0 50) (50 100) (160 200) (259 300) (300 320) (310 330)]
  (runs(v 2) runs(v 1))
r2()
  r = []
  for g in [[1 2] [3 9] []]
    for x in g
      if x > 5
        r.append("big")
        break
    else
      r.append("small")
  r
r3()
  i = 0
  while i < 5
    i += 1
    if i == 9
      break
  else
    i = 100
  i
r4()
  s = frozenset()
  t = s | {3}
  (len(s) sorted(t) 3 in t)
r5()
  "{:02d}:{:02d}".format(*divmod(125 60))
seq(text p d)
  out = []
  while p < len(text) and text[p] != ")"
    k = 2
    if text[p] == "("
      u p = seq(text p + 1 d + 1)
    else
      u = [text[p]]
    p += 1
    out += u * k
  out p
r6()
  seq("a(bc)" 0 0)[0]
rep(text)
  p = 0
  go(d)
    nonlocal p
    out = []
    while p < len(text)
      c = text[p]
      if c == ")"
        break
      if c in "ab"
        p += 1
        u = [c]
      else
        p += 1
        u = go(d + 1)
        p += 1
      out += u * 2
    return out
  go(0)
r7()
  rep("a(b)")
r8()
  f(c w)
    if w
      if c in ("(" "-")
        return "x"
    return c
  [f("(" True) f("a" True)]
r9()
  U = {chr(c): chr(c + 32) for c in range(65 91)}
  "AbC dE".translate(str.maketrans(U)) + "abc".translate(str.maketrans({"a": "" "b": "xy"}))
r10()
  r = []
  for n in range(2 12)
    for d in range(2 n)
      if n % d == 0
        break
    else
      r.append(n)
      continue
    r.append(-n)
  r
r11()
  find(xs v)
    for i x in enumerate(xs)
      if x == v
        return i
    else
      return -1
  (find([1 2] 2) find([1 2] 5))
r12()
  for x in []
    pass
  else
    x = 5
  x
r13()
  n = 3
  for i in range(4)
    if i % 2 == 0
      continue
    for j in range(3)
      if j == 9: break
    else
      n += 1
  else
    n *= 10
  n
r14()
  "{}-{}-{x}".format(1 *(2 3) x="z")
s2()
  h = ["a" "b" "c"]
  best = None
  go(i u p)
    nonlocal best
    if i == len(h)
      l = [c for c in h if not any(c in m for m in p)]
      k = (len(l) len(p))
      if best is None or k < best
        best = k
      return
    go(i + 1 u p)
    go(i + 1 u p + [[h[i]]])
  go(0 [] [])
  best
s3()
  a = [[]]
  for m in [["a"] ["b"]]
    a += [x + [m] for x in a if not any(c in y for y in x for c in m)]
  a
s4()
  n = 0
  for x in [3 5]
    n += x > 4
    n = n + (x == 3)
  n
s6()
  r = []
  for a x in [(1 True) (2 False)]
    v = x
    if r and r[-1][1] == v
      r[-1] = (r[-1][0] v)
    else
      r.append((a v))
  r
s9()
  t = "a(bc)"
  p = 0
  group(d)
    nonlocal p
    o = []
    c = 0
    while p < len(t)
      h = t[p]
      if h == ')'
        break
      p += 1
      if h == '('
        s k = group(d + 1)
        if not k
          return [] 0
        p += 1
      else
        s = [h]
      c += 1
      o += s
    return o c
  group(0)
s10()
  [1 == True (3 > 2) > 0 (3 > 2) != 1 0 < (1 > 0) < 2 1 == (2 > 3)]
s12()
  d = {}
  for w in ["a" "b" "a"]
    d[w] = d.get(w 0) + (w == "a")
  d
u3()
  x = [3 5 7]
  a b = x
  a
u6()
  r = []
  for a b in [[1 2] [3 4 5]]
    r.append(a)
  r
u12()
  r = []
  for a b in ["ab" "cde"]
    r.append(a)
  r
above(x)
  if x > 3
    raise ValueError
  below(x)
below(x)
  if x < 0: raise ValueError()
  x
both(p) = p and (p 1)
one_if(n) = 1 if both(n) else 0
? str(k1()) == "6"
? str(k2()) == "35"
? str(k4()) == "[2, 0]"
? str(k5()) == "[(1, 1), (4, -1), (2, 1), (6, -1)]"
? str(k6()) == "[(1, 1), (2, 1), (4, -1), (6, -1)]"
? str(k8()) == "1"
? str(k9()) == "[True, False, True]"
? str(k10()) == "[(1, 4), (6, 12)]"
? str(k11()) == f"{{'a': 6}}"
? str(k12()) == "18"
? str(m1()) == "[True, False, True, False, True, True]"
? str(m2()) == "['0', '0', '0', 'hello', 'World', 'Ab', 'C', '1', '34', '6']"
? str(m3()) == "[False, True, True, True, True, False, False]"
? str(m4()) == "[2, 7, 6, 120]"
? str(m5()) == "[[[1, 9], [2, 8]], [[3, 9], [4, 8]]]"
? str(m7()) == "['x3', 'y7']"
? str(m8()) == "[1, 2, 3, 4, 5, 6, 7, 8, 1, 2, 3, 2]"
? str(n1()) == "WWW"
? str(n2()) == "(1, 3, 4)"
? str(n3()) == "7"
? str(n4()) == "(4, 3, 4)"
? str(n5()) == "[1, 2, 7]"
? str(n6()) == f"{{'a': 'b', 'c': 'd'}}"
? str(n7()) == f"{{'a': 'b', 'c': 'd'}}"
? str(n8()) == f"{{'a': 'b', 'c': 'd'}}"
? str(n10()) == "[(0, 6), (1, 15)]"
? str(n11()) == "['ba', 'dc']"
? str(n13()) == f"({{'a': 'b', 'c': 'd'}}, 'x', 'y')"
? str(n14()) == "64"
? str(n15()) == "[('a', 'b'), ('c', 'd')]"
? str(r1()) == "([(0, 100), (300, 300), (310, 320)], [(0, 100), (160, 200), (259, 330)])"
? str(r2()) == "['small', 'big', 'small']"
? str(r3()) == "100"
? str(r4()) == "(0, [3], True)"
? str(r5()) == "02:05"
? str(r6()) == "['a', 'a', 'b', 'b', 'c', 'c', 'b', 'b', 'c', 'c']"
? str(r7()) == "['a', 'a', 'b', 'b', 'b', 'b']"
? str(r8()) == "['x', 'a']"
? str(r9()) == "abc dexyc"
? str(r10()) == "[2, 3, -4, 5, -6, 7, -8, -9, -10, 11]"
? str(r11()) == "(1, -1)"
? str(r12()) == "5"
? str(r13()) == "50"
? str(r14()) == "1-2-z"
? str(s2()) == "(0, 3)"
? str(s3()) == "[[], [['a']], [['b']], [['a'], ['b']]]"
? str(s4()) == "2"
? str(s6()) == "[(1, True), (2, False)]"
? str(s9()) == "(['a', 'b', 'c'], 2)"
? str(s10()) == "[True, True, False, True, False]"
? str(s12()) == f"{{'a': 2, 'b': 0}}"
? u3() fails "3 values for 2 names"
? u6() fails "3 values for 2 names"
? u12() fails "3 values for 2 names"
? above(2) == 2
? above(4) fails "ValueError"
? above(-1) fails "ValueError"
? (one_if(3) one_if(0)) == (1 0)
? re.findall(r"(?<=\$)[0-9](?![0-9])" "$5 $12 7 $8") == ["5" "8"]
? re.fullmatch(r"(?!0)[0-9]+" "012") == none
? re.fullmatch(r"(?!0)[0-9]+" "120")[0] == "120"
? re.findall("[a-z.]+" "Ab.c" flags=re.I) == ["Ab.c"]
? (1 == true (3 > 2) > 0) == (true true)
