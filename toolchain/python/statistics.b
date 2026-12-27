class m__StatisticsError(ValueError)
  pass
m__pair(x)
  if not hasattr(x, 'as_integer_ratio'): raise TypeError(f"can't convert type '{type(x).__name__}' to numerator/denominator")
  x.as_integer_ratio()
m__sumof(xs)
  n = 0; d = 1
  for x in xs
    a, b = m__pair(x)
    g = math.gcd(d, b)
    n = n * (b // g) + a * (d // g)
    d = d // g * b
  (n, d)
m__as_are(n, d, xs) = n // d if n % d == 0 and all(isinstance(x, int) for x in xs) else n / d
m__some(data, what, least=1)
  xs = list(data)
  if len(xs) < least: raise m__StatisticsError(what)
  xs
m__mean(data)
  xs = m__some(data, 'mean requires at least one data point')
  odd = [x for x in xs if isinstance(x, float) and x - x != 0]
  if odd: return sum(odd)
  n, d = m__sumof(xs)
  m__as_are(n, d * len(xs), xs)
m__fmean(data, weights=None)
  xs = m__some(data, 'fmean requires at least one data point')
  if weights: return math.fsum([x * w for x, w in zip(xs, weights)]) / math.fsum(weights)
  math.fsum(xs) / len(xs)
m__harmonic_mean(data)
  xs = m__some(data, 'harmonic_mean requires at least one data point')
  if 0 in xs: return 0
  a = 0; b = 1
  for x in xs
    n, d = m__pair(x)
    a, b = a * n + b * d, b * n
  len(xs) * b / a
m__geometric_mean(data) = math.exp(m__fmean([math.log(x) for x in data]))
m__median(data)
  xs = sorted(m__some(data, 'no median for empty data'))
  k = len(xs) // 2
  xs[k] if len(xs) % 2 else (xs[k - 1] + xs[k]) / 2
m__median_low(data)
  xs = sorted(m__some(data, 'no median for empty data'))
  xs[(len(xs) - 1) // 2]
m__median_high(data)
  xs = sorted(m__some(data, 'no median for empty data'))
  xs[len(xs) // 2]
m__mode(data) = collections.Counter(m__some(data, 'no mode for empty data')).most_common(1)[0][0]
m__multimode(data)
  c = collections.Counter(data)
  t = max(c.values(), default=0)
  [k for k, v in c.items() if v == t]
m__spread(xs, less)
  n, d = m__sumof(xs)
  a, b = m__sumof([x * x if isinstance(x, int) else m__Q(x) for x in xs])
  k = len(xs)
  (a * d * d * k - n * n * b, b * d * d * k * (k - less))
class m__Q
  __init__(self, x)
    n, d = m__pair(x)
    self.p = (n * n, d * d)
  as_integer_ratio(self) = self.p
m__pvariance(data, mu=None)
  xs = m__some(data, 'pvariance requires at least one data point')
  n, d = m__spread(xs, 0)
  m__as_are(n, d, xs)
m__variance(data, xbar=None)
  xs = m__some(data, 'variance requires at least two data points', 2)
  n, d = m__spread(xs, 1)
  m__as_are(n, d, xs)
m__rootof(n, d)
  if n == 0: return 0.0
  k = 80 + max(0, (d.bit_length() - n.bit_length()) // 2 + 1)
  math.isqrt((n << 2 * k) // d) / (1 << k)
m__pstdev(data, mu=None) = m__rootof(*m__spread(m__some(data, 'pstdev requires at least one data point'), 0))
m__stdev(data, xbar=None) = m__rootof(*m__spread(m__some(data, 'stdev requires at least two data points', 2), 1))
m__quantiles(data, n=4, method='exclusive')
  xs = sorted(m__some(data, 'must have at least two data points', 2))
  r = []
  l = len(xs)
  for i in range(1, n)
    m = l + 1 if method == 'exclusive' else l - 1
    j = i * m // n
    if method == 'exclusive'
      j = max(1, min(j, l - 1))
      k = i * m - j * n
      r.append((xs[j - 1] * (n - k) + xs[j] * k) / n)
    else
      k = i * m - j * n
      r.append((xs[j] * (n - k) + xs[min(j + 1, l - 1)] * k) / n)
  r
