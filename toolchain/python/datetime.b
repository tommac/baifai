m__DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
m__MON = 'January February March April May June July August September October November December'.split()
m__WDS = 'Monday Tuesday Wednesday Thursday Friday Saturday Sunday'.split()
m__leap(y) = y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)
m__dim(y, m) = 29 if m == 2 and m__leap(y) else m__DAYS[m - 1]
m__ord(y, m, d)
  k = y - 1
  k * 365 + k // 4 - k // 100 + k // 400 + sum(m__DAYS[:m - 1]) + (m > 2 and m__leap(y)) + d
m__ymd(n)
  y = n * 400 // 146097 + 1
  while m__ord(y, 1, 1) > n: y -= 1
  while m__ord(y + 1, 1, 1) <= n: y += 1
  d = n - m__ord(y, 1, 1) + 1
  m = 1
  while d > m__dim(y, m): d -= m__dim(y, m); m += 1
  (y, m, d)
m__in(name, v, lo, hi)
  if not isinstance(v, int): raise TypeError("'" + type(v).__name__ + "' object cannot be interpreted as an integer")
  if not lo <= v <= hi: raise ValueError(name + ' must be in ' + str(lo) + '..' + str(hi) + ', not ' + str(v))
m__two(n) = str(n).zfill(2)
m__clock(h, mi, s, us) = m__two(h) + ':' + m__two(mi) + ':' + m__two(s) + ('.' + str(us).zfill(6) if us else '')
class m__timedelta
  __init__(self, days=0, seconds=0, microseconds=0, milliseconds=0, minutes=0, hours=0, weeks=0)
    self._u = round((((weeks * 7 + days) * 24 + hours) * 60 + minutes) * 60000000 + seconds * 1000000 + milliseconds * 1000 + microseconds)
    self.days = self._u // 86400000000
    self.seconds = self._u // 1000000 % 86400
    self.microseconds = self._u % 1000000
    if abs(self.days) > 999999999: raise OverflowError('days=' + str(self.days) + '; must have magnitude <= 999999999')
  def total_seconds(self): return self._u / 1000000
  def __add__(self, o): return m__timedelta(microseconds=self._u + o._u) if isinstance(o, m__timedelta) else o + self if isinstance(o, m__date) else m__wrong('+', self, o)
  def __radd__(self, o): return self + o if o != 0 else m__wrong('+', o, self)
  def __sub__(self, o): return m__timedelta(microseconds=self._u - o._u) if isinstance(o, m__timedelta) else m__wrong('-', self, o)
  def __neg__(self): return m__timedelta(microseconds=-self._u)
  def __pos__(self): return self
  def __abs__(self): return m__timedelta(microseconds=abs(self._u))
  def __mul__(self, k): return m__timedelta(microseconds=self._u * k)
  def __rmul__(self, k): return self * k
  def __truediv__(self, k): return self._u / k._u if isinstance(k, m__timedelta) else m__timedelta(microseconds=self._u / k)
  def __floordiv__(self, k): return self._u // k._u if isinstance(k, m__timedelta) else m__timedelta(microseconds=self._u // k)
  def __mod__(self, k): return m__timedelta(microseconds=self._u % k._u)
  def __divmod__(self, k): return (self // k, self % k)
  def __eq__(self, o): return isinstance(o, m__timedelta) and self._u == o._u
  def __lt__(self, o): return self._u < o._u
  def __le__(self, o): return self._u <= o._u
  def __gt__(self, o): return self._u > o._u
  def __ge__(self, o): return self._u >= o._u
  def __bool__(self): return self._u != 0
  def __hash__(self): return self._u
  def __str__(self)
    s = self.seconds
    t = str(s // 3600) + ':' + m__two(s // 60 % 60) + ':' + m__two(s % 60) + ('.' + str(self.microseconds).zfill(6) if self.microseconds else '')
    str(self.days) + (' day, ' if abs(self.days) == 1 else ' days, ') + t if self.days else t
  def __repr__(self)
    ps = [k + '=' + str(v) for k, v in (('days', self.days), ('seconds', self.seconds), ('microseconds', self.microseconds)) if v]
    'datetime.timedelta(' + (', '.join(ps) or '0') + ')'
m__wrong(op, a, b)
  raise TypeError('unsupported operand type(s) for ' + op + ": '" + m__nameof(a) + "' and '" + m__nameof(b) + "'")
m__nameof(x) = ('datetime.' if isinstance(x, (m__date, m__timedelta, m__time)) else '') + type(x).__name__
m__format(x, f)
  y, m, d, h, mi, s, us = x._all()
  n = m__ord(y, m, d)
  w = (n + 6) % 7
  j = n - m__ord(y, 1, 1)
  v = {'Y': str(y).zfill(4), 'm': m__two(m), 'd': m__two(d), 'H': m__two(h), 'M': m__two(mi), 'S': m__two(s), 'f': str(us).zfill(6), 'j': str(j + 1).zfill(3), 'y': m__two(y % 100), 'B': m__MON[m - 1], 'b': m__MON[m - 1][:3], 'A': m__WDS[w], 'a': m__WDS[w][:3], 'I': m__two((h + 11) % 12 + 1), 'p': 'AM' if h < 12 else 'PM', 'w': str((w + 1) % 7), 'u': str(w + 1), 'U': m__two((j + 7 - (w + 1) % 7) // 7), 'W': m__two((j + 7 - w) // 7), '%': '%', 'F': '', 'T': '', 'D': '', 'z': '', 'Z': '', 'n': '\n', 't': '\t', 'e': str(d).rjust(2), 'h': m__MON[m - 1][:3], 'C': m__two(y // 100)}
  v['F'] = v['Y'] + '-' + v['m'] + '-' + v['d']; v['T'] = v['H'] + ':' + v['M'] + ':' + v['S']; v['D'] = v['m'] + '/' + v['d'] + '/' + v['y']
  v['x'] = v['D']; v['X'] = v['T']; v['c'] = v['a'] + ' ' + v['b'] + ' ' + v['e'] + ' ' + v['T'] + ' ' + v['Y']; v['R'] = v['H'] + ':' + v['M']
  w = m__week(n)
  v['G'] = str(w[0]); v['V'] = m__two(w[1])
  re.sub(r'%(-?)(.)', lambda q: (v[q[2]].lstrip('0') or '0') if q[1] else v.get(q[2], q[0]), f)
m__week(n)
  y = m__ymd(n - (n + 6) % 7 + 3)[0]
  (y, (n - (n + 6) % 7 + 3 - m__ord(y, 1, 1)) // 7 + 1, (n + 6) % 7 + 1)
class m__date
  def __init__(self, year, month, day)
    m__in('year', year, 1, 9999)
    m__in('month', month, 1, 12)
    if not isinstance(day, int) or not 1 <= day <= m__dim(year, month): raise ValueError('day ' + str(day) + ' must be in range 1..' + str(m__dim(year, month)) + ' for month ' + str(month) + ' in year ' + str(year))
    self.year = year; self.month = month; self.day = day
    self._n = m__ord(year, month, day)
  def _all(self): return (self.year, self.month, self.day, 0, 0, 0, 0)
  def _key(self): return self._n
  def toordinal(self): return self._n
  def weekday(self): return (self._n + 6) % 7
  def isoweekday(self): return (self._n + 6) % 7 + 1
  def isocalendar(self): return m__week(self._n)
  def isoformat(self): return str(self.year).zfill(4) + '-' + m__two(self.month) + '-' + m__two(self.day)
  def strftime(self, f): return m__format(self, f)
  def ctime(self): return m__format(self, '%c')
  def replace(self, year=None, month=None, day=None): return m__date(year or self.year, month or self.month, day or self.day)
  def __str__(self): return self.isoformat()
  def __format__(self, f): return m__format(self, f) if f else str(self)
  def __repr__(self): return 'datetime.date(' + ', '.join(map(str, self._all()[:3])) + ')'
  def __add__(self, o)
    if not isinstance(o, m__timedelta): m__wrong('+', self, o)
    m__fromord(self._n + o.days)
  def __radd__(self, o): return self + o
  def __sub__(self, o)
    if isinstance(o, m__timedelta): return m__fromord(self._n - o.days)
    if type(o) != type(self): m__wrong('-', self, o)
    m__timedelta(self._n - o._n)
  def _less(self, o, f)
    if type(o) != type(self): raise TypeError("can't compare " + m__nameof(self) + ' to ' + m__nameof(o))
    f(self._key(), o._key())
  def __eq__(self, o): return type(o) == type(self) and self._key() == o._key()
  def __lt__(self, o): return self._less(o, lambda a, b: a < b)
  def __le__(self, o): return self._less(o, lambda a, b: a <= b)
  def __gt__(self, o): return self._less(o, lambda a, b: a > b)
  def __ge__(self, o): return self._less(o, lambda a, b: a >= b)
  def __hash__(self): return hash(self._key())
  @staticmethod
  def fromordinal(n): return m__fromord(n)
  @staticmethod
  def fromisoformat(s)
    m = re.fullmatch(r'(\d{4})-?(\d\d)-?(\d\d)', s)
    if not m: raise ValueError('Invalid isoformat string: ' + repr(s))
    m__date(*map(int, m.groups()))
  @staticmethod
  def fromisocalendar(y, w, d): return m__fromord(m__ord(y, 1, 4) - (m__ord(y, 1, 4) + 6) % 7 + (w - 1) * 7 + d - 1)
  @staticmethod
  def today(): return m__fromord(int(time.time()) // 86400 + 719163)
m__fromord(n)
  if not 1 <= n <= 3652059: raise OverflowError('date value out of range')
  m__date(*m__ymd(n))
class m__time
  def __init__(self, hour=0, minute=0, second=0, microsecond=0)
    m__in('hour', hour, 0, 23); m__in('minute', minute, 0, 59); m__in('second', second, 0, 59); m__in('microsecond', microsecond, 0, 999999)
    self.hour = hour; self.minute = minute; self.second = second; self.microsecond = microsecond
  def _key(self): return (self.hour, self.minute, self.second, self.microsecond)
  def _all(self): return (1900, 1, 1) + self._key()
  def isoformat(self, timespec='auto'): return m__clock(*self._key()) if timespec != 'minutes' else m__clock(*self._key())[:5]
  def strftime(self, f): return m__format(self, f)
  def replace(self, hour=None, minute=None, second=None, microsecond=None)
    m__time(*[a if b is None else b for a, b in zip(self._key(), (hour, minute, second, microsecond))])
  def __str__(self): return self.isoformat()
  def __format__(self, f): return m__format(self, f) if f else str(self)
  def __repr__(self)
    k = self._key()
    'datetime.time(' + ', '.join(map(str, k[:2] if k[2:] == (0, 0) else k[:3] if not k[3] else k)) + ')'
  def __eq__(self, o): return isinstance(o, m__time) and self._key() == o._key()
  def __lt__(self, o): return self._key() < o._key()
  def __le__(self, o): return self._key() <= o._key()
  def __gt__(self, o): return self._key() > o._key()
  def __ge__(self, o): return self._key() >= o._key()
  def __hash__(self): return hash(self._key())
  @staticmethod
  def fromisoformat(s)
    m = re.fullmatch(r'(\d\d):?(\d\d)(?::?(\d\d)(?:\.(\d{3,6}))?)?', s)
    if not m: raise ValueError('Invalid isoformat string: ' + repr(s))
    m__time(int(m[1]), int(m[2]), int(m[3] or 0), int((m[4] or '0').ljust(6, '0')))
class m__datetime(m__date)
  def __init__(self, year, month, day, hour=0, minute=0, second=0, microsecond=0)
    super().__init__(year, month, day)
    m__in('hour', hour, 0, 23); m__in('minute', minute, 0, 59); m__in('second', second, 0, 59); m__in('microsecond', microsecond, 0, 999999)
    self.hour = hour; self.minute = minute; self.second = second; self.microsecond = microsecond
    self._u = ((self._n * 24 + hour) * 60 + minute) * 60000000 + second * 1000000 + microsecond
  def _all(self): return (self.year, self.month, self.day, self.hour, self.minute, self.second, self.microsecond)
  def _key(self): return self._u
  def date(self): return m__date(self.year, self.month, self.day)
  def time(self): return m__time(self.hour, self.minute, self.second, self.microsecond)
  def timestamp(self): return self._u / 1000000 - 62135683200.0
  def isoformat(self, sep='T', timespec='auto')
    d = m__date.isoformat(self) + sep
    d + (m__clock(self.hour, self.minute, self.second, self.microsecond) if timespec == 'auto' else m__clock(self.hour, self.minute, self.second, 0)[:{'hours': 2, 'minutes': 5}.get(timespec, 8)])
  def replace(self, year=None, month=None, day=None, hour=None, minute=None, second=None, microsecond=None)
    m__datetime(*[a if b is None else b for a, b in zip(self._all(), (year, month, day, hour, minute, second, microsecond))])
  def __str__(self): return self.isoformat(' ')
  def __repr__(self)
    a = list(self._all())
    while len(a) > 5 and a[-1] == 0: a.pop()
    'datetime.datetime(' + ', '.join(map(str, a)) + ')'
  def __add__(self, o)
    if not isinstance(o, m__timedelta): m__wrong('+', self, o)
    m__fromus(self._u + o._u)
  def __sub__(self, o)
    if isinstance(o, m__timedelta): return m__fromus(self._u - o._u)
    if type(o) != type(self): m__wrong('-', self, o)
    m__timedelta(microseconds=self._u - o._u)
  @staticmethod
  def combine(d, t): return m__datetime(d.year, d.month, d.day, t.hour, t.minute, t.second, t.microsecond)
  @staticmethod
  def fromisoformat(s)
    if len(s) < 11: return m__datetime.combine(m__date.fromisoformat(s), m__time())
    m__datetime.combine(m__date.fromisoformat(s[:10]), m__time.fromisoformat(s[11:]))
  @staticmethod
  def fromordinal(n): return m__fromus(n * 86400000000)
  @staticmethod
  def fromtimestamp(t): return m__fromus(round(t * 1000000) + 62135683200000000)
  @staticmethod
  def now(): return m__datetime.fromtimestamp(time.time())
  @staticmethod
  def today(): return m__datetime.now()
  @staticmethod
  def strptime(s, f)
    e = {'Y': r'(\d{4})', 'm': r'(1[0-2]|0?[1-9])', 'd': r'(3[01]|[12]\d|0?[1-9]| [1-9])', 'H': r'(2[0-3]|[01]\d|\d)', 'I': r'(1[0-2]|0?[1-9])', 'M': r'([0-5]\d|\d)', 'S': r'([0-5]\d|\d)', 'f': r'(\d{1,6})', 'y': r'(\d\d)', 'j': r'(\d{1,3})', 'p': '([AaPp][Mm])', 'B': '(' + '|'.join(m__MON) + ')', 'b': '(' + '|'.join([x[:3] for x in m__MON]) + ')', 'A': '(' + '|'.join(m__WDS) + ')', 'a': '(' + '|'.join([x[:3] for x in m__WDS]) + ')'}
    g = f.replace('%F', '%Y-%m-%d').replace('%T', '%H:%M:%S')
    ks = re.findall('%([a-zA-Z])', g)
    p = ''.join([e.get(x[1], re.escape(x[1])) if x[0] == '%' and len(x) == 2 else r'\s+' if x.isspace() else re.escape(x) for x in re.findall(r'%.|\s+|[^%\s]+', g)])
    m = re.match(p, s, re.I)
    if not m: raise ValueError('time data ' + repr(s) + ' does not match format ' + repr(f))
    if m.end() < len(s): raise ValueError('unconverted data remains: ' + s[m.end():])
    v = dict(zip(ks, m.groups()))
    y = int(v.get('Y', 1900))
    if 'y' in v: y = int(v['y']) + (2000 if int(v['y']) < 69 else 1900)
    mo = int(v.get('m', 1))
    for k in 'Bb'
      if k in v: mo = [x[:3].lower() for x in m__MON].index(v[k][:3].lower()) + 1
    h = int(v.get('H', 0))
    if 'I' in v: h = int(v['I']) % 12 + (12 if v.get('p', 'am').lower() == 'pm' else 0)
    d = m__datetime(y, mo, int(v.get('d', 1)), h, int(v.get('M', 0)), int(v.get('S', 0)), int(v.get('f', '0').ljust(6, '0')))
    d + m__timedelta(int(v['j']) - 1) if 'j' in v else d
m__fromus(u)
  if not 86400000000 <= u < 315537984000000000 + 86400000000: raise OverflowError('date value out of range')
  y, m, d = m__ymd(u // 86400000000)
  s = u // 1000000 % 86400
  m__datetime(y, m, d, s // 3600, s // 60 % 60, s % 60, u % 1000000)
