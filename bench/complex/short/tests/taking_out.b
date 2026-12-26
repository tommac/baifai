!b taking_out
# pop and setdefault in the middle of an expression: every result below is what the same function gives in Python
aug(xs)
  st = xs; out = []
  while st: out += st.pop()
  out
until(xs)
  st = xs; out = []
  while st and st[-1] != 0: out += st.pop()
  (out st)
two(xs)
  st = xs
  (b a) = (st.pop() st.pop())
  a - b
minus(xs)
  st = xs
  x = st.pop() - st.pop() * 10
  (x st)
old(xs)
  st = xs
  x = st[-1] * 100 + st.pop() + len(st)
  (x st)
short_circuit(xs p)
  st = xs
  r = len(st) == 0 or st.pop() != p
  (r st)
both(xs)
  st = xs
  r = len(st) > 1 and st.pop() == st.pop()
  (r st)
branch(xs c)
  st = xs
  x = st.pop() if c else st.pop(0)
  (x st)
matched(s)
  st = []; pair = {")": "(" "]": "["}
  for c in s
    if c in "([": st += [c]
    elif not st or st.pop() != pair[c]: return false
  not st
rpn(s)
  st = []
  for t in s.split()
    if t.isdigit(): st.append(int(t))
    else
      (b a) = (st.pop() st.pop())
      st.append(a + b if t == "+" else a - b if t == "-" else a * b)
  need len(st) == 1 "left over"
  st.pop()
order(g a)
  todo = [a]; seen = [a]
  while todo
    for y in g[todo.pop(0)]
      if y not in seen: seen += y; todo += y
  seen
drain(xs)
  st = xs; n = 0
  while st and st.pop() > 0: n += 1
  (n st)
drain_all(xs)
  st = xs; n = 0
  while len(st) > 0
    if st.pop() == 7: break
    n += 1
  (n st)
put(xs)
  st = xs; m = {}
  m[st.pop()] = st.pop()
  (m st)
into(xs)
  st = xs; r = [0 0 0]
  r[st.pop()] += st.pop()
  (r st)
as_arg(xs)
  st = xs
  r = max(st.pop() st.pop(0))
  (r st)
moved(xs)
  a = xs; b = []
  while a: b.append(a.pop())
  b.extend([b.pop(0) b.pop(0)])
  (a b)
last(xs) = xs.pop()
plus(xs) = xs.pop() + 1
word(s) = s.split("/").pop()
said(xs)
  st = xs
  "{st.pop()}-{st.pop()}"
needed(xs)
  st = xs
  need st.pop() > 0 "not above"
  st
key(m k)
  t = m
  x = t.pop(k 0) + t.pop("z" 5)
  (x t)
nested(m k)
  t = m
  x = t[k].pop() * 2
  (x t)
default(xs)
  m = {}
  for x in xs: m.setdefault(x % 2 [7]).append(x)
  m
default_deep(es)
  g = {}
  for (a b w) in es
    g.setdefault(a {})[b] = w
    g.setdefault(b {})[a] = w
  g
default_value(xs)
  m = {}; r = []
  for x in xs: r += m.setdefault(x len(m))
  (r m)
default_twice(xs)
  m = {}
  for (a b c) in xs: m.setdefault(a {}).setdefault(b []).append(c)
  m
value(xs)
  st = xs
  x = if st.pop() > 2: "big"
  else: "small {st.pop()}"
  (x st)
