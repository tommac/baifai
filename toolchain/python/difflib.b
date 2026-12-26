m__Match = namedtuple('Match', 'a b size')
m__share(m, n) = 2.0 * m / n if n else 1.0
class m__SequenceMatcher
  __init__(self, isjunk=None, a='', b='', autojunk=True)
    self.isjunk = isjunk; self.autojunk = autojunk
    self.set_seqs(a, b)
  set_seqs(self, a, b)
    self.set_seq1(a)
    self.set_seq2(b)
  set_seq1(self, a): self.a = a; self.matching_blocks = self.opcodes = None
  set_seq2(self, b)
    self.b = b; self.matching_blocks = self.opcodes = self.fullbcount = None
    p = {}
    for i, x in enumerate(b): p.setdefault(x, []).append(i)
    self.bjunk = {x for x in p if self.isjunk(x)} if self.isjunk else set()
    for x in self.bjunk: del p[x]
    n = len(b)
    self.bpopular = {x for x, js in p.items() if len(js) > n // 100 + 1} if self.autojunk and n >= 200 else set()
    for x in self.bpopular: del p[x]
    self.b2j = p
  find_longest_match(self, alo=0, ahi=None, blo=0, bhi=None)
    a = self.a; b = self.b; junk = self.bjunk
    if ahi is None: ahi = len(a)
    if bhi is None: bhi = len(b)
    i, j, n = alo, blo, 0
    old = {}
    for p in range(alo, ahi)
      new = {}
      for q in self.b2j.get(a[p], [])
        if q < blo: continue
        if q >= bhi: break
        k = new[q] = old.get(q - 1, 0) + 1
        if k > n: i, j, n = p - k + 1, q - k + 1, k
      old = new
    for t in (False, True)
      while i > alo and j > blo and (b[j - 1] in junk) == t and a[i - 1] == b[j - 1]: i -= 1; j -= 1; n += 1
      while i + n < ahi and j + n < bhi and (b[j + n] in junk) == t and a[i + n] == b[j + n]: n += 1
    m__Match(i, j, n)
  get_matching_blocks(self)
    if self.matching_blocks is not None: return self.matching_blocks
    la = len(self.a); lb = len(self.b)
    todo = [(0, la, 0, lb)]; found = []
    while todo
      alo, ahi, blo, bhi = todo.pop()
      i, j, k = self.find_longest_match(alo, ahi, blo, bhi)
      if k
        found.append((i, j, k))
        if alo < i and blo < j: todo.append((alo, i, blo, j))
        if i + k < ahi and j + k < bhi: todo.append((i + k, ahi, j + k, bhi))
    out = []; a = b = n = 0
    for i, j, k in sorted(found)
      if a + n == i and b + n == j: n += k
      else
        if n: out.append(m__Match(a, b, n))
        a, b, n = i, j, k
    if n: out.append(m__Match(a, b, n))
    self.matching_blocks = out + [m__Match(la, lb, 0)]
    self.matching_blocks
  get_opcodes(self)
    if self.opcodes is not None: return self.opcodes
    i = j = 0; out = []
    for a, b, n in self.get_matching_blocks()
      if i < a or j < b: out.append(('replace' if i < a and j < b else 'delete' if i < a else 'insert', i, a, j, b))
      i, j = a + n, b + n
      if n: out.append(('equal', a, i, b, j))
    self.opcodes = out
    out
  get_grouped_opcodes(self, n=3)
    cs = list(self.get_opcodes()) or [('equal', 0, 1, 0, 1)]
    if cs[0][0] == 'equal': t, a, b, c, d = cs[0]; cs[0] = (t, max(a, b - n), b, max(c, d - n), d)
    if cs[-1][0] == 'equal': t, a, b, c, d = cs[-1]; cs[-1] = (t, a, min(b, a + n), c, min(d, c + n))
    g = []; out = []
    for t, a, b, c, d in cs
      if t == 'equal' and b - a > n + n
        g.append((t, a, min(b, a + n), c, min(d, c + n)))
        out.append(g)
        g = []; a = max(a, b - n); c = max(c, d - n)
      g.append((t, a, b, c, d))
    if g and not (len(g) == 1 and g[0][0] == 'equal'): out.append(g)
    out
  ratio(self) = m__share(sum(m[2] for m in self.get_matching_blocks()), len(self.a) + len(self.b))
  quick_ratio(self)
    if self.fullbcount is None: self.fullbcount = Counter(self.b)
    n = 0
    for x, k in Counter(self.a).items(): n += min(k, self.fullbcount[x])
    m__share(n, len(self.a) + len(self.b))
  real_quick_ratio(self) = m__share(min(len(self.a), len(self.b)), len(self.a) + len(self.b))
m__get_close_matches(word, possibilities, n=3, cutoff=0.6)
  if not n > 0: raise ValueError(f'n must be > 0: {n!r}')
  if not 0.0 <= cutoff <= 1.0: raise ValueError(f'cutoff must be in [0.0, 1.0]: {cutoff!r}')
  s = m__SequenceMatcher()
  s.set_seq2(word)
  out = []
  for x in possibilities
    s.set_seq1(x)
    if s.real_quick_ratio() >= cutoff and s.quick_ratio() >= cutoff and s.ratio() >= cutoff: out.append((s.ratio(), x))
  [x for r, x in sorted(out, reverse=True)[:n]]
m__span(a, b)
  if b - a == 1: return str(a + 1)
  f'{a + 1 if b > a else a},{b - a}'
m__unified_diff(a, b, fromfile='', tofile='', fromfiledate='', tofiledate='', n=3, lineterm='\n')
  out = []
  for g in m__SequenceMatcher(None, a, b).get_grouped_opcodes(n)
    if not out: out += ['--- ' + fromfile + ('\t' + fromfiledate if fromfiledate else '') + lineterm, '+++ ' + tofile + ('\t' + tofiledate if tofiledate else '') + lineterm]
    out.append(f'@@ -{m__span(g[0][1], g[-1][2])} +{m__span(g[0][3], g[-1][4])} @@{lineterm}')
    for t, i, j, k, l in g
      if t == 'equal': out += [' ' + x for x in a[i:j]]
      else: out += ['-' + x for x in a[i:j]] + ['+' + x for x in b[k:l]]
  iter(out)
