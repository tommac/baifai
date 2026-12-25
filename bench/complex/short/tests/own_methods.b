!b own_methods
rec Line name qty
pop(h)
  need h "empty"
  (h[0] h[1:])
add(h x) = h + [x]
get(d k) = d.get(k 0) + 1
remove(xs x) = keep(xs it != x)
join(a b) = a + ", ".join(b)
run(xs)
  s = set(); s.add(1); s.add(2)
  a = pop(xs)
  ys = a.1
  ys.pop()
  z = ys.pop()
  q = {"a": 1}
  (a.0 z remove(ys 4) get(q "a") len(s) add(ys 9))
tell(p) = "{p.name}: {p.qty}"
lines(s) = [Line(w i) for i, w in enumerate(s.split())]
all_of(s) = join("all: " map(lines(s) tell(it)))
kind(n)
  match n
    0: "none"
    x if x < 0: "minus {x}"
    1 2 if n != 2: "one"
    x: "many {x}"
word(w seen)
  emit match w
    x if x in seen: "{x} again"
    x if len(x) > 3 and not odd(x): "{x} is long"
    else: "ok"
odd(x) = len(x) % 2 == 1
ci(s) = re.findall(r"(?i)[a-c]+|(?:apt) \d" s)
quoted(d) = "{d.get(\"-\" 0):>3}{", ".join(d)}"
last(xs) = max(xs len(it))
expr(t i)
  p = atom(t i)
  while p.1 < len(t) and t[p.1] == "+"
    q = atom(t p.1 + 1)
    p = (p.0 + q.0 q.1)
  p
atom(t i)
  if t[i] == "("
    p = expr(t i + 1)
    return (p.0 p.1 + 1)
  (int(t[i]) i + 1)
shown(form name) = name == "" or form.get(name "") != "" and shown(form form.get(name ""))
? run([1 2 3 4 5]) == (1 4 [2 3] 2 2 [2 3 9])
? all_of("a b") == "all: a: 0, b: 1"
? [kind(0) kind(-4) kind(1) kind(2)] == ["none" "minus -4" "one" "many 2"]
? word("abcd" {"x"}) == ["abcd is long"]
? word("abcde" {"abcde"}) == ["abcde again"]
? word("abcde" {"x"}) == ["ok"]
? ci("xABcaZ APT 7 apt 8") == ["ABca" "A" "a"]
? ci("APT 7") == ["A"]
? quoted({"-": 4 "b": 5}) == "  4-, b"
? last(["a" "bcd"]) == 3
? expr("(1+2)+4" 0) == (7 7)
? shown({"a": ""} "a") == false
? shown({"a": "b" "b": "a"} "") == true
