class m__DecimalException(ArithmeticError)
  pass
class m__InvalidOperation(m__DecimalException)
  pass
class m__DivisionByZero(m__DecimalException, ZeroDivisionError)
  pass
m__ROUND_HALF_UP = 'ROUND_HALF_UP'; m__ROUND_HALF_EVEN = 'ROUND_HALF_EVEN'; m__ROUND_HALF_DOWN = 'ROUND_HALF_DOWN'; m__ROUND_UP = 'ROUND_UP'; m__ROUND_DOWN = 'ROUND_DOWN'; m__ROUND_CEILING = 'ROUND_CEILING'; m__ROUND_FLOOR = 'ROUND_FLOOR'; m__ROUND_05UP = 'ROUND_05UP'
class m__Context
  def __init__(self, prec=28, rounding='ROUND_HALF_EVEN'): self.prec = prec; self.rounding = rounding
m__ctx = [m__Context()]
m__getcontext() = m__ctx[0]
m__setcontext(c)
  m__ctx[0] = c
class m__localcontext
  def __init__(self, c=None, prec=None): self.c = m__Context(prec or m__ctx[0].prec, m__ctx[0].rounding)
  def __enter__(self): self.old = m__ctx[0]; m__ctx[0] = self.c; return self.c
  def __exit__(self, *a): m__ctx[0] = self.old
m__cut(c, k, how)
  if k <= 0: return c * 10 ** -k
  q, r = divmod(abs(c), 10 ** k)
  h = 2 * r - 10 ** k
  up = {'ROUND_HALF_UP': h >= 0, 'ROUND_HALF_EVEN': h > 0 or h == 0 and q % 2 == 1, 'ROUND_HALF_DOWN': h > 0, 'ROUND_UP': r > 0, 'ROUND_DOWN': False, 'ROUND_CEILING': r > 0 and c > 0, 'ROUND_FLOOR': r > 0 and c < 0, 'ROUND_05UP': r > 0 and q % 5 == 0}[how]
  q += up
  q if c >= 0 else -q
m__dec(c, e, neg=False)
  m__Decimal(None, (c, e, neg or c < 0))
m__fit(c, e, neg=False)
  p = m__ctx[0].prec
  k = len(str(abs(c))) - p
  if k > 0
    c = m__cut(c, k, m__ctx[0].rounding); e += k
    if len(str(abs(c))) > p: c = c // 10 if c > 0 else -(-c // 10); e += 1
  m__dec(c, e, neg)
m__other(o, op='', a=None)
  if isinstance(o, m__Decimal): return o
  if isinstance(o, int): return m__dec(o, 0)
  raise TypeError('unsupported operand type(s) for ' + op + ": 'decimal.Decimal' and '" + type(o).__name__ + "'")
