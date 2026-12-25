!b quotes
from collections import deque
import re
# don't stop at this
a(d) = f"{d['a']}'s {'-' if d['a'] < 0 else ''}|"
b(s) = s.replace('"' "'") + '"it\'s"' + 'x{s}'
c(s) = re.findall(r'"(\w+)\'?"' s)
d(s) = s.strip('\n') + "don't"
e(n)
  q = deque([n]); out = list()
  while q
    x = q.popleft()
    out.append(x)
    if x > 1: q.append(x - 1); q.appendleft(x - 2)
  out
f(xs)
  for x in xs: if x > 2: return x
  none
g(xs)
  n = 0
  for x in xs: for y in xs: if x < y: n += 1
  n
h(xs)
  best = none
  for x in xs
    m = x if x > 0 else none
    if m is none: continue
    if best is none or m > best[0]: best = (m x)
  best
? a({"a": -2}) == "-2's -|"
? b("a\"") == "a'\"it's\"xa\""
? c("\"ab\" \"c'\"") == ["ab" "c"]
? d("\na\n") == "adon't"
? e(3) == [3 1 2 0 1]
? f([1 3 4]) == 3
? f([1]) == none
? g([1 2 3]) == 3
? h([-1 2 5 3]) == (5 5)
? h([-1]) == none
