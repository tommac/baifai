m__rgb_to_hls(r, g, b)
  hi = max(r, g, b); lo = min(r, g, b)
  s = hi + lo; d = hi - lo; l = s / 2.0
  if lo == hi: return (0.0, l, 0.0)
  t = d / s if l <= 0.5 else d / (2.0 - hi - lo)
  x = (hi - r) / d; y = (hi - g) / d; z = (hi - b) / d
  h = z - y if r == hi else 2.0 + x - z if g == hi else 4.0 + y - x
  (h / 6.0 % 1.0, l, t)
m__v(a, b, h)
  h = h % 1.0
  if h < 1.0 / 6.0: return a + (b - a) * h * 6.0
  if h < 0.5: return b
  if h < 2.0 / 3.0: return a + (b - a) * (2.0 / 3.0 - h) * 6.0
  a
m__hls_to_rgb(h, l, s)
  if s == 0.0: return (l, l, l)
  b = l * (1.0 + s) if l <= 0.5 else l + s - l * s
  a = 2.0 * l - b
  (m__v(a, b, h + 1.0 / 3.0), m__v(a, b, h), m__v(a, b, h - 1.0 / 3.0))
m__rgb_to_hsv(r, g, b)
  hi = max(r, g, b); lo = min(r, g, b); d = hi - lo
  if lo == hi: return (0.0, 0.0, hi)
  x = (hi - r) / d; y = (hi - g) / d; z = (hi - b) / d
  h = z - y if r == hi else 2.0 + x - z if g == hi else 4.0 + y - x
  (h / 6.0 % 1.0, d / hi, hi)
m__hsv_to_rgb(h, s, v)
  if s == 0.0: return (v, v, v)
  i = int(h * 6.0); f = h * 6.0 - i
  p = v * (1.0 - s); q = v * (1.0 - s * f); t = v * (1.0 - s * (1.0 - f))
  [(v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v), (v, p, q)][i % 6]
m__rgb_to_yiq(r, g, b)
  y = 0.30 * r + 0.59 * g + 0.11 * b
  (y, 0.74 * (r - y) - 0.27 * (b - y), 0.48 * (r - y) + 0.41 * (b - y))
m__yiq_to_rgb(y, i, q)
  r = y + 0.9468822170900693 * i + 0.6235565819861433 * q
  g = y - 0.27478764629897834 * i - 0.6356910791873801 * q
  b = y - 1.1085450346420322 * i + 1.7090069284064666 * q
  (max(0.0, min(1.0, r)), max(0.0, min(1.0, g)), max(0.0, min(1.0, b)))
