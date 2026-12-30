!b early_ends
rec P name alt n
clock(m) "{m // 60:02}:{m % 60:02}"
cut_at(s)
  m = re.search(r"\d+" s)
  if m: return (s[:m.start()] m[0] s[m.end():] m.span() m.groups())
  (s "" "" (0 0) ())
spots(s) = [(m[0] m.start()) for m in re.finditer(r"[a-z]é?" s)]
told(xs)
  for x in xs
    if x < 0
      say "stop"
      return
    say "{x}"
  say "end"
given(xs)
  if not xs: return
  for x in xs
    if x < 0: return
    emit x * 2
pick(p) = p.alt or p.name or "-"
pick2(p) = p.name or p.alt or "-"
some(n) = P("" none n) if n < 1 else P("a" "b" n)
has(d k) = "yes" if d.get(k) else "no"
order(ps) = sort(ps -ps[it] it)
dbl(d) = dict(d it d[it] * 2)
kind(n)
  match
    n < 0: "minus"
    n == 0: "zero"
    else: "plus"
row(n) = "*" * n if n else "none"
row2(n) = n * "ab"
? clock(125) == "02:05"
? cut_at("aé12b") == ("aé" "12" "b" (2 4) ())
? spots("aéb-c") == [("aé" 0) ("b" 2) ("c" 4)]
? told([1 2]) == "1\n2\nend"
? told([1 -2 3]) == "1\nstop"
? given([1 2 -1 3]) == [2 4]
? given([]) == []
? [pick(some(0)) pick(some(1)) pick2(some(0)) pick2(some(1))] == ["-" "b" "-" "a"]
? [has({"a": 0} "a") has({"a": 1} "a") has({"a": 1} "b")] == ["no" "yes" "no"]
? order({"a": 1 "b": 3 "c": 3}) == ["b" "c" "a"]
? dbl({"a": 1 "b": 3}) == {"a": 2 "b": 6}
? [kind(-1) kind(0) kind(4)] == ["minus" "zero" "plus"]
? [row(3) row(0) row2(2)] == ["***" "none" "abab"]
