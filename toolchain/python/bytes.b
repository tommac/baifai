m__ways = {'utf_8': 'utf-8', 'utf8': 'utf-8', 'u8': 'utf-8', 'cp65001': 'utf-8', 'ascii': 'ascii', 'us_ascii': 'ascii', '646': 'ascii', 'latin_1': 'latin-1', 'latin1': 'latin-1', 'iso_8859_1': 'latin-1', 'iso8859_1': 'latin-1', 'l1': 'latin-1', 'utf_8_sig': 'utf-8-sig', 'utf_16': 'utf-16', 'utf16': 'utf-16', 'utf_16_le': 'utf-16-le', 'utf_16_be': 'utf-16-be', 'utf_32': 'utf-32', 'utf_32_le': 'utf-32-le', 'utf_32_be': 'utf-32-be', 'cp1252': 'cp1252', 'windows_1252': 'cp1252'}
m__cp = {128: 8364, 130: 8218, 131: 402, 132: 8222, 133: 8230, 134: 8224, 135: 8225, 136: 710, 137: 8240, 138: 352, 139: 8249, 140: 338, 142: 381, 145: 8216, 146: 8217, 147: 8220, 148: 8221, 149: 8226, 150: 8211, 151: 8212, 152: 732, 153: 8482, 154: 353, 155: 8250, 156: 339, 158: 382, 159: 376}
m__way(e)
  k = m__ways.get(e.lower().replace('-', '_').replace(' ', '_'))
  if k is None: raise LookupError('unknown encoding: ' + e)
  k
m__two(n, k, big)
  r = [n >> 8 * i & 255 for i in range(k)]
  r[::-1] if big else r
m__esc(c) = f'\\x{c:02x}' if c < 256 else f'\\u{c:04x}' if c < 65536 else f'\\U{c:08x}'
m__encode(s, enc, errors)
  w = m__way(enc); r = []
  if w[:4] == 'utf-' and w[4] != '8'
    big = w[-2:] == 'be'; k = 2 if w[4] == '1' else 4
    if w[-2:] not in ('le', 'be'): r = m__two(65279, k, False)
    for c in s
      n = ord(c)
      if k == 2 and n > 65535: r += m__two(55296 + (n - 65536 >> 10), 2, big) + m__two(56320 + (n - 65536 & 1023), 2, big)
      else: r += m__two(n, k, big)
    return bytes(r)
  if w == 'utf-8-sig': return b'\xef\xbb\xbf' + s.encode('utf-8')
  top = 128 if w == 'ascii' else 256; i = 0
  back = {v: k for k, v in m__cp.items()} if w == 'cp1252' else {}
  bad(c) = c not in back and (c >= top or w == 'cp1252' and 128 <= c < 160)
  while i < len(s)
    c = ord(s[i])
    if not bad(c)
      r.append(back.get(c, c)); i += 1
      continue
    if errors == 'strict'
      j = i + 1
      while w != 'cp1252' and j < len(s) and bad(ord(s[j])): j += 1
      why = 'character maps to <undefined>' if w == 'cp1252' else f'ordinal not in range({top})'
      n = 'charmap' if w == 'cp1252' else w
      if j == i + 1: raise UnicodeEncodeError(f"'{n}' codec can't encode character '{m__esc(c)}' in position {i}: {why}")
      raise UnicodeEncodeError(f"'{n}' codec can't encode characters in position {i}-{j - 1}: {why}")
    if errors == 'replace': r.append(63)
    elif errors == 'xmlcharrefreplace': r += [ord(x) for x in f'&#{c};']
    elif errors == 'backslashreplace': r += [ord(x) for x in m__esc(c)]
    elif errors != 'ignore': raise LookupError(f"unknown error handler name '{errors}'")
    i += 1
  bytes(r)
m__step(d, i)
  c = d[i]; n = len(d)
  if c < 128: return 1, c, ''
  if c < 194 or c > 244: return 1, -1, 'invalid start byte'
  k = 1 if c < 224 else 2 if c < 240 else 3
  lo = {224: 160, 240: 144}.get(c, 128); hi = {237: 159, 244: 143}.get(c, 191)
  v = c & (31 if k == 1 else 15 if k == 2 else 7)
  for j in range(1, k + 1)
    if i + j >= n: return j, -1, 'unexpected end of data'
    x = d[i + j]
    if not lo <= x <= hi: return j, -1, 'invalid continuation byte'
    v = v << 6 | x & 63; lo = 128; hi = 191
  k + 1, v, ''
m__fail(w, d, i, k, why)
  if k == 1: raise UnicodeDecodeError(f"'{w}' codec can't decode byte 0x{d[i]:02x} in position {i}: {why}")
  raise UnicodeDecodeError(f"'{w}' codec can't decode bytes in position {i}-{i + k - 1}: {why}")
