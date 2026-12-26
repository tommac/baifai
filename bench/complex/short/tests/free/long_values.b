!b long_values
from collections import deque
from copy import deepcopy
line(n)
  q = deque([0])
  t = 0
  while q and t < n
    x = q.popleft()
    t += 1
    q += [x + 1 x + 2]
  (len(q) q[0] q[-1])
walk(n)
  s = list(range(n))
  t = 0
  for _ in range(n)
    a = s.pop()
    t += a
    s += [a]
    s.append(1)
    s.pop()
    del s[-1]
  (t s)
ends()
  a = list(range(100))
  a.pop()
  a.pop(0)
  del a[-1]
  del a[0]
  del a[1]
  c = deepcopy(a)
  a += [7 8]
  a += range(3)
  a.append(5)
  b = a[:]
  b.pop()
  b += b
  a[-1] = 6
  a[0] += 1
  (a[0] a[1] a[-1] len(a) len(b) b[97] b[98] [x for x in a if x > 95] 5 in a a.index(8) a.count(6) a[-3:] a[:2] len(c) c[-1] sum(a) == sum(list(a)) a == a[:] sorted(a)[:3])
shares(n)
  a = list(range(n))
  a.pop()
  b = a
  b.pop(0)
  b.append("x")
  c = a + [0]
  a.reverse()
  (a is b len(a) len(c) a[0] b[-1] c[0] str(b)[:12] max(c[:-2]))
each(n)
  t = "aä€" * n
  k = 0
  for i in range(len(t))
    if t[i] == "ä": k += 1
  (k len(t) t[-1] t[n * 3 - 2] t[1:4] t.find("€" 4))
words(t)
  w = re.compile(r"\w+|\s+")
  p = 0; r = []
  while p < len(t)
    m = w.match(t p)
    r.append(m[0])
    p = m.end()
  (len(r) r[0] r[-1] re.compile(r"^b").match(t 1) re.compile(r"(?<=a)b").match(t 1)[0])
? line(20000) == (20001 19 20)
? walk(20000) == (199990000 [])
? ends() == (3 4 6 101 200 0 1 [96 97] True 5 2 [1 2 6] [3 4] 95 97 True True [0 1 2])
? shares(100) == (True 99 100 "x" 1 1 "['x', 98, 97" 98)
? each(9000) == (9000 27000 "€" "ä" "ä€a" 5)
? words("ab cd " * 3000) == (12000 "ab" " " None "b")
