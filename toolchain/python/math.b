m__X = 1 << 128
m__L2 = 235865763225513294137944142764154484399
m__L10 = 783529105480883066805338482703447369891
m__PI = 1069028584064966747859680373161870783300
# pi with 1160 places behind the point, for the largest floats
m__PIS = 0x3243f6a8885a308d313198a2e03707344a4093822299f31d0082efa98ec4e6c89452821e638d01377be5466cf34e90c6cc0ac29b7c97c50dd3f84d5b5b54709179216d5d98979fb1bd1310ba698dfb5ac2ffd72dbd01adfb7b8e1afed6a267e96ba7c9045f12c7f9924a19947b3916cf70801f2e2858efc16636920d871574e69a458fea3f4933d7e0d95748f728eb65871
m__r(x) = x.as_integer_ratio()
m__n(x)
  if isinstance(x, (int, float)): return x
  if not hasattr(x, '__float__'): raise TypeError('must be real number, not ' + type(x).__name__)
  float(x)
m__fl(x) = float(m__n(x))
m__small(x) = abs(x) < 1e-9
m__ef(a)
  k = a // m__L2
  r = a - k * m__L2
  s = t = m__X
  i = 1
  while t
    t = t * r // i >> 128
    s += t
    i += 1
  (s, k)
m__xp(a)
  if a > m__L2 * 1025: raise OverflowError('math range error')
  if a < m__L2 * -1080: return 0.0
  s, k = m__ef(a)
  if k > 1023: raise OverflowError('math range error')
  (s << k) / m__X if k >= 0 else s / (m__X << -k)
m__ln(n, d)
  e = n.bit_length() - d.bit_length()
  y = (n << 128) // (d << e) if e >= 0 else (n << 128 - e) // d
  if y > 481231938336009023090067544955250113854: y >>= 1; e += 1
  z = abs(y - m__X) * m__X // (y + m__X)
  q = z * z >> 128
  s = t = z
  i = 3
  while t
    t = t * q >> 128
    s += t // i
    i += 2
  (2 * s if y >= m__X else -2 * s) + e * m__L2
m__lg(x)
  if x <= 0: raise ValueError('math domain error')
  m__ln(*m__r(x))
m__odd(x) = isinstance(x, float) and (x != x or x == math.inf)
m__ln0(x)
  x = m__n(x)
  try: return float(x)
  except OverflowError: return x
m__log(x, /, *base)
  if len(base) > 1: raise TypeError(f'log expected at most 2 arguments, got {len(base) + 1}')
  x = m__ln0(x)
  v = float(x) if m__odd(x) else m__lg(x) / m__X
  v / m__log(base[0]) if base else v
m__log2(x, /)
  x = m__ln0(x)
  x if m__odd(x) else m__lg(x) / m__L2
m__log10(x, /)
  x = m__ln0(x)
  x if m__odd(x) else m__lg(x) / m__L10
m__log1p(x, /)
  x = m__fl(x)
  if m__odd(x) or abs(x) < 1e-17: return float(x)
  if x <= -1: raise ValueError('math domain error')
  n, d = m__r(x)
  m__ln(n + d, d) / m__X
m__fx(x)
  n, d = m__r(x)
  (n << 128) // d
m__exp(x, /)
  x = m__fl(x)
  if m__odd(x): return x
  if x == -math.inf: return 0.0
  m__xp(m__fx(x))
m__expm1(x, /)
  x = m__fl(x)
  if m__odd(x) or abs(x) < 1e-17: return float(x)
  if x < -50: return -1.0
  s, k = m__ef(m__fx(x))
  ((s << k) - m__X) / m__X if k >= 0 else (s - (m__X << -k)) / (m__X << -k)
