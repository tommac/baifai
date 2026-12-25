!b roman
V = [(1000 "M") (900 "CM") (500 "D") (400 "CD") (100 "C") (90 "XC") (50 "L") (40 "XL") (10 "X") (9 "IX") (5 "V") (4 "IV") (1 "I")]
to_roman(n)
  need 0 < n < 4000 "out of range"
  out = ""
  for (v s) in V
    while n >= v: out += s; n -= v
  out
from_roman(s)
  need s "empty"
  m = {s: v for (v s) in V if len(s) == 1}
  t = 0
  for i in range(len(s))
    need s[i] in m "bad letter {s[i]}"
    v = m[s[i]]
    t += -v if i + 1 < len(s) and s[i + 1] in m and m[s[i + 1]] > v else v
  need to_roman(t) == s "not the usual form"
  t
add(a b) = to_roman(from_roman(a) + from_roman(b))