class m__Decimal
  def __init__(self, x='0', context=None)
    if x is None: self.c, self.e, self.neg = context
    elif isinstance(x, m__Decimal): self.c = x.c; self.e = x.e; self.neg = x.neg
    elif isinstance(x, int): self.c = int(x); self.e = 0; self.neg = x < 0
    elif isinstance(x, float)
      n, d = x.as_integer_ratio()
      k = d.bit_length() - 1
      self.c = n * 5 ** k; self.e = -k; self.neg = str(x)[0] == '-'
    elif isinstance(x, str)
      m = re.fullmatch(r'\s*([-+]?)(\d*)(?:\.(\d*))?(?:[eE]([-+]?\d+))?\s*', x.replace('_', ''))
      if not m or not (m[2] or m[3]): raise m__InvalidOperation([m__ConversionSyntax])
      self.c = int((m[2] or '') + (m[3] or '')) * (-1 if m[1] == '-' else 1)
      self.e = int(m[4] or 0) - len(m[3] or ''); self.neg = m[1] == '-'
    else: raise TypeError('conversion from ' + type(x).__name__ + ' to Decimal is not supported')
  def __add__(self, o)
    o = m__other(o, '+')
    e = min(self.e, o.e)
    m__fit(self.c * 10 ** (self.e - e) + o.c * 10 ** (o.e - e), e, self.neg and o.neg)
  def __radd__(self, o): return self + o
  def __sub__(self, o): return self + -m__other(o, '-')
  def __rsub__(self, o): return m__other(o, '-') - self
  def __mul__(self, o)
    o = m__other(o, '*')
    m__fit(self.c * o.c, self.e + o.e, self.neg != o.neg)
  def __rmul__(self, o): return self * o
  def __truediv__(self, o)
    o = m__other(o, '/')
    if o.c == 0: raise m__DivisionByZero([m__DivisionByZero]) if self.c else m__InvalidOperation([m__DivisionUndefined])
    a = abs(self.c); b = abs(o.c)
    k = len(str(b)) - len(str(a)) + m__ctx[0].prec + 1
    e = self.e - o.e - k
    q, r = divmod(a * 10 ** k, b) if k >= 0 else divmod(a, b * 10 ** -k)
    if r: q += q % 5 == 0
    else
      while e < self.e - o.e and q % 10 == 0: q //= 10; e += 1
    m__fit(-q if self.neg != o.neg else q, e, self.neg != o.neg)
  def __rtruediv__(self, o): return m__other(o, '/') / self
  def _dm(self, o)
    o = m__other(o, '//')
    if o.c == 0: raise m__DivisionByZero([m__DivisionByZero]) if self.c else m__InvalidOperation([m__DivisionUndefined])
    e = min(self.e, o.e)
    a = abs(self.c) * 10 ** (self.e - e); b = abs(o.c) * 10 ** (o.e - e)
    (m__dec(-(a // b) if self.neg != o.neg else a // b, 0, self.neg != o.neg), m__fit(-(a % b) if self.neg else a % b, e, self.neg))
  def __floordiv__(self, o): return self._dm(o)[0]
  def __rfloordiv__(self, o): return m__other(o)._dm(self)[0]
  def __mod__(self, o): return self._dm(o)[1]
  def __rmod__(self, o): return m__other(o)._dm(self)[1]
  def __divmod__(self, o): return self._dm(o)
  def __pow__(self, o, m=None)
    o = m__other(o, '**')
    if o != o.to_integral_value(): return m__Decimal(repr(float(self) ** float(o)))
    n = int(o)
    if n >= 0: return m__fit(self.c ** n, self.e * n)
    p = m__ctx[0]
    m__ctx[0] = m__Context(p.prec + 6)
    try: d = m__dec(1, 0) / m__fit(self.c ** -n, self.e * -n)
    finally: m__ctx[0] = p
    +d
  def __rpow__(self, o): return m__other(o) ** self
  def __neg__(self): return m__fit(-self.c, self.e, not self.neg and self.c != 0)
  def __pos__(self): return m__fit(self.c, self.e, self.neg and self.c != 0)
  def __abs__(self): return m__fit(abs(self.c), self.e)
  def copy_abs(self): return m__dec(abs(self.c), self.e)
  def copy_negate(self): return m__dec(-self.c, self.e, not self.neg)
  def _cmp(self, o, f)
    if isinstance(o, float): o = m__Decimal(o)
    o = m__other(o)
    e = min(self.e, o.e)
    f(self.c * 10 ** (self.e - e), o.c * 10 ** (o.e - e))
  def __eq__(self, o): return isinstance(o, (int, float, m__Decimal)) and self._cmp(o, lambda a, b: a == b)
  def __lt__(self, o): return self._cmp(o, lambda a, b: a < b)
  def __le__(self, o): return self._cmp(o, lambda a, b: a <= b)
  def __gt__(self, o): return self._cmp(o, lambda a, b: a > b)
  def __ge__(self, o): return self._cmp(o, lambda a, b: a >= b)
  def compare(self, o): return m__Decimal((self > o) - (self < o))
  def max(self, o): return self if self >= o else m__other(o)
  def min(self, o): return self if self <= o else m__other(o)
  def __hash__(self)
    c = self.c; e = self.e if c else 0
    while c and c % 10 == 0: c //= 10; e += 1
    hash((c, e))
  def __key__(self)
    c = self.c; e = self.e if c else 0
    while e < 0 and c % 10 == 0: c //= 10; e += 1
    if e >= 0: return c * 10 ** e if e < 400 else (c, e, 'Decimal')
    if abs(c) < 1 << 53 and c % 5 ** -e == 0: return c / 10 ** -e
    (c, e, 'Decimal')
  def __bool__(self): return self.c != 0
  def __int__(self)
    v = abs(self.c) * 10 ** self.e if self.e >= 0 else abs(self.c) // 10 ** -self.e
    -v if self.c < 0 else v
  def __trunc__(self): return int(self)
  def __float__(self): return float(str(self))
  def __floor__(self): return m__cut(self.c, -self.e, 'ROUND_FLOOR')
  def __ceil__(self): return m__cut(self.c, -self.e, 'ROUND_CEILING')
  def __round__(self, n=None): return m__cut(self.c, -self.e, 'ROUND_HALF_EVEN') if n is None else self.quantize(m__dec(1, -n))
  def quantize(self, x, rounding=None, context=None)
    x = m__other(x)
    c = m__cut(self.c, x.e - self.e, rounding or m__ctx[0].rounding)
    if len(str(abs(c))) > m__ctx[0].prec: raise m__InvalidOperation([m__InvalidOperation])
    m__dec(c, x.e, self.neg)
  def to_integral_value(self, rounding=None): return self if self.e >= 0 else m__dec(m__cut(self.c, -self.e, rounding or m__ctx[0].rounding), 0, self.neg)
  def to_integral(self, rounding=None): return self.to_integral_value(rounding)
  def normalize(self)
    if self.c == 0: return m__dec(0, 0, self.neg)
    d = +self
    while d.c % 10 == 0: d.c //= 10; d.e += 1
    d
  def sqrt(self)
    if self.c < 0: raise m__InvalidOperation([m__InvalidOperation])
    p = m__ctx[0].prec
    e = self.e if self.e % 2 == 0 else self.e - 1
    c = self.c * 10 ** (self.e - e)
    k = max(0, p + 2 - len(str(c)) // 2)
    r = math.isqrt(c * 100 ** k)
    if r * r != c * 100 ** k: return m__fit(r * 10 + 1, e // 2 - k - 1)
    while k > 0 and r % 10 == 0: r //= 10; k -= 1
    m__fit(r, e // 2 - k)
  def is_zero(self): return self.c == 0
  def is_signed(self): return self.neg
  def is_nan(self): return False
  def is_finite(self): return True
  def is_infinite(self): return False
  def adjusted(self): return self.e + len(str(abs(self.c))) - 1
  def as_tuple(self): return m__DecimalTuple(int(self.neg), tuple(map(int, str(abs(self.c)))), self.e)
  def as_integer_ratio(self)
    if self.e >= 0: return (self.c * 10 ** self.e, 1)
    g = math.gcd(self.c, 10 ** -self.e)
    (self.c // g, 10 ** -self.e // g)
  def __str__(self)
    t = str(abs(self.c))
    l = self.e + len(t)
    s = '-' if self.neg else ''
    if self.e <= 0 and l > -6: return s + (t if self.e == 0 else t[:l] + '.' + t[l:] if l > 0 else '0.' + '0' * -l + t)
    s + t[0] + ('.' + t[1:] if len(t) > 1 else '') + 'E' + '{:+d}'.format(l - 1)
  def __repr__(self): return "Decimal('" + str(self) + "')"
  def __format__(self, f)
    m = re.fullmatch(r'(?:(.)?([<>=^]))?([-+ ])?(0)?(\d+)?([,_])?(?:\.(\d+))?([fFeEgG%n])?', f)
    if not m: raise ValueError('invalid format string')
    d = self
    if m[8] == '%': d = m__dec(d.c, d.e + 2, d.neg)
    if m[7] is not None or m[8] == '%'
      if m[8] in ('f', 'F', '%'): d = m__dec(m__cut(d.c, -int(m[7] or max(0, -d.e)) - d.e, 'ROUND_HALF_EVEN'), -int(m[7] or max(0, -d.e)), d.neg)
      elif d.adjusted() + 1 > int(m[7]) - 0: k = d.adjusted() + 1 - max(1, int(m[7])); d = m__dec(m__cut(d.c, k, 'ROUND_HALF_EVEN'), d.e + k, d.neg)
    t = str(m__dec(abs(d.c), d.e))
    if m[8] in ('f', 'F', '%') and 'E' in t: t = str(abs(d.c) * 10 ** d.e) if d.e >= 0 else '0.' + str(abs(d.c)).zfill(-d.e)
    if m[6]: a, p, b = t.partition('.'); t = '{:{}}'.format(int(a), m[6]) + p + b
    g = '-' if d.neg else (m[3] if m[3] and m[3] != '-' else '')
    if m[8] == '%': t += '%'
    w = int(m[5] or 0)
    k = m[2] or ('=' if m[4] else '>')
    c = m[1] or ('0' if m[4] else ' ')
    n = max(0, w - len(g + t))
    g + c * n + t if k == '=' else c * n + g + t if k == '>' else g + t + c * n if k == '<' else c * (n // 2) + g + t + c * (n - n // 2)
class m__ConversionSyntax(m__InvalidOperation)
  pass
class m__DivisionUndefined(m__InvalidOperation)
  pass
m__DecimalTuple = collections.namedtuple('DecimalTuple', 'sign digits exponent')
