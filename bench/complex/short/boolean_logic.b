!b boolean_logic
one Tree = Constant on | Variable name | Not a | Two kind a b
SYMBOLS = ["<->" "->" "|" "&"]
KINDS = ["equiv" "implies" "or" "and"]

climb(ts level)
  if level == 4
    need ts "unexpected end of expression"
    t = pop(ts 0)
    if t == "!"
      a ts = climb(ts 4)
      ret (Not(a) ts)
    if t == "("
      a ts = climb(ts 0)
      need ts and ts[0] == ")" "expected )"
      ret (a ts[1:])
    if t in ["0" "1"]: ret (Constant(t == "1") ts)
    need alpha(t[0]) "expected a variable"
    ret (Variable(t) ts)
  a ts = climb(ts level + 1)
  while ts and ts[0] == SYMBOLS[level]
    b ts = climb(ts[1:] 1 if level == 1 else level + 1)
    a = Two(KINDS[level] a b)
  (a ts)

parse(text)
  tree ts = climb(tokens(text "<-> ->") 0)
  need not ts "unexpected token {ts[0]}"
  tree

variables(tree)
  match tree
    Constant on: []
    Variable name: [name]
    Not a: variables(a)
    Two kind a b: sort(set(variables(a) + variables(b)))

evaluate(tree env)
  match tree
    Constant on: on
    Variable name
      need name in env "missing variable {name}"
      env[name]
    Not a: not evaluate(a env)
    Two kind a b
      x = evaluate(a env)
      y = evaluate(b env)
      {"and": x and y "or": x or y "implies": not x or y "equiv": x == y}[kind]

truth_table(tree)
  names = variables(tree)
  for values in product([false true] len(names))
    row = zip(names values)
    emit (row evaluate(tree dict(row)))

is_tautology(tree) = all(truth_table(tree) .1)
equivalent(a b) = is_tautology(Two("equiv" a b))

simplify(tree)
  yes = Constant(true)
  no = Constant(false)
  match tree
    Not a
      a = simplify(a)
      match a
        Constant on: Constant(not on)
        Not b: b
        else: Not(a)
    Two kind a b
      a = simplify(a)
      b = simplify(b)
      if kind == "implies"
        if a == no or b == yes or a == b: ret yes
        if a == yes: ret b
        if b == no: ret simplify(Not(a))
      elif kind == "equiv"
        if a == b: ret yes
      else
        unit zero = (yes no) if kind == "and" else (no yes)
        if zero in [a b]: ret zero
        if a == unit: ret b
        if b == unit or a == b: ret a
      Two(kind a b)
    else: tree

render(tree)
  match tree
    Constant on: "1" if on else "0"
    Variable name: name
    Not a: "!" + render(a)
    Two kind a b: "({render(a)} {SYMBOLS[find(KINDS kind)]} {render(b)})"