m__decode(b, enc, errors)
  w = m__way(enc); d = list(b); r = []; i = 0
  if w[:4] == 'utf-' and w[4] != '8'
    k = 2 if w[4] == '1' else 4; big = w[-2:] == 'be'
    if w[-2:] not in ('le', 'be') and len(d) >= k
      h = m__one(d[:k], False)
      if h == 65279: d = d[k:]
      elif m__one(d[:k], True) == 65279: big = True; d = d[k:]
    if len(d) % k: m__fail(w + ('' if w[-2:] in ('le', 'be') else '-be' if big else '-le'), d, len(d) - len(d) % k, len(d) % k, 'truncated data')
    us = [m__one(d[j:j + k], big) for j in range(0, len(d), k)]
    while i < len(us)
      u = us[i]; i += 1
      if k == 2 and 55296 <= u < 56320 and i < len(us): u = 65536 + (u - 55296 << 10) + us[i] - 56320; i += 1
      r.append(chr(u))
    return ''.join(r)
  if w == 'utf-8-sig'
    if d[:3] == [239, 187, 191]: d = d[3:]
    w = 'utf-8'
  while i < len(d)
    if w == 'utf-8': k, c, why = m__step(d, i)
    elif w == 'cp1252'
      c = m__cp.get(d[i], d[i]); k = 1; why = 'character maps to <undefined>'
      if 128 <= c < 160: c = -1
    else: k = 1; c = d[i] if d[i] < 128 or w == 'latin-1' else -1; why = 'ordinal not in range(128)'
    if c >= 0: r.append(chr(c))
    elif errors == 'strict': m__fail('charmap' if w == 'cp1252' else w, d, i, k, why)
    elif errors == 'replace': r.append('\ufffd')
    elif errors == 'backslashreplace': r += [f'\\x{x:02x}' for x in d[i:i + k]]
    elif errors != 'ignore': raise LookupError(f"unknown error handler name '{errors}'")
    i += k
  ''.join(r)
m__one(d, big)
  n = 0
  for x in d if big else d[::-1]: n = n << 8 | x
  n
m__hex(b) = ''.join([f'{x:02x}' for x in b])
m__hexby(b, sep, k=1)
  if len(sep) != 1: raise ValueError('sep must be length 1.')
  if not isinstance(sep, (str, bytes)): raise TypeError('sep must be str or bytes.')
  sep = sep if isinstance(sep, str) else sep.decode('latin-1')
  if ord(sep) > 127: raise ValueError('sep must be ASCII.')
  xs = [f'{x:02x}' for x in b]; n = len(xs)
  if k == 0: return ''.join(xs)
  if k < 0: return sep.join(''.join(xs[i:i - k]) for i in range(0, n, -k))
  h = n % k
  sep.join(([''.join(xs[:h])] if h else []) + [''.join(xs[i:i + k]) for i in range(h, n, k)])
m__fromhex(t)
  r = []; i = 0; d = '0123456789abcdef'
  while i < len(t)
    if t[i].isspace(): i += 1; continue
    for j in (i, i + 1)
      if j >= len(t) or t[j].lower() not in d: raise ValueError(f'non-hexadecimal number found in fromhex() arg at position {j}')
    r.append(d.index(t[i].lower()) * 16 + d.index(t[i + 1].lower())); i += 2
  bytes(r)
m__translate(b, table, delete)
  if table is not None and len(table) != 256: raise ValueError('translation table must be 256 characters long')
  gone = set(delete)
  bytes(x if table is None else table[x] for x in b if x not in gone)
m__maketrans(a, b)
  if len(a) != len(b): raise ValueError('maketrans arguments must have same length')
  r = list(range(256))
  for x, y in zip(a, b): r[x] = y
  bytes(r)
m__order(o)
  if o not in ('big', 'little'): raise ValueError("byteorder must be either 'little' or 'big'")
  o == 'big'
m__from(b, order, signed)
  big = m__order(order); d = list(bytes(b)); n = len(d)
  if n == 0: return 0
  v = int(m__hex(d if big else d[::-1]), 16)
  v - (1 << 8 * n) if signed and d[0 if big else -1] > 127 else v
m__to(n, size, order, signed)
  big = m__order(order)
  if size < 0: raise ValueError('length argument must be non-negative')
  if n < 0 and not signed: raise OverflowError("can't convert negative int to unsigned")
  top = 1 << 8 * size
  if signed and size and not -(top >> 1) <= n < top >> 1 or n >= top or signed and not size and n not in (0, -1): raise OverflowError('int too big to convert')
  if n < 0: n += top
  h = f'{n:x}'.zfill(2 * size) if size else ''
  r = m__fromhex(h)
  r if big else r[::-1]
