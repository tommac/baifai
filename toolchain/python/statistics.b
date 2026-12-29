class m__StatisticsError(ValueError)
  pass
m__pair(x)
  if not hasattr(x, 'as_integer_ratio'): raise TypeError(f"can't convert type '{type(x).__name__}' to numerator/denominator")
  x.as_integer_ratio()
m__sumof(xs, by=1)
  odd = [x for x in xs if isinstance(x, float) and x - x != 0]
  if odd: return (sum(odd), 0)
  n = 0; d = 1
  for x in xs
    a, b = m__pair(x)
    g = math.gcd(d, b)
    n = n * (b // g) + a * (d // g)
    d = d // g * b
  (n, d * by)
m__ratio(n, d, xs)
  if d == 0: return n
  n // d if n % d == 0 and all(isinstance(x, int) for x in xs) else n / d
m__some(data, what, least=1)
  xs = list(data)
  if len(xs) < least: raise m__StatisticsError(what)
  xs
m__mean(data)
  xs = m__some(data, 'mean requires at least one data point')
  m__ratio(*m__sumof(xs, len(xs)), xs)
m__fmean(data, weights=None)
  xs = m__some(data, 'fmean requires at least one data point')
  if weights is None: return math.fsum(xs) / len(xs)
  ws = list(weights)
  if len(ws) != len(xs): raise m__StatisticsError('data and weights must be the same length')
  t = math.sumprod(xs, ws)
  if not math.fsum(ws): raise m__StatisticsError('sum of weights must be non-zero')
  t / math.fsum(ws)
m__harmonic_mean(data, weights=None)
  xs = m__some(data, 'harmonic_mean requires at least one data point')
  ws = [1] * len(xs) if weights is None else list(weights)
  if len(ws) != len(xs): raise m__StatisticsError('Number of weights does not match data size')
  if any([x < 0 for x in xs + ws]): raise m__StatisticsError('harmonic mean does not support negative values')
  if len(xs) == 1 and weights is None: return xs[0]
  if any([w and x == 0 for w, x in zip(ws, xs)]): return 0
  n, d = m__sumof([w / x if w else 0 for w, x in zip(ws, xs)])
  if n <= 0: raise m__StatisticsError('Weighted sum must be positive')
  a, b = m__sumof(ws)
  if b == 0 or d == 0: return (a if b == 0 else a / b) / (n if d == 0 else n / d)
  a * d / (b * n)
m__geometric_mean(data)
  xs = m__some(data, 'Must have a non-empty dataset')
  for x in xs
    if x < 0: raise m__StatisticsError('No negative inputs allowed', x)
  t = math.fsum([math.log(x) for x in xs if x])
  if 0 in xs and t == t: return math.nan if t == math.inf else 0.0
  math.exp(t / len(xs))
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
m__counted(data)
  xs = list(data)
  for x in xs
    if not isinstance(x, collections.abc.Hashable): raise TypeError(f"unhashable type: '{type(x).__name__}'")
  collections.Counter(xs)
m__mode(data)
  c = m__counted(data)
  if not c: raise m__StatisticsError('no mode for empty data')
  c.most_common(1)[0][0]
m__multimode(data)
  c = m__counted(data)
  t = max(c.values(), default=0)
  [k for k, v in c.items() if v == t]
m__spread(xs, less, c)
  if c is not None
    return m__sumof([(x - c) * (x - c) for x in xs], len(xs) - less)
  n, d = m__sumof(xs)
  if d == 0: return (n, 0)
  a, b = m__sumof([m__Q(n * n, d * d) for n, d in map(m__pair, xs)])
  k = len(xs)
  (a * d * d * k - n * n * b, b * d * d * k * (k - less))
class m__Q
  __init__(self, n, d): self.p = (n, d)
  as_integer_ratio(self) = self.p
m__pvariance(data, mu=None)
  xs = m__some(data, 'pvariance requires at least one data point')
  n, d = m__spread(xs, 0, mu)
  m__ratio(n, d, xs if mu is None else xs + [mu])
m__variance(data, xbar=None)
  xs = m__some(data, 'variance requires at least two data points', 2)
  n, d = m__spread(xs, 1, xbar)
  m__ratio(n, d, xs if xbar is None else xs + [xbar])
m__rootof(n, d)
  if d == 0: raise ValueError('inf or nan encountered in data')
  if n == 0: return 0.0
  k = 80 + max(0, (d.bit_length() - n.bit_length()) // 2 + 1)
  math.isqrt((n << 2 * k) // d) / (1 << k)
m__pstdev(data, mu=None) = m__rootof(*m__spread(m__some(data, 'pstdev requires at least one data point'), 0, mu))
m__stdev(data, xbar=None) = m__rootof(*m__spread(m__some(data, 'stdev requires at least two data points', 2), 1, xbar))
m__quantiles(data, *, n=4, method='exclusive')
  if n < 1: raise m__StatisticsError('n must be at least 1')
  if method not in ('exclusive', 'inclusive'): raise ValueError(f'Unknown method: {method!r}')
  xs = sorted(m__some(data, 'must have at least one data point'))
  if len(xs) == 1: return xs * (n - 1)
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
