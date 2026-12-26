m__free = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.-~'
m__quote(s, safe='/')
  if not isinstance(s, str): raise TypeError('quote_from_bytes() expected bytes')
  ok = set(m__free + ''.join([c for c in safe if c < chr(128)]))
  ''.join([c if c in ok else ''.join([f'%{b:02X}' for b in c.encode()]) for c in s])
m__quote_plus(s, safe='') = m__quote(s, safe + ' ').replace(' ', '+') if ' ' in s else m__quote(s, safe)
m__decode(bs)
  r = ''; i = 0; n = len(bs)
  while i < n
    b = bs[i]
    k = 0 if b < 128 else 1 if 194 <= b <= 223 else 2 if 224 <= b <= 239 else 3 if 240 <= b <= 244 else -1
    if k < 0: r += chr(65533); i += 1; continue
    lo = 160 if b == 224 else 144 if b == 240 else 128; hi = 159 if b == 237 else 143 if b == 244 else 191
    v = b & (127 if k == 0 else 63 >> k); j = i + 1
    while j <= i + k and j < n and lo <= bs[j] <= hi: v = v << 6 | bs[j] & 63; j += 1; lo = 128; hi = 191
    r += chr(v) if j == i + k + 1 else chr(65533); i = j
  r
m__unquote(s) = re.sub(r'(?:%[0-9a-fA-F]{2})+', lambda m: m__decode([int(x, 16) for x in m[0].split('%')[1:]]), s)
m__unquote_plus(s) = m__unquote(s.replace('+', ' '))
m__urlencode(query, doseq=False, safe='', quote_via=None)
  q = quote_via or m__quote_plus; r = []
  for k, v in (query.items() if hasattr(query, 'items') else query)
    vs = v if doseq and isinstance(v, (list, tuple)) else [v]
    for x in vs: r.append(q(str(k), safe) + '=' + q(str(x), safe))
  '&'.join(r)
m__parse_qsl(qs, keep_blank_values=False, strict_parsing=False, separator='&')
  r = []
  for x in qs.split(separator)
    if not x and not strict_parsing: continue
    k, e, v = x.partition('=')
    if not e and strict_parsing: raise ValueError('bad query field: ' + repr(x))
    if v or keep_blank_values: r.append((m__unquote_plus(k), m__unquote_plus(v)))
  r
m__parse_qs(qs, keep_blank_values=False, strict_parsing=False, separator='&')
  r = {}
  for k, v in m__parse_qsl(qs, keep_blank_values, strict_parsing, separator): r.setdefault(k, []).append(v)
  r
m__host(n)
  h = n.rpartition('@')[2]
  if '[' in h: a, _, p = h.partition('[')[2].partition(']'); p = p.partition(':')[2]
  else: a, _, p = h.partition(':')
  (a, p)
m__port(n)
  p = m__host(n)[1]
  if not p: return None
  if not re.fullmatch('[0-9]+', p): raise ValueError('Port could not be cast to integer value as ' + repr(p))
  if int(p) > 65535: raise ValueError('Port out of range 0-65535')
  int(p)
m__user(n)
  if '@' not in n: return (None, None)
  u, c, p = n.rpartition('@')[0].partition(':')
  (u, p if c else None)
class m__SplitResult(NamedTuple)
  scheme: str
  netloc: str
  path: str
  query: str
  fragment: str
  @property
  def hostname(self): return m__host(self.netloc)[0].lower() or None
  @property
  def port(self): return m__port(self.netloc)
  @property
  def username(self): return m__user(self.netloc)[0]
  @property
  def password(self): return m__user(self.netloc)[1]
  def geturl(self): return m__urlunsplit(self)
class m__ParseResult(NamedTuple)
  scheme: str
  netloc: str
  path: str
  params: str
  query: str
  fragment: str
  @property
  def hostname(self): return m__host(self.netloc)[0].lower() or None
  @property
  def port(self): return m__port(self.netloc)
  @property
  def username(self): return m__user(self.netloc)[0]
  @property
  def password(self): return m__user(self.netloc)[1]
  def geturl(self): return m__urlunparse(self)