m__sc(x)
  x = m__fl(x)
  if x != x: return (x, x)
  if abs(x) == math.inf: raise ValueError('math domain error')
  n, d = m__r(x)
  e = 136 + max(0, n.bit_length() - d.bit_length())
  p = m__PIS >> 1160 - e
  a = (n << e) // d
  k = (2 * a + p // 2) // p
  r = a - k * p // 2 >> e - 128
  q = r * r >> 128
  s = t = abs(r)
  i = 1
  while t
    t = t * q // ((i + 1) * (i + 2)) >> 128
    i += 2
    s += -t if i % 4 == 3 else t
  if r < 0: s = -s
  c = t = m__X
  i = 0
  while t
    t = t * q // ((i + 1) * (i + 2)) >> 128
    i += 2
    c += -t if i % 4 == 2 else t
  [(s, c), (c, -s), (-s, -c), (-c, s)][k % 4]
m__sin(x, /)
  x = m__fl(x)
  float(x) if m__small(x) else m__sc(x)[0] / m__X
m__cos(x, /) = m__sc(x)[1] / m__X
m__tan(x, /)
  x = m__fl(x)
  if m__small(x): return float(x)
  s, c = m__sc(x)
  s / c
m__at(n, d)
  if n > d: return m__PI // 2 - m__at(d, n)
  z = (n << 128) // d
  for _ in range(3): z = z * m__X // (m__X + math.isqrt(m__X * m__X + z * z))
  q = z * z >> 128
  s = t = z
  i = 1
  while t
    t = t * q >> 128
    i += 2
    s += -(t // i) if i % 4 == 3 else t // i
  s * 8
m__minus(x) = str(float(x))[0] == '-'
m__atan(x, /)
  x = m__fl(x)
  float(x) if m__small(x) else m__atan2(x, 1)
m__atan2(y, x, /)
  y = m__fl(y); x = m__fl(x)
  if y != y or x != x: return math.nan
  if abs(y) == math.inf or abs(x) == math.inf: y = m__copysign(abs(y) == math.inf, y); x = m__copysign(abs(x) == math.inf, x)
  if y == 0: v = math.pi if m__minus(x) else 0.0
  elif x > 0 and abs(y) < x * 1e-9: v = abs(y) / x
  else
    a, b = m__r(y); c, d = m__r(x)
    v = m__at(abs(a) * d, abs(c) * b)
    v = (m__PI - v if x < 0 else v) / m__X
  -v if m__minus(y) else v
m__as(x)
  x = m__fl(x)
  if x != x: return x
  if abs(x) > 1: raise ValueError('math domain error')
  n, d = m__r(x)
  v = m__at(abs(n) << 128, math.isqrt((d * d - n * n) << 256))
  -v if n < 0 else v
m__asin(x, /)
  x = m__fl(x)
  float(x) if m__small(x) else m__as(x) / m__X
m__acos(x, /) = (m__PI // 2 - m__as(x)) / m__X
m__hyp(x)
  if abs(x) > 711: raise OverflowError('math range error')
  s, k = m__ef(m__fx(abs(x)))
  p = s << k
  (p, m__X * m__X // p)
m__sinh(x, /)
  x = m__fl(x)
  if m__small(x) or not m__isfinite(x): return float(x)
  p, q = m__hyp(x)
  (p - q if x > 0 else q - p) / (2 * m__X)
m__cosh(x, /)
  x = m__fl(x)
  if not m__isfinite(x): return abs(x)
  p, q = m__hyp(x)
  (p + q) / (2 * m__X)
m__tanh(x, /)
  x = m__fl(x)
  if m__small(x) or x != x: return float(x)
  if abs(x) > 50: return m__copysign(1.0, x)
  p, q = m__hyp(x)
  (p - q if x > 0 else q - p) / (p + q)
m__degrees(x, /) = m__fl(x) * (180.0 / math.pi)
m__radians(x, /) = m__fl(x) * (math.pi / 180.0)
m__hypot(*xs)
  xs = [abs(float(m__n(x))) for x in xs]
  if math.inf in xs: return math.inf
  if any([x != x for x in xs]): return math.nan
  a = [m__r(x) for x in xs]
  m = max([d for n, d in a], default=1)
  t = sum([(n * (m // d)) ** 2 for n, d in a])
  math.isqrt(t << 160) / (m << 80)
m__dist(p, q, /)
  p = tuple(p); q = tuple(q)
  if len(p) != len(q): raise ValueError('both points must have the same number of dimensions')
  m__hypot(*[m__fl(a) - m__fl(b) for a, b in zip(p, q)])
m__copysign(x, y, /) = -abs(float(m__n(x))) if m__minus(m__n(y)) else abs(float(m__n(x)))
m__modf(x, /)
  x = float(m__n(x))
  if x != x: return (x, x)
  if abs(x) == math.inf: return (m__copysign(0.0, x), x)
  w = math.floor(abs(x))
  (m__copysign(abs(x) - w, x), m__copysign(w, x))
m__isfinite(x, /)
  x = m__fl(x)
  x - x == 0
m__pow(x, y, /)
  x = float(m__n(x)); y = float(m__n(y))
  if x == 0 and -math.inf < y < 0 or -math.inf < x < 0 and m__isfinite(y) and not y.is_integer(): raise ValueError('math domain error')
  try: return x ** y
  except OverflowError: raise OverflowError('math range error') from None
m__cbrt(x, /) = x * 1.0 if not m__isfinite(x) or x == 0 else m__copysign(m__xp(m__ln(*m__r(abs(x))) // 3), x)
m__sumprod(p, q, /)
  p = list(p); q = list(q)
  k = len(p)
  if len(q) != k: raise ValueError('Inputs are not the same length')
  t = i = 0
  while i < k and type(p[i]) is int and type(q[i]) is int
    u = t + p[i] * q[i]
    if max(abs(p[i]), abs(q[i]), abs(u - t), abs(u)) >= 2 ** 63: break
    t = u; i += 1
  n = 0; d = 1; s = 0.0; j = i
  while j < k and (isinstance(p[j], float) or isinstance(q[j], float))
    s += p[j] * q[j]
    if s - s != 0: break
    a, b = m__r(p[j]); c, e = m__r(q[j])
    g = math.gcd(d, b * e)
    n = n * (b * e // g) + a * c * (d // g)
    d = d // g * (b * e); j += 1
  if j > i: t += n / d
  for i in range(j, k): t += p[i] * q[i]
  t
m__powf(x, y)
  if x < 0: raise ValueError('a number below 0 has no such power among the real numbers')
  if x == 0 and y < 0: raise ZeroDivisionError('0.0 cannot be raised to a negative power')
  if x == 0 or x == math.inf: return 0.0 if (x == 0) == (y > 0) else math.inf
  n, d = m__r(y)
  m__xp(m__lg(x) * n // d)
