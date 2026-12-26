!b r
f(n) = need(n > 5 "too small")
xs = [1 2 3]
d = {"a": 1}
two(v)
  a b = v
  a
spin(n) = spin(n + 1)
? xs[7] fails "no place 7"  # true
? xs[7] fails "no place 8"  # false
? xs[7] fails "IndexError"  # without types
? d["b"] fails "no key 'b'"  # true
? d["b"] fails "no key 'c'"  # false
? d["b"] fails "KeyError: 'b'"  # without types
? two([1 2 3]) fails "3 values for 2 names"  # true
? two([1 2 3]) fails "4 values for 2 names"  # false
? two([1]) fails "1 values for 2 names"  # true
? two([1]) fails "2 values for 2 names"  # false
? spin(1) fails "too deep"  # true
? spin(1) fails "zzz"  # false
? 1 // 0 fails "a division by zero"  # true
? 1 // 0 fails "no key"  # false
? int("x") fails "not a number: 'x'"  # true
? int("x") fails "not a number: 'y'"  # false
? f(1) fails "too small"  # true
? f(1) fails "too big"  # false
? f(9) fails  # false
? xs[7] fails "line 28: no place 7"  # true
? xs[7] fails "line 28: no place 7"  # false