m__urlsplit(url, scheme='', allow_fragments=True)
  url = re.sub('[\t\r\n]', '', url.lstrip(''.join([chr(i) for i in range(33)]))); n = q = f = ''
  m = re.match('([a-zA-Z][a-zA-Z0-9+.-]*):', url)
  if m: scheme = m[1].lower(); url = url[m.end():]
  if url[:2] == '//'
    m = re.match('[^/?#]*', url[2:]); n = m[0]; url = url[2 + m.end():]
    if ('[' in n or ']' in n) and not re.fullmatch(r'(?:.*@)?\[[^\]]*\](?::.*)?', n): raise ValueError('Invalid IPv6 URL')
  if allow_fragments: url, _, f = url.partition('#')
  url, _, q = url.partition('?')
  m__SplitResult(scheme, n, url, q, f)
m__params = ('', 'ftp', 'hdl', 'prospero', 'http', 'imap', 'https', 'shttp', 'rtsp', 'rtsps', 'rtspu', 'sip', 'sips', 'mms', 'sftp', 'tel')
m__urlparse(url, scheme='', allow_fragments=True)
  s, n, p, q, f = m__urlsplit(url, scheme, allow_fragments); a = ''
  if s in m__params and ';' in p
    i = p.find(';', p.rfind('/') + 1)
    if i >= 0: a = p[i + 1:]; p = p[:i]
  m__ParseResult(s, n, p, a, q, f)
m__rel = ('', 'ftp', 'http', 'gopher', 'nntp', 'imap', 'wais', 'file', 'https', 'shttp', 'mms', 'prospero', 'rtsp', 'rtsps', 'rtspu', 'sftp', 'svn', 'svn+ssh', 'ws', 'wss')
m__host_in = m__rel[1:] + ('telnet', 'snews', 'rsync', 'nfs', 'git', 'git+ssh', 'itms-services')
m__urlunsplit(parts)
  s, n, p, q, f = parts
  if n
    if p and p[:1] != '/': p = '/' + p
    p = '//' + n + p
  elif p[:2] == '//': p = '//' + p
  elif s in m__host_in and p[:1] in ('', '/'): p = '//' + p
  if s: p = s + ':' + p
  if q: p += '?' + q
  if f: p += '#' + f
  p
m__urlunparse(parts)
  s, n, p, a, q, f = parts
  m__urlunsplit((s, n, p + ';' + a if a else p, q, f))
class m__DefragResult(NamedTuple)
  url: str
  fragment: str
  geturl(self) = self.url + '#' + self.fragment if self.fragment else self.url
m__urldefrag(url)
  s, n, p, a, q, f = m__urlparse(url)
  m__DefragResult(m__urlunparse((s, n, p, a, q, '')), f)
m__urljoin(base, url, allow_fragments=True)
  if not base: return url
  if not url: return base
  bs, bn, bp, ba, bq, bf = m__urlparse(base, '', allow_fragments)
  s, n, p, a, q, f = m__urlparse(url, bs, allow_fragments)
  if s != bs or s not in m__rel: return url
  if n: return m__urlunparse((s, n, p, a, q, f))
  if not p and not a: return m__urlunparse((s, bn, bp, ba, q or bq, f))
  xs = bp.split('/')
  if xs[-1] != '': xs.pop()
  if p[:1] == '/': ys = p.split('/')
  else
    ys = xs + p.split('/')
    ys[1:-1] = [y for y in ys[1:-1] if y]
  r = []
  for y in ys
    if y == '..'
      if r: r.pop()
    elif y != '.': r.append(y)
  if ys[-1] in ('.', '..'): r.append('')
  m__urlunparse((s, bn, '/'.join(r) or '/', a, q, f))