? aug([1 2]) == [2 1]
? aug([5 5]) == [5 5]
? aug([3 1 2]) == [2 1 3]
? aug([0 1 2]) == [2 1 0]
? aug([7 2 0 1]) == [1 0 2 7]
? aug([2 7 1]) == [1 7 2]
? until([1 2]) == ([2 1] [])
? until([5 5]) == ([5 5] [])
? until([3 1 2]) == ([2 1 3] [])
? until([0 1 2]) == ([2 1] [0])
? until([7 2 0 1]) == ([1] [7 2 0])
? until([2 7 1]) == ([1 7 2] [])
? two([1 2]) == -1
? two([5 5]) == 0
? two([3 1 2]) == -1
? two([0 1 2]) == -1
? two([7 2 0 1]) == -1
? two([2 7 1]) == 6
? minus([1 2]) == (-8 [])
? minus([5 5]) == (-45 [])
? minus([3 1 2]) == (-8 [3])
? minus([0 1 2]) == (-8 [0])
? minus([7 2 0 1]) == (1 [7 2])
? minus([2 7 1]) == (-69 [2])
? old([1 2]) == (203 [1])
? old([5 5]) == (506 [5])
? old([3 1 2]) == (204 [3 1])
? old([0 1 2]) == (204 [0 1])
? old([7 2 0 1]) == (104 [7 2 0])
? old([2 7 1]) == (103 [2 7])
? both([1 2]) == (false [])
? both([5 5]) == (true [])
? both([3 1 2]) == (false [3])
? both([0 1 2]) == (false [0])
? both([7 2 0 1]) == (false [7 2])
? both([2 7 1]) == (false [2])
? drain([1 2]) == (2 [])
? drain([5 5]) == (2 [])
? drain([3 1 2]) == (3 [])
? drain([0 1 2]) == (2 [])
? drain([7 2 0 1]) == (1 [7 2])
? drain([2 7 1]) == (3 [])
? drain_all([1 2]) == (2 [])
? drain_all([5 5]) == (2 [])
? drain_all([3 1 2]) == (3 [])
? drain_all([0 1 2]) == (3 [])
? drain_all([7 2 0 1]) == (3 [])
? drain_all([2 7 1]) == (1 [2])
? put([1 2]) == ({1: 2} [])
? put([5 5]) == ({5: 5} [])
? put([3 1 2]) == ({1: 2} [3])
? put([0 1 2]) == ({1: 2} [0])
? put([7 2 0 1]) == ({0: 1} [7 2])
? put([2 7 1]) == ({7: 1} [2])
? into([1 2]) == ([0 0 1] [])
? into([5 5]) fails
? into([3 1 2]) == ([0 0 1] [3])
? into([0 1 2]) == ([0 0 1] [0])
? into([7 2 0 1]) == ([0 0 0] [7 2])
? into([2 7 1]) == ([0 7 0] [2])
? as_arg([1 2]) == (2 [])
? as_arg([5 5]) == (5 [])
? as_arg([3 1 2]) == (3 [1])
? as_arg([0 1 2]) == (2 [1])
? as_arg([7 2 0 1]) == (7 [2 0])
? as_arg([2 7 1]) == (2 [7])
? moved([1 2]) == ([] [2 1])
? moved([5 5]) == ([] [5 5])
? moved([3 1 2]) == ([] [3 2 1])
? moved([0 1 2]) == ([] [0 2 1])
? moved([7 2 0 1]) == ([] [2 7 1 0])
? moved([2 7 1]) == ([] [2 1 7])
? last([1 2]) == 2
? last([5 5]) == 5
? last([3 1 2]) == 2
? last([0 1 2]) == 2
? last([7 2 0 1]) == 1
? last([2 7 1]) == 1
? plus([1 2]) == 3
? plus([5 5]) == 6
? plus([3 1 2]) == 3
? plus([0 1 2]) == 3
? plus([7 2 0 1]) == 2
? plus([2 7 1]) == 2
? said([1 2]) == "2-1"
? said([5 5]) == "5-5"
? said([3 1 2]) == "2-1"
? said([0 1 2]) == "2-1"
? said([7 2 0 1]) == "1-0"
? said([2 7 1]) == "1-7"
? needed([1 2]) == [1]
? needed([5 5]) == [5]
? needed([3 1 2]) == [3 1]
? needed([0 1 2]) == [0 1]
? needed([7 2 0 1]) == [7 2 0]
? needed([2 7 1]) == [2 7]
? value([1 2]) == ("small 1" [])
? value([5 5]) == ("big" [5])
? value([3 1 2]) == ("small 1" [3])
? value([0 1 2]) == ("small 1" [0])
? value([7 2 0 1]) == ("small 0" [7 2])
? value([2 7 1]) == ("small 7" [2])
? short_circuit([] 1) == (true [])
? short_circuit([1 2] 2) == (false [1])
? short_circuit([1 2] 1) == (true [1])
? branch([1 2 3] true) == (3 [1 2])
? branch([1 2 3] false) == (1 [2 3])
? matched("([])") == true
? matched("([)]") == false
? matched("(") == false
? matched(")") == false
? matched("") == true
? rpn("1 2 + 3 *") == 9
? rpn("9 4 -") == 5
? rpn("7") == 7
? rpn("1 2") fails
? order({1: [2 3] 2: [4] 3: [4] 4: [1]} 1) == [1 2 3 4]
? word("a/b/c") == "c"
? word("x") == "x"
? key({"a": 1 "z": 2} "a") == (3 {})
? key({"b": 1} "a") == (5 {"b": 1})
? nested({"a": [1 2] "b": [3]} "a") == (4 {"a": [1] "b": [3]})
? default([1 2 3]) == {1: [7 1 3] 0: [7 2]}
? default_deep([("a" "b" 1) ("b" "c" 2)]) == {"a": {"b": 1} "b": {"a": 1 "c": 2} "c": {"b": 2}}
? default_value([5 6 5 7]) == ([0 1 0 2] {5: 0 6: 1 7: 2})
? default_twice([("a" "x" 1) ("a" "x" 2) ("b" "y" 3)]) == {"a": {"x": [1 2]} "b": {"y": [3]}}
