m__ratio(x)
  if isinstance(x, m__Fraction): return (x.numerator, x.denominator)
  if isinstance(x, str)
    m = re.fullmatch(r'\s*([-+]?)(\d*)(?:/(\d+)|(?:\.(\d*))?(?:[eE]([-+]?\d+))?)\s*', x)
    if not m or not (m[2] or m[4]): raise ValueError('Invalid literal for Fraction: ' + repr(x))
    n = int((m[2] or '') + (m[4] or '')); d = int(m[3] or 1) * 10 ** len(m[4] or '')
    e = int(m[5] or 0)
    if e > 0: n *= 10 ** e
    else: d *= 10 ** -e
    return (-n if m[1] == '-' else n, d)
  x.as_integer_ratio()
class m__Fraction
  def __init__(self, numerator=0, denominator=None)
    n, d = m__ratio(numerator)
    if denominator is not None: a, b = m__ratio(denominator); n, d = n * b, d * a
    if d == 0: raise ZeroDivisionError('Fraction(' + str(n) + ', 0)')
    g = math.gcd(n, d)
    if d < 0: g = -g
    self.numerator = n // g; self.denominator = d // g
  def _do(self, o, f, g, name)
    if isinstance(o, float): return g(float(self), o)
    if not isinstance(o, (int, m__Fraction)): raise TypeError('unsupported operand type(s) for ' + name + ": 'Fraction' and '" + type(o).__name__ + "'")
    a, b = m__ratio(o)
    f(self.numerator, self.denominator, a, b)
  def __add__(self, o): return self._do(o, lambda n, d, a, b: m__Fraction(n * b + a * d, d * b), lambda x, y: x + y, '+')
  def __radd__(self, o): return self + o
  def __sub__(self, o): return self._do(o, lambda n, d, a, b: m__Fraction(n * b - a * d, d * b), lambda x, y: x - y, '-')
  def __rsub__(self, o): return -self + o
  def __mul__(self, o): return self._do(o, lambda n, d, a, b: m__Fraction(n * a, d * b), lambda x, y: x * y, '*')
  def __rmul__(self, o): return self * o
  def __truediv__(self, o): return self._do(o, lambda n, d, a, b: m__Fraction(n * b, d * a), lambda x, y: x / y, '/')
  def __rtruediv__(self, o): return o / float(self) if isinstance(o, float) else m__Fraction(o) / self
  def __floordiv__(self, o): return self._do(o, lambda n, d, a, b: n * b // (d * a), lambda x, y: x // y, '//')
  def __rfloordiv__(self, o): return m__Fraction(o) // self
  def __mod__(self, o): return self._do(o, lambda n, d, a, b: m__Fraction(n * b % (a * d), d * b), lambda x, y: x % y, '%')
  def __rmod__(self, o): return m__Fraction(o) % self
  def __divmod__(self, o): return (self // o, self % o)
  def __pow__(self, o)
    if isinstance(o, m__Fraction) and o.denominator == 1: o = o.numerator
    if not isinstance(o, int): return float(self) ** float(o)
    m__Fraction(self.numerator ** o, self.denominator ** o) if o >= 0 else m__Fraction(self.denominator ** -o, self.numerator ** -o)
  def __rpow__(self, o): return o ** self.numerator if self.denominator == 1 else float(o) ** float(self)
  def __neg__(self): return m__Fraction(-self.numerator, self.denominator)
  def __pos__(self): return self
  def __abs__(self): return m__Fraction(abs(self.numerator), self.denominator)
  def _cmp(self, o, f)
    if isinstance(o, float) and (o != o or abs(o) == math.inf): return f(0.0, o)
    a, b = m__ratio(o)
    f(self.numerator * b, a * self.denominator)
  def __eq__(self, o): return isinstance(o, (int, float, m__Fraction)) and self._cmp(o, lambda x, y: x == y)
  def __lt__(self, o): return self._cmp(o, lambda x, y: x < y)
  def __le__(self, o): return self._cmp(o, lambda x, y: x <= y)
  def __gt__(self, o): return self._cmp(o, lambda x, y: x > y)
  def __ge__(self, o): return self._cmp(o, lambda x, y: x >= y)
  def __hash__(self): return hash((self.numerator, self.denominator))
  def __key__(self)
    if self.denominator == 1: return self.numerator
    if self.denominator & (self.denominator - 1) == 0 and abs(self.numerator) < 1 << 53 and self.denominator < 1 << 900: return self.numerator / self.denominator
    (self.numerator, self.denominator, 'Fraction')
  def __bool__(self): return self.numerator != 0
  def __int__(self): return self.numerator // self.denominator if self.numerator >= 0 else -(-self.numerator // self.denominator)
  def __trunc__(self): return int(self)
  def __float__(self): return self.numerator / self.denominator
  def __floor__(self): return self.numerator // self.denominator
  def __ceil__(self): return -(-self.numerator // self.denominator)
  def __round__(self, nd=None)
    if nd is not None: k = 10 ** abs(nd); return m__Fraction(round(self * k), k) if nd > 0 else m__Fraction(round(self / k) * k)
    f, r = divmod(self.numerator, self.denominator)
    f + (2 * r > self.denominator or 2 * r == self.denominator and f % 2)
  def __str__(self): return str(self.numerator) + ('/' + str(self.denominator) if self.denominator != 1 else '')
  def __repr__(self): return 'Fraction(' + str(self.numerator) + ', ' + str(self.denominator) + ')'
  def __format__(self, f): return format(float(self), f) if f else str(self)
  def as_integer_ratio(self): return (self.numerator, self.denominator)
  def is_integer(self): return self.denominator == 1
  def limit_denominator(self, m=1000000)
    if self.denominator <= m: return m__Fraction(self)
    p0, q0, p1, q1 = 0, 1, 1, 0
    n, d = self.numerator, self.denominator
    while True
      a = n // d
      q2 = q0 + a * q1
      if q2 > m: break
      p0, q0, p1, q1 = p1, q1, p0 + a * p1, q2
      n, d = d, n - a * d
    k = (m - q0) // q1
    if 2 * d * (q0 + k * q1) <= self.denominator: return m__Fraction(p1, q1)
    m__Fraction(p0 + k * p1, q0 + k * q1)
