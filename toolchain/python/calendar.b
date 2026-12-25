m__day_name = 'Monday Tuesday Wednesday Thursday Friday Saturday Sunday'.split()
m__day_abbr = [d[:3] for d in m__day_name]
m__month_name = [''] + 'January February March April May June July August September October November December'.split()
m__month_abbr = [m[:3] for m in m__month_name]
m__MONDAY, m__TUESDAY, m__WEDNESDAY, m__THURSDAY, m__FRIDAY, m__SATURDAY, m__SUNDAY = range(7)
m__isleap(y) = y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)
m__leapdays(a, b) = (b - 1) // 4 - (b - 1) // 100 + (b - 1) // 400 - ((a - 1) // 4 - (a - 1) // 100 + (a - 1) // 400)
m__mdays(y, m) = 29 if m == 2 and m__isleap(y) else [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
m__weekday(y, m, d)
  k = y - 1
  (k * 365 + k // 4 - k // 100 + k // 400 + sum([m__mdays(y, i) for i in range(1, m)]) + d + 6) % 7
m__monthrange(y, m)
  if not 1 <= m <= 12: raise ValueError('bad month number ' + str(m) + '; must be 1-12')
  (m__weekday(y, m, 1), m__mdays(y, m))
m__monthcalendar(y, m)
  w, n = m__monthrange(y, m)
  ds = [0] * w + list(range(1, n + 1))
  ds += [0] * (-len(ds) % 7)
  [ds[i:i + 7] for i in range(0, len(ds), 7)]
