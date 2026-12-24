# BAIFAI, short form

Read it as Python without commas: blanks separate arguments, list items, and keys and values. A two-sided operator has a blank on both sides; `f(`, `xs[` and a leading `-` have none, so `f(a -b)` has two arguments.

```
!b shop                              ; name of the program; a comment
rec Item name price stock            ; a record: Item("pen" 120 4), it.price
one Tree = Leaf n | Node a b         ; a tree: Leaf(1), taken apart with match
VAT = 20                             ; a constant

gross(price) = price + price * VAT // 100

buy(items name count=1)              ; the last expression is the value
  for items                          ; without a name: it, and its fields are names
    need stock >= count or it.name != name "only {stock} of {it.name}"
    if it.name == name: it.stock -= count
    emit it                          ; the function's value is the list of all emits
report(items)
  for i x in items                   ; place and element; over a map: key and value
    say "{i + 1}. {x.name}"          ; the function's value is the text of all lines
total(orders)
  t = 0
  for (id lines) in orders           ; brackets take a tuple apart
    for name price n in lines: t += price * n     ; three names do so too
  t
depth(t)
  match t
    Leaf n: 0
    Node a b: 1 + max(depth(a) depth(b))
by_size(text)
  sizes = {}
  for w in words(text): sizes[len(w)] += [w]      ; a missing key counts as 0, "" or []
  sizes
climb(up x)                          ; {child parent}
  path = []
  while x != none
    path += x                        ; adds one element
    x = up.get(x)
  path

ITEMS = [Item("pen" 120 4) Item("ink" 300 0)]
show gross(100)                      ; prints the value: 120
? sum(ITEMS price * stock) == 480    ; a test
? buy(ITEMS "ink") fails "only 0"    ; the failure's text contains this
? map(buy(ITEMS "pen" 3) stock) == [1 0]
? report(ITEMS) == "1. pen\n2. ink"
? total([(7 [("pen" 120 2) ("ink" 300 1)])]) == 540
? depth(Node(Leaf(1) Node(Leaf(2) Leaf(3)))) == 2
? by_size("a bc d") == {1 ["a" "d"] 2 ["bc"]}
? climb({1 2 2 3} 1) == [1 2 3]
```

- **Calls in tests give the types**, so write none. A function that no `?` or `show` reaches isn't compiled. Lists, map values and branches hold one type; `(a b)` is a tuple with parts `.0 .1`; everything may be `none`.
- **No exceptions.** A failed `need COND "text"`, a missing key or place, `min` of nothing or a division by zero fails the caller too, up to the test. `return x` leaves a function early.
- **Only variables change, never values.** `p.x = 1`, `m[k] += 1`, `xs += x` (one element, also `xs += [x]`; `xs += ys` joins lists of one type), `x = pop(xs)` (last), `pop(xs i)`, `pop(m k)`, `del(m k)`, `sort(xs)`. The caller doesn't see changes to a parameter: give it back.
- **List functions** take a list, set, map (its keys) or text, then an expression over `it`: `map(xs e)`, `keep(xs cond)`, `all any count(xs cond)`, `sum min max unique(xs e)`, `sort(xs key key)`, `dict(xs key value)` a map, `group(xs key)` lists by key. `.0` is `it.0`. Name the element where they nest, or take it apart: `map(xs x: keep(ys it > x))`, `sum(ps (a n): n)`.
- **Others**: len set(xs) join(xs sep) str int abs min(a b) max(a b) get(m k default) keys vals pairs zip rev first last flat find(xs x) (-1 if absent) index(xs x) (or fails) replace split words lines trim upper lower starts ends pad(text width) (left; negative: right) alpha digits alnum (ASCII; false for "") ord chr tokens(text "<= ->") product(xs n). Also as `x.f(y)`.
- As in Python: `//` `%`, slices, `a if c else b`, `in`, `not in`, `0 <= x < n`, `and or not`, empty and 0 are false, `xs + ys`, `xs * n`, order of tuples and lists. `1..n` includes n, `0..<n` doesn't. `do n: ...` repeats. Tuples add by part; sets and maps have `+` and `-` and are in ascending order. No floats, classes, `break`, `continue` or functions as values.

Write the program at once, without a draft or a check in your head: `b` names a mistake in one line, and a repair costs less than doubt. Nobody reads the code: no comments, short names. Check with a few `show` lines, which cost less than tests, that reach every rule.
