!b e
rec P name w
total(ps) = sum(ps w)
names(ps)
  out = []
  for ps: out += [name]
  out
look(m k) = m[k]
half(a b) = 10 // b + a
? total([]) == 0
? names([]) == []
? names([P("a" 1)]) == ["a"]
? total([P("a" 1) P("b" 2)]) == 3
? look({"a": 1} "b") fails "no key 'b'"
? half(1 0) fails "line 9"
? look({} "x") fails
