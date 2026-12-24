# BAIFAI, short form

Read it as Python without commas: blanks separate arguments, list items, and keys and values. `f(` and `xs[` have no blank, and `f(a -b)` has two arguments, `f(a - b)` one.

```
!b shop                              ; name of the program; a comment
rec Item name price stock            ; a record: Item("pen" 120 4), it.price
one Tree = Leaf n | Node a b         ; a tree: Leaf(1), taken apart with match
TAX = {"food" 7 "tool" 20}           ; a constant

gross(price kind) = price + price * TAX[kind] // 100

buy(items name count=1)              ; the last expression is the value
  for items                          ; without a name: it, and its fields are names
    need stock >= count or it.name != name "only {stock} of {it.name}"
    if it.name == name: it.stock -= count
    emit it                          ; the function's value is the list of all emits
till(events)
  cash = {}
  for i (act who n) in enumerate(events 1)     ; elements taken apart; over a map: key and value
    need n > 0 and who               ; the text may be left out
    emit match act                   ; a block gives its value to `emit`, `say`, `x =` or `x +=`
      "in" "gift"
        cash[who] += n               ; a missing key counts as 0, "" or []
        "{i}: {who} has {cash[who]}"
      "out"
        if cash.get(who 0) < n: "{i}: too much"
        else
          cash[who] -= n
          "{i}: ok"
      else: "{i}: what is {act}?"
top(sales least)                     ; {name amount} to rows, the largest first, and a total
  r = map(sort(keep(pairs(sales) .1 >= least) -.1 .0) (k v): (k v "high" if v > 9 else "low"))
  r + [("total" sum(r .1) "")]
report(rows)
  for (k v w) in rows: say "{pad(k -6)}{v} {w}"     ; the function's value is the text of all lines
depth(t)
  match t
    Leaf n: 0
    Node a b: 1 + max(depth(a) depth(b))
climb(up x)                          ; {child parent}
  path = []
  while x != none
    path += x                        ; adds one element
    x = up.get(x)
  path

ITEMS = [Item("pen" 120 4) Item("ink" 300 0)]
show gross(100 "food")               ; a check: prints 107
show till([("in" "al" 5) ("out" "al" 7) ("out" "al" 5) ("x" "al" 1)])
show (sum(ITEMS price * stock) map(buy(ITEMS "pen" 3) stock) report(top({"a" 5 "b" 12 "c" 1} 2)))
show buy(ITEMS "ink")                ; prints fails: only 0 of ink
show (depth(Node(Leaf(1) Leaf(2))) climb({1 2 2 3} 1))
```

- **The calls in `show` give the types**, so write none. A function that no `show` reaches isn't compiled. (`? f(1) == 2` and `? f(0) fails "text"` are lasting tests, only for a program that asks for them.) Lists, map values and branches hold one type; `(a b)` is a tuple with parts `.0 .1`; everything may be `none`.
- **No exceptions.** A failed `need`, a missing key or place, `min` of nothing or a division by zero fails the caller too, up to the `show`, and so does `fail "text"`. `return x` leaves a function early.
- **Only variables change, never values.** `p.x = 1`, `m[k] += 1`, `xs += x` (one element, also `xs += [x]`; `xs += ys` joins lists of one type), `x = pop(xs)` (last), `pop(xs i)`, `pop(m k)`, `del(m k)`, `remove(xs x)`, `sort(xs)`. `b = a` copies: a change of `b` leaves `a` alone. The caller doesn't see changes to a parameter: give it back.
- **List functions** take a list, set, map (its keys) or text, then an expression over `it`: `map(xs e)`, `keep(xs cond)`, `all any count(xs cond)`, `sum min max unique(xs e)`, `sort(xs key key)`, `dict(xs key value)`, `group(xs key)` lists by key. `.0` is `it.0`. Name the element where they nest, or take it apart: `map(xs x: keep(ys it > x))`, `sum(ps (a n): n)`, `keep(m k v: v > 0)` a smaller map.
- **Others**: len set(xs) join(xs sep) str int abs min(a b) max(a b) get(m k default) keys vals pairs zip rev first last flat find(xs x) (-1 if absent) index(xs x) (or fails) replace split words lines trim upper lower starts ends pad(text width) (left; negative: right) alpha digits alnum (ASCII; false for "") ord chr tokens(text "<= ->") product(xs n). Also as `x.f(y)`. Python's names for these work too.
- As in Python: `//` `%`, slices, `a if c else b`, `x or y`, `in`, `not in`, `0 <= x < n`, empty and 0 are false, `xs + ys`, `xs * n`, order of tuples and lists. `1..n` includes n, `0..<n` doesn't. `do n: ...` repeats. Tuples add by part; sets and maps have `+` and `-` and are in ascending order. No floats, classes, `break`, `continue` or functions as values.

Begin with the command that writes the file: no plan, no draft, no check in your head. `b` names a mistake in one line, and a repair costs less than doubt. Nobody reads the code: no comments, short names, dense lines, each rule stated once. The compiler checks names, types, numbers of arguments and missing cases, so one short `show` line for each main function is enough.
