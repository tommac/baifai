# BAIFAI, short form

Python without commas, `def` and `return`, compiled and about as fast: blanks separate arguments, list items, and keys and values. `f(` and `xs[` have no blank, and `f(a -b)` has two arguments, `f(a - b)` one.

```
!b shop                              # name of the program; a comment
rec Item name price stock            # a record: Item("pen" 120 4), it.price
one Tree = Leaf n | Node a b         # a tree: Leaf(1), taken apart with match
TAX = {"food" 7 "tool" 20}           # a constant
gross(price kind) = price + price * TAX[kind] // 100
parse(s)                             # "pen:3 ink:10 ?" to {"ink" 10 "pen" 3}
  d = {}
  for s.split()                      # without a name: it, and its fields are names
    m = re.fullmatch(r"([a-z]+):(\d+)" it)
    if m: d[m[1]] += int(m[2])       # a missing key counts as 0, "" or []
  d                                  # the last expression is the value
buy(items name count=1)
  for items
    need stock >= count or it.name != name "only {stock} of {it.name}"
    if it.name == name: it.stock -= count
    emit it                          # the function's value is the list of all emits
near(links a b)                      # fewest steps from a to b
  q = [(a 0)]; seen = {a}
  for x, n in q                      # sees what is added to q
    if x == b: return n
    for y in links.get(x [])
      if y not in seen: seen.add(y); q += (y n + 1)
  none
till(events)
  cash = {}; last = 0
  for i (act who n) in enumerate(events 1)
    need n >= last and who           # the text may be left out
    last = n
    emit match act                   # a block gives its value to `emit`, `say`, `x =` or `x +=`
      "in" "gift"
        cash[who] += n
        "{i}: {who} has {cash[who]}"
      "out": "{i}: too much" if cash.get(who 0) < n else "{i}: ok"
      else: "{i}: what is {act}?"
top(sales least)                     # {name amount} to rows, the largest first, and a total
  r = [(k v "high" if v > 9 else "low") for (k v) in sort(sales.items() -.1 .0) if v >= least]
  r + [("total" sum(r .1) "")]
report(rows)
  for (k v w) in rows: say "{k:<6}{v} {w}"     # the function's value is the text of all lines
depth(t)
  match t
    Leaf n: 0
    Node a b: 1 + max(depth(a) depth(b))

show (gross(100 "food") parse("pen:3") buy([Item("pen" 120 4)] "pen") near({"a" ["b"]} "a" "b") till([("in" "al" 5)]) report(top({"a" 5} 2)) depth(Node(Leaf(1) Leaf(2))))
```

- **The calls in `show` give the types**, so write none; what no `show` reaches isn't compiled. One `show` with one tiny call of each main function is the whole check: `b` then makes up calls like these itself, from the program's own words and numbers, and prints those that show something new, failures too. Lists, map values and branches hold one type; `(a b)` is a tuple with parts `.0 .1`; everything may be `none`.
- **No exceptions.** A failed `need`, `fail "text"`, a missing key or place or a division by zero fails the caller too, up to the `show`.
- **Only variables change, never values.** `p.x = 1`, `m[k] += 1`, `xs += x` (one element) and Python's methods that change a list, set or map. `b = a` copies. The caller doesn't see changes to a parameter: give it back.
- **List functions** take a list, set, map (its keys) or text, then an expression over `it`: `map(xs e)`, `keep(xs cond)`, `all any count(xs cond)`, `sum min max(xs e)`, `sort(xs key key)`, `dict(xs key value)`, `group(xs key)` lists by key. `.0` is `it.0`. Name the element where they nest, or take it apart: `map(xs x: keep(ys it > x))`, `sum(ps (a n): n)`.
- **All else is as in Python**: functions and methods, comprehensions, `re.` functions (`m[1]` is a group), `"{n:>8,}"`, slices, `a if c else b`, `x or y`. Sets and maps are in ascending order. There are no floats, classes, `try`, imports, or functions as values.
- **Beyond Python**: `find(xs x)` gives -1 if absent, `flat(xss)`, `tokens(text "<= ->")`, `1..n` includes n, `0..<n` doesn't, `do n: ...` repeats, `(1 2) + (3 4)` is `(4 6)`.

Begin with the command that writes the file: no plan, no draft, no check in your head. `b` names a mistake in one line, and a repair costs less than doubt. Nobody reads the code: no comments, short names, dense lines, each rule stated once.
