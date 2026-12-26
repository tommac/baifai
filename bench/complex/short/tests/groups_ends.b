!b groups_ends
q1()
  atom(t o)
    w = t.pop()
    if w == "("
      chain(t o 0)
      t.pop()
    else
      o.append(w)
  chain(t o l)
    if l < 2
      chain(t o l + 1)
      while t[-1] in ["+-" "*/%"][l]
        w = t.pop()
        chain(t o l + 1)
        o.append(w)
    else
      atom(t o)
  t = [";" "b" "+" ")" "a" "("]
  o = []
  chain(t o 0)
  o t
q2()
  atom(t o)
    w = t.pop()
    if w == "("
      o.append("p")
    else
      o.append(w)
  t = ["a" "b"]
  o = []
  atom(t o)
  t o
q3()
  step(a d)
    return (a + d 0) if a + d < 4 else None
  m = {0: 0}
  q = [0]
  for p in q
    for d in range(1 3)
      n = step(p d)
      if n and n[0] not in m
        m[n[0]] = m[p] + 1
        q.append(n[0])
  p = 3
  w = []
  while p != 0
    for d in [2 1]
      n = step(p -d)
      if n and m.get(n[0]) == m[p] - 1
        break
    w.append(d)
    p = n[0]
  w m
q6()
  m = re.match(r"(a)?(b*)" "c")
  m.group(1) is None m[2] is None m[1] == "" m[1] == None [x is None for x in m.groups()]
q7()
  m = re.match(r"(\d+)(x\d+)?" "12")
  n = m[2]
  n[1:] if n is not None else "one"
q8()
  m = re.match(r"(\d+)(?:x(\d+))?" "12")
  a b = m.groups()
  int(a) * int(b or 1) "none" if b is None else b
q10()
  num(s p)
    m = re.compile(r"\s*(?:(\d+)|(\w+))").match(s p)
    if m is None
      return None p
    if m.group(1) is not None
      return int(m.group(1)) * 2 m.end()
    return len(m.group(2)) m.end()
  num("12 abc" 0) num("12 abc" 2) num("!" 0)
q11()
  r = []
  for k v in [m.groups() for m in re.finditer(r"(\w+)(?:=(\w+))?" "a=1 b c=2")]
    r.append(k if v is None else k + v)
  r
q12()
  re.sub(r"(a)|(b)" lambda m: "x" if m[1] is None else "y" "abc")
q14()
  split(line)
    m = re.fullmatch(r"(\w+)(?: (\d+))?(?: (\w+))?" line)
    if not m
      return None
    cmd n who = m.groups()
    n = int(n) if n is not None else 1
    return cmd n who
  split("go 3 bob") split("go") split("?") split("go x")
q15()
  nxt(t)
    return t.pop()
  nx2(t k)
    if k
      return t.pop(0)
    return t.pop()
  t = [1 2 3 4]
  nxt(t) nx2(t 1) nx2(t 0) t
q16()
  drop(d k)
    return d.pop(k)
  drop2(d k)
    return d.pop(k 0)
  d = {"a": 1 "b": 2}
  drop(d "a") drop2(d "x") d
q17()
  t = ["b" "a"]
  nx()
    return t.pop()
  r = nx() + nx()
  r t
q18()
  t = ["b" "a"]
  nx()
    if len(t) > 1
      return t.pop()
    else
      return t.pop(0)
  r = []
  while t
    r.append(nx())
  r t
u1()
  text = "a(b)c"
  i = 0
  seq(depth)
    nonlocal i
    out = []
    while True
      if i >= len(text) or text[i] == ")"
        return out
      c = text[i]
      i += 1
      if c == "("
        g = seq(depth + 1)
        i += 1
      else
        g = [c]
      out += g * 2
  seq(0) i
u2()
  first(s)
    i = 0
    while True
      if s[i] == "x"
        return [i]
      i += 1
  first("abx") + [7]
u3()
  o = []
  for m in re.finditer(r"(\d+)|([a-z])| +" "12a b")
    n w = m.groups()
    if n is not None and n in "0123": o.append(n)
    elif w is not None and w in "abc" and len(w) == 1: o.append(w)
    elif w is None or w in "xyz": o.append("-")
  o
u4()
  r = []
  for s in ["a" "b" "q"]
    m = re.match(r"(a)|(b)" s)
    if m is None or m[1] is None or m[1] == "z": r.append("no")
    elif m[1] is not None and m[1] in "abc" and len(m[1]) == 1: r.append("yes" + m[1])
  r
u5()
  o = [(a if n == "" else a + "#" + n) for a n in re.findall(r"([a-z]+)([0-9]+)?" "ab12c")]
  m = re.fullmatch(r"([0-9]{4})(-[0-9]{2})?" "2024")
  o m[1] int((m[2] or "-0")[1:])
u6()
  d = {"a": None "b": 3}
  f(k)
    v = d.get(k)
    return v is not None and v + 1 > 3 v is None or v + 1 < 3
  f("a") f("b") f("c")
x1()
  d = {"a": None "b": 3}
  [d.get(k) is None for k in "abc"] [d.get(k) or 7 for k in "abc"] ["y" if d.get(k) else "n" for k in "abc"]
x3()
  h(xs)
    return next((x for x in xs if x != 3) None) is None
  h([3 None 4]) h([3 5 None])
x4()
  d = {"a": None "b": "q"}
  d.get("a") d.get("b") d.get("z") str(d.get("a")) "{d.get('b')}"
x5()
  seen = {}
  f(k)
    if k in seen: return seen[k]
    seen[k] = None if k < 2 else k * 2
    return seen[k]
  f(1) f(3) f(1) seen.get(1) seen.get(3) seen.get(4)
x6()
  d = {"a": [None 2]}
  p = d.get("a")
  q = d["a"][0]
  p[1] q is None d.get("b") is None
? str(q1()) == "(['a', 'b', '+'], [';'])"
? str(q2()) == "(['a'], ['b'])"
? str(q3()) == f"([2, 1], {{0: 0, 1: 1, 2: 1, 3: 2}})"
? str(q6()) == "(True, False, False, True, [True, False])"
? str(q7()) == "one"
? str(q8()) == "(12, 'none')"
? str(q10()) == "((24, 2), (3, 6), (None, 0))"
? str(q11()) == "['a1', 'b', 'c2']"
? str(q12()) == "yxc"
? str(q14()) == "(('go', 3, 'bob'), ('go', 1, None), None, ('go', 1, 'x'))"
? str(q15()) == "(4, 1, 3, [2])"
? str(q16()) == f"(1, 0, {{'b': 2}})"
? str(q17()) == "('ab', [])"
? str(q18()) == "(['a', 'b'], [])"
? str(u1()) == "(['a', 'a', 'b', 'b', 'b', 'b', 'c', 'c'], 5)"
? str(u2()) == "[2, 7]"
? str(u3()) == "['12', 'a', '-', 'b']"
? str(u4()) == "['yesa', 'no', 'no']"
? str(u5()) == "(['ab#12', 'c'], '2024', 0)"
? str(u6()) == "((False, True), (True, False), (False, True))"
? str(x1()) == "([True, False, True], [7, 3, 7], ['n', 'y', 'n'])"
? str(x3()) == "(True, False)"
? str(x4()) == "(None, 'q', None, 'None', 'q')"
? str(x5()) == "(None, 6, None, None, 6, None)"
? str(x6()) == "(2, True, True)"
