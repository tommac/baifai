!b dense4
T = re.compile(r"([1-9][0-9]?)?([A-Z(])|[ )]")
W = re.compile("a.b" re.S)
fmt(a b) = "%s: %d of 100%%" % (a b)
fmt1(a) = "<%s>" % a
fmt2(a b) = "%-4s|%3d|%03d" % (a b b)
mid(a)
  p = (a "a" 3)
  p[1:] + (p[0],)
at2(s i)
  m = T.match(s i)
  if m: return (m.end() m[2] m[1])
toks(s)
  i = 0
  r = []
  while i < len(s)
    m = T.match(s i)
    need m
    r.append(m[0])
    i = m.end()
  r
dot(s) = W.findall(s)
sgn(x)
  if x > 0
    "pos"
  elif x < 0
    "neg"
idx(xs v)
  for i x in enumerate(xs)
    if x == v: return i
runs(xs)
  r = []
  for x in xs
    if r and r[-1][0] == x
      r[-1] = (x r[-1][1] + 1)
    else
      r.append((x 1))
  r
stack(xs)
  st = [["" 1]]
  for x in xs
    st[-1][0] += x
    st[-1][1] += 1
  st[0][0] + str(st[0][1])
both_(a b)
  used = []
  for m in [a b]: used += m
  len(set(used)) == len(used)
? fmt("a" 7) == "a: 7 of 100%"
? fmt1("x") == "<x>"
? fmt2("ab" 7) == "ab  |  7|007"
? mid(1) == ("a" 3 1)
? at2("ab12Cd" 2) == (5 "C" "12")
? at2("ab" 0) == None
? toks("3A (B)") == ["3A" " " "(" "B" ")"]
? dot("a\nbacb") == ["a\nb" "acb"]
? [sgn(3) sgn(-1) sgn(0)] == ["pos" "neg" None]
? [idx([4 5] 5) idx([4 5] 6)] == [1 None]
? runs("aabccc") == [("a" 2) ("b" 1) ("c" 3)]
? stack(["a" "b"]) == "ab3"
? both_(["a" "b"] ["c"]) == True
? both_(["a" "b"] ["a"]) == False
