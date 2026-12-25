!b dense5
from collections import defaultdict
A B = "ab" 3
C = D = 4
E, F = divmod(17, 5)
M = {}
for r in range(3)
  for g in [r r + 3]: M[g] = r * 2
M[9] = 7
N = 1
N += B
L = []
for x in [3 1 2]
  if x > 1: L.append(x)
if B > 2
  G = "big"
else
  G = "small"
look(k) = M.get(k -1)
rest() = (A B C D E F N L G)
count(xs)
  d = defaultdict(int)
  for x in xs: d[x] += 1
  d
group(ps)
  d = defaultdict(list)
  for k v in ps
    d[k].append(v)
  sorted(d.items())
deep(ps)
  d = defaultdict(lambda: defaultdict(int))
  for a b n in ps: d[a][b] += n
  [(a b n) for a m in sorted(d.items()) for b n in sorted(m.items())]
read(ps q)
  d = defaultdict(set)
  for a b in ps
    d[a].add(b)
    d[b].add(a)
  (sorted(d[q]) len(d[q]) q in d)
adj(es)
  g deg = defaultdict(list) Counter()
  for a b in es
    g[a].append(b)
    deg[b] += 1
  "{deg[2]} {deg[7]} {len(g[1])}"
lam(xs)
  d = defaultdict(lambda: [0 1])
  for x in xs: d[x][0] += x
  sorted(d.items())
word(s)
  c = Counter(s)
  c["a"] - c["z"]
low(xs) = min(xs + [inf])
turn(d) = ("" "R" "2R" "L")[d % 4]
V = ((-1 0) (0 1) (1 0) (0 -1))
step(p d)
  p[0] + V[d][0] p[1] + V[d][1]
votes(cs)
  left out = list(cs) []
  while True
    hist = [1] + [o[0] for o in reversed(out)]
    last = len(left) < 2
    out.append((len(left) sum(hist) "" if last else "x"))
    if last: return out
    left.remove(left[-1])
W = {"b": 1 "a": 2}
byv(xs) = sorted(xs key=W.get)
lows(xs) = sorted(xs key=str.lower)
at(xs ks) = list(map(xs.index ks))
allof(xs) = sorted(set().union(*xs))
less(a l) = sorted(set(a).difference(*l))
common(a l) = sorted(a.intersection(*l))
? byv(["a" "b"]) == ["b" "a"]
? lows(["B" "a"]) == ["a" "B"]
? at([5 6] [6 5]) == [1 0]
? allof([[1 2] [2 3]]) == [1 2 3]
? less([1 2 3] [{1} {3}]) == [2]
? common({1, 2, 3} [{1, 3} {3}]) == [3]
? look(4) == 2
? look(9) == 7
? look(8) == -1
? rest() == ("ab" 3 4 4 3 2 4 [3 2] "big")
? count([1 2 1]) == {1: 2 2: 1}
? group([("b" 1) ("a" 2) ("b" 3)]) == [("a" [2]) ("b" [1 3])]
? deep([("x" "y" 2) ("x" "y" 3) ("a" "b" 1)]) == [("a" "b" 1) ("x" "y" 5)]
? read([(1 2) (1 3)] 1) == ([2 3] 2 True)
? adj([(1 2) (3 2)]) == "2 0 1"
? lam([4 4]) == [(4 [8 1])]
? word("abca") == 2
? low([]) > 1000
? [turn(1) turn(6)] == ["R" "2R"]
? step((5 5) 3) == (5 4)
? votes([1 2]) == [(2 1 "x") (1 3 "")]
