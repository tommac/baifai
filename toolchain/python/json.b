class m__JSONDecodeError(ValueError)
  pass
m__quoted(s, ascii)
  r = ['"']
  for c in s
    o = ord(c)
    if c in '"\\': r.append('\\' + c)
    elif o in {8: 1, 9: 1, 10: 1, 12: 1, 13: 1}: r.append('\\' + {8: 'b', 9: 't', 10: 'n', 12: 'f', 13: 'r'}[o])
    elif o < 32 or ascii and 126 < o < 65536: r.append('\\u' + '{:04x}'.format(o))
    elif ascii and o > 65535: r.append('\\u{:04x}\\u{:04x}'.format(55296 + (o - 65536 >> 10), 56320 + (o - 65536 & 1023)))
    else: r.append(c)
  ''.join(r) + '"'
m__number(o)
  if o != o: return 'NaN'
  if abs(o) == math.inf: return 'Infinity' if o > 0 else '-Infinity'
  repr(o)
m__dumps(obj, *, skipkeys=False, ensure_ascii=True, check_circular=True, allow_nan=True, cls=None, indent=None, separators=None, default=None, sort_keys=False)
  if cls is not None: raise TypeError("json.dumps with a class of its own isn't there yet")
  cs, ks = ((", " if indent is None else ","), ": ") if separators is None else separators
  if isinstance(obj, str): return m__quoted(obj, ensure_ascii)
  if indent is not None and not isinstance(indent, str): indent = ' ' * indent
  open = []
  def key(k)
    if isinstance(k, str): return m__quoted(k, ensure_ascii)
    if k is None or isinstance(k, (bool, int, float)): return '"' + go(k, '') + '"'
    raise TypeError('keys must be str, int, float, bool or None, not ' + type(k).__name__)
  def wrap(a, b, xs, pre)
    if not xs: return a + b
    if indent is None: return a + cs.join(xs) + b
    a + pre + indent + (cs + pre + indent).join(xs) + pre + b
  def go(o, pre)
    if o is None: return 'null'
    if o is True: return 'true'
    if o is False: return 'false'
    if isinstance(o, str): return m__quoted(o, ensure_ascii)
    if isinstance(o, int): return str(o)
    if isinstance(o, float)
      if not allow_nan and o - o != 0: raise ValueError('Out of range float values are not JSON compliant: ' + repr(o))
      return m__number(o)
    if len(open) > 100 and check_circular and any(o is x for x in open): raise ValueError('Circular reference detected')
    open.append(o)
    r = inner(o, pre, pre + (indent or ''))
    open.pop()
    r
  def inner(o, pre, next)
    if isinstance(o, dict)
      ks2 = sorted(o.items()) if sort_keys else list(o.items())
      if skipkeys: ks2 = [p for p in ks2 if p[0] is None or isinstance(p[0], (str, int, float, bool))]
      return wrap('{', '}', [key(k) + ks + go(v, next) for k, v in ks2], pre)
    if isinstance(o, (list, tuple)): return wrap('[', ']', [go(x, next) for x in o], pre)
    if default: return go(default(o), pre)
    raise TypeError('Object of type ' + type(o).__name__ + ' is not JSON serializable')
  go(obj, '\n')
m__loads(s, *, cls=None, object_hook=None, parse_float=None, parse_int=None, parse_constant=None, object_pairs_hook=None)
  if cls is not None: raise TypeError("json.loads with a class of its own isn't there yet")
  if isinstance(s, (bytes, bytearray)): s = s.decode()
  if not isinstance(s, str): raise TypeError('the JSON object must be str, bytes or bytearray, not ' + type(s).__name__)
  n = len(s)
  p = 0
  num = re.compile(r'(-?(?:0|[1-9]\d*))(\.\d+)?([eE][-+]?\d+)?')
  gap = re.compile(r'[ \t\n\r]*')
  bare = re.compile(r'[^"\\\x00-\x1f]*')
  def bad(m, q)
    l = s.count('\n', 0, q) + 1
    raise m__JSONDecodeError(m + ': line ' + str(l) + ' column ' + str(q - s.rfind('\n', 0, q)) + ' (char ' + str(q) + ')')
  def skip()
    nonlocal p
    p = gap.match(s, p).end()
    s[p] if p < n else ''
  def text()
    nonlocal p
    b = p
    p += 1
    r = []
    while True
      m = bare.match(s, p)
      r.append(m[0])
      p = m.end()
      if p >= n: bad('Unterminated string starting at', b)
      c = s[p]
      if c == '"': p += 1; return ''.join(r)
      if c != '\\': bad('Invalid control character at', p)
      e = s[p + 1:p + 2]
      if e == 'u'
        h = s[p + 2:p + 6]
        if not re.fullmatch(r'[0-9a-fA-F]{4}', h): bad('Invalid \\uXXXX escape', p + 1)
        o = int(h, 16)
        p += 6
        if 55296 <= o < 56320 and re.fullmatch(r'\\u[dD][c-fC-F][0-9a-fA-F]{2}', s[p:p + 6])
          o = 65536 + (o - 55296 << 10) + int(s[p + 2:p + 6], 16) - 56320
          p += 6
        r.append(chr(o))
      elif e and e in 'bfnrt"\\/'
        r.append({'b': chr(8), 'f': chr(12), 'n': '\n', 'r': '\r', 't': '\t'}.get(e, e))
        p += 2
      else: bad('Invalid \\escape', p)
  def val()
    nonlocal p
    c = skip()
    if c == '"': return text()
    if c == '['
      p += 1
      r = []
      if skip() == ']': p += 1; return r
      while True
        r.append(val())
        c = skip()
        p += 1
        if c == ']': return r
        if c != ',': bad("Expecting ',' delimiter", p - 1)
        if skip() == ']': bad('Illegal trailing comma before end of array', s.rfind(',', 0, p))
    if c == '{'
      p += 1
      r = {}; ps = []
      if skip() == '}': p += 1; return object_pairs_hook(ps) if object_pairs_hook else r if object_hook is None else object_hook(r)
      while True
        if skip() != '"': bad('Expecting property name enclosed in double quotes', p)
        k = text()
        if skip() != ':': bad("Expecting ':' delimiter", p)
        p += 1
        r[k] = val()
        ps.append((k, r[k]))
        c = skip()
        p += 1
        if c == '}'
          if object_pairs_hook: return object_pairs_hook(ps)
          return r if object_hook is None else object_hook(r)
        if c != ',': bad("Expecting ',' delimiter", p - 1)
        if skip() == '}': bad('Illegal trailing comma before end of object', s.rfind(',', 0, p))
    for w, v in [('null', None), ('true', True), ('false', False), ('NaN', math.nan), ('Infinity', math.inf), ('-Infinity', -math.inf)]
      if s.startswith(w, p): p += len(w); return parse_constant(w) if parse_constant and w[-1] in 'Ny' else v
    m = num.match(s, p)
    if not m: bad('Expecting value', p)
    p = m.end()
    (parse_float or float)(m[0]) if m[2] or m[3] else (parse_int or int)(m[0])
  v = val()
  skip()
  if p < n: bad('Extra data', p)
  v
