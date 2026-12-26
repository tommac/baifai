m__primes(n)
  r = []; k = 2
  while len(r) < n
    if all(k % p for p in r): r.append(k)
    k += 1
  r
m__frac(p, k, w)
  r = 0
  for b in range(w + 2, -1, -1)
    if (r | 1 << b) ** k <= p << w * k: r |= 1 << b
  r & (1 << w) - 1
m__bytes(n, s, big)
  r = [n >> 8 * i & 255 for i in range(s)]
  r[::-1] if big else r
m__K = {}
m__keys(w, n)
  if w not in m__K: m__K[w] = [m__frac(p, 3, w) for p in m__primes(n)]
  m__K[w]
m__pad(d, block, big)
  n = len(d); s = block // 8
  d = d + [128] + [0] * ((block - s - 1 - n) % block)
  d + m__bytes(n * 8, s, big)
m__words(d, i, n, s, big) = [sum(d[j + k] << 8 * (s - 1 - k if big else k) for k in range(s)) for j in range(i, i + n * s, s)]
m__sha2(d, w, hs, size)
  big = w == 64; m = (1 << w) - 1; n = 80 if big else 64; s = w // 8
  ks = m__keys(w, n)
  a1, a2, a3, e1, e2, e3, s1, s2, s3, t1, t2, t3 = (28, 34, 39, 14, 18, 41, 1, 8, 7, 19, 61, 6) if big else (2, 13, 22, 6, 11, 25, 7, 18, 3, 17, 19, 10)
  d = m__pad(d, s * 16, True)
  for i in range(0, len(d), s * 16)
    x = m__words(d, i, 16, s, True)
    for j in range(16, n)
      u = x[j - 15]; v = x[j - 2]; u |= u << w; v |= v << w
      x.append(x[j - 16] + ((u >> s1 ^ u >> s2) & m ^ (u & m) >> s3) + x[j - 7] + ((v >> t1 ^ v >> t2) & m ^ (v & m) >> t3) & m)
    a, b, c, z, e, f, g, h = hs
    for j in range(n)
      u = e | e << w; v = a | a << w
      p = h + ((u >> e1 ^ u >> e2 ^ u >> e3) & m) + (e & f ^ (m ^ e) & g) + ks[j] + x[j]
      q = ((v >> a1 ^ v >> a2 ^ v >> a3) & m) + (a & b ^ a & c ^ b & c)
      h = g; g = f; f = e; e = z + p & m; z = c; c = b; b = a; a = p + q & m
    hs = [o + y & m for o, y in zip(hs, (a, b, c, z, e, f, g, h))]
  [y for o in hs for y in m__bytes(o, s, True)][:size]
m__roots(a, w) = [m__frac(p, 2, w) for p in m__primes(a + 8)[a:]]
m__turn(x, n) = (x << n | x >> 32 - n) & 4294967295
m__old(d, md5)
  hs = [1732584193, 4023233417, 2562383102, 271733878] + ([] if md5 else [3285377520]); m = 4294967295
  d = m__pad(d, 64, not md5)
  ks = [int(abs(math.sin(j + 1)) * 4294967296) for j in range(64)] if md5 else [1518500249, 1859775393, 2400959708, 3395469782]
  for i in range(0, len(d), 64)
    x = m__words(d, i, 16, 4, not md5)
    if md5
      a, b, c, z = hs
      for j in range(64)
        r = j // 16
        f, g = (b & c | (m ^ b) & z, j) if r == 0 else (z & b | (m ^ z) & c, (5 * j + 1) % 16) if r == 1 else (b ^ c ^ z, (3 * j + 5) % 16) if r == 2 else (c ^ (b | m ^ z), 7 * j % 16)
        f = f + a + ks[j] + x[g] & m
        a = z; z = c; c = b; b = b + m__turn(f, ((7, 12, 17, 22), (5, 9, 14, 20), (4, 11, 16, 23), (6, 10, 15, 21))[r][j % 4]) & m
      hs = [o + y & m for o, y in zip(hs, (a, b, c, z))]
    else
      for j in range(16, 80): x.append(m__turn(x[j - 3] ^ x[j - 8] ^ x[j - 14] ^ x[j - 16], 1))
      a, b, c, z, e = hs
      for j in range(80)
        r = j // 20
        f = b & c | (m ^ b) & z if r == 0 else b & c | b & z | c & z if r == 2 else b ^ c ^ z
        f = m__turn(a, 5) + f + e + ks[r] + x[j] & m
        e = z; z = c; c = m__turn(b, 30); b = a; a = f
      hs = [o + y & m for o, y in zip(hs, (a, b, c, z, e))]
  [y for o in hs for y in m__bytes(o, 4, not md5)]
class m__Hash
  __init__(self, name, data)
    self.name = name; self.data = []
    self.digest_size = {'md5': 16, 'sha1': 20, 'sha224': 28, 'sha256': 32, 'sha384': 48, 'sha512': 64}[name]
    self.block_size = 128 if self.digest_size > 32 else 64
    self.update(data)
  update(self, data)
    if isinstance(data, str): raise TypeError('Strings must be encoded before hashing')
    self.data = self.data + list(data)
  digest(self)
    n = self.name
    if n == 'md5' or n == 'sha1': return bytes(m__old(self.data, n == 'md5'))
    if n == 'sha224': return bytes(m__sha2(self.data, 32, [x & 4294967295 for x in m__roots(8, 64)], 28))
    bytes(m__sha2(self.data, 32 if n == 'sha256' else 64, m__roots(8 if n == 'sha384' else 0, 32 if n == 'sha256' else 64), self.digest_size))
  hexdigest(self) = ''.join(f'{b:02x}' for b in self.digest())
  copy(self) = m__Hash(self.name, self.data)
m__md5(data=()) = m__Hash('md5', data)
m__sha1(data=()) = m__Hash('sha1', data)
m__sha224(data=()) = m__Hash('sha224', data)
m__sha256(data=()) = m__Hash('sha256', data)
m__sha384(data=()) = m__Hash('sha384', data)
m__sha512(data=()) = m__Hash('sha512', data)
m__new(name, data=())
  if name not in ('md5', 'sha1', 'sha224', 'sha256', 'sha384', 'sha512'): raise ValueError('unsupported hash type ' + name)
  m__Hash(name, data)
