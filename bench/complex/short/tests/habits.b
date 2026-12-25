!b habits
# what agents write from habit
rec Seat name row
pre(k w) = f"{k:>{w}}!" + f"x"
name_f(k f) = [f"{k}" f]
rows(r) = "/".join(f"{k} {v}" for (k v) in sorted(r.items()))
all_of(a b) = [0 *a 9 *b]
letters(s) = [*s "."]
over(a) = {**a, "z": 9}
under(a b) = {"z" 1 **a **b}
one_set(a b) = {*a *b 7}
times(a b) = [a*b a * b]
either(a b)
  if a or b: "y"
  else: "n"
neither(a b) = 1 if not (a or b) else 2
until(a b)
  while a and len(b) < 3: b += "x"
  b
mixed(a b) = "both" if a and b and not (a == "x" or len(b) > 2) else "no"
twice(xs)
  out = []
  for x in xs: out += [x] * 2
  out
pairs(xs)
  out = []
  for x in xs: out += [(x y) for y in xs] if x > 0 else []
  out
copy(m)
  d = dict(m)
  d["a"] = 1
  (d m)
fresh()
  d = dict()
  d["a"] = 1
  d
of_pairs(p) = dict(p)
seat(taken r) = [t.name for t in taken if t.row == r]
fill(names)
  taken = []
  for n in names
    s = seat(taken len(n))
    if not s: taken.append(Seat(n len(n)))
  [(t.name t.row) for t in taken]
? pre("a" 3) == "  a!x"
? name_f("a" "b") == ["a" "b"]
? rows({"b": 2 "a": 1}) == "a 1/b 2"
? all_of([1 2] [3]) == [0 1 2 9 3]
? letters("ab") == ["a" "b" "."]
? over({"x": 1 "z": 2}) == {"x": 1 "z": 9}
? under({"x": 1} {"z": 5}) == {"x": 1 "z": 5}
? one_set([1 1] [2]) == {1 2 7}
? times(2 3) == [6 6]
? either("" [1]) == "y"
? either("" []) == "n"
? either("x" []) == "y"
? neither("" []) == 1
? neither("" [1]) == 2
? until([1] "") == "xxx"
? until([] "") == ""
? mixed("a" [1]) == "both"
? mixed("x" [1]) == "no"
? mixed("a" []) == "no"
? twice([1 2]) == [1 1 2 2]
? pairs([1 0]) == [(1 1) (1 0)]
? copy({"b": 2}) == ({"a": 1 "b": 2} {"b": 2})
? fresh() == {"a": 1}
? of_pairs([("b" 1) ("a" 2)]) == {"a": 2 "b": 1}
? fill(["ab" "cd" "e"]) == [("ab" 2) ("e" 1)]
