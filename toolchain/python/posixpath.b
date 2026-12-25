m__sep = '/'; m__curdir = '.'; m__pardir = '..'
m__isabs(p) = p.startswith('/')
m__join(a, *ps)
  for p in ps
    a = p if p.startswith('/') else a + p if not a or a.endswith('/') else a + '/' + p
  a
m__split(p)
  i = p.rfind('/') + 1
  h = p[:i]
  if h.strip('/'): h = h.rstrip('/')
  (h, p[i:])
m__basename(p) = p[p.rfind('/') + 1:]
m__dirname(p) = m__split(p)[0]
m__splitext(p)
  b = m__basename(p)
  i = b.rfind('.')
  if i < 0 or not b[:i].strip('.'): return (p, '')
  k = len(p) - len(b) + i
  (p[:k], p[k:])
m__normpath(p)
  if not p: return '.'
  root = '//' if p.startswith('//') and not p.startswith('///') else '/' if p.startswith('/') else ''
  r = []
  for x in p.split('/')
    if x in ('', '.'): continue
    if x != '..' or not root and not r or r and r[-1] == '..': r.append(x)
    elif r: r.pop()
  root + '/'.join(r) or '.'
m__commonprefix(ps)
  if not ps: return ''
  a = min(ps); b = max(ps)
  for i, x in enumerate(a)
    if x != b[i]: return a[:i]
  a
m__commonpath(ps)
  ps = list(ps)
  if not ps: raise ValueError('commonpath() arg is an empty sequence')
  if len({p.startswith('/') for p in ps}) > 1: raise ValueError("Can't mix absolute and relative paths")
  ('/' if ps[0].startswith('/') else '') + '/'.join(m__commonprefix([[x for x in p.split('/') if x and x != '.'] for p in ps]))
m__relpath(p, start=None)
  if not p: raise ValueError('no path specified')
  if start is None: start = '.'
  if m__isabs(p) != m__isabs(start): raise ValueError('there is no working directory here: give two absolute paths or two relative ones')
  a = [x for x in m__normpath(start).split('/') if x and x != '.']; b = [x for x in m__normpath(p).split('/') if x and x != '.']
  i = len(m__commonprefix([a, b]))
  '/'.join(['..'] * (len(a) - i) + b[i:]) or '.'
