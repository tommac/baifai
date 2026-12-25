# BAIFAI, short form

Like Python, with these differences. Blanks separate arguments, list items, and keys and values. A two-sided operator has a blank on both sides; `f(`, `xs[` and a leading `-` have none, so `f(a -b)` has two arguments.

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
depth(t)
  match t
    Leaf n: 0
    Node a b: 1 + max(depth(a) depth(b))
words_by_size(text)
  sizes = {}
  for w in words(text): sizes[len(w)] += [w] ; a missing key counts as 0, "" or []
  sizes
first_over(xs limit)
  i = 0
  while i < len(xs)
    if xs[i] > limit: ret i          ; ret leaves the function
    i += 1
  none

ITEMS = [Item("pen" 120 4) Item("ink" 300 0)]
? gross(100) == 120                  ; a test
? sum(ITEMS price * stock) == 480
? map(buy(ITEMS "pen" 3) stock) == [1 0]
? buy(ITEMS "ink") fails "only 0"    ; the failure's text contains this
? report(ITEMS) == "1. pen\n2. ink"
? depth(Node(Leaf(1) Node(Leaf(2) Leaf(3)))) == 2
? words_by_size("a bc d") == {1 ["a" "d"] 2 ["bc"]}
? first_over([1 5] 9) == none
? sort(ITEMS -price name)[0].name == "ink"
```

- **Tests give the types.** Write none. A function that no test reaches is an error. Lists, map values and branches hold one type; `(a b)` is a tuple with parts `.0 .1`; any type but its own may be `none`.
- **No exceptions.** A failed `need COND "text"`, a missing key or place, `min` of nothing or a division by zero fails the caller too, up to the test.
- **Values never change in place**, only variables do: `p.x = 1`, `m[k] += 1`, `x = pop(xs)` (last), `pop(xs 0)`. A parameter you change stays the same for the caller: return it. `xs += x` adds one element, `xs += ys` joins.
- **List functions** take a list, set, map (its keys) or text, then an expression over `it`: `map(xs e)`, `keep(xs cond)`, `all` `any` `count(xs cond)`, `sum` `min` `max` `unique(xs e)`, `sort(xs key key)`, `index(xs key value)` a map, `group(xs key)` lists by key. In an expression `.0` is `it.0`. Name the element to nest: `map(xs x: keep(ys it > x))`.
- **Others**: len set(xs) join(xs sep) str int abs get(m k default) keys vals pairs del(m k) zip rev first last flat find(xs x) (-1 if absent) replace split words lines trim upper lower starts ends pad(text width) (left; negative: right) alpha digits ord chr tokens(text "<= ->") product(xs n). Also as `x.f(y)`.
- `1..n` includes n, `0..<n` doesn't. `do n: ...` repeats. `xs[a:b]`, `xs[-1]`, `a if c else b`, `x in xs`, `0 <= x < n`, `and or not`, `//` and `%` as in Python. Tuples add by part. `xs + ys`, `xs * n`; sets and maps `+` and `-`. Sets and maps are in ascending order. No floats, classes, `lambda`, `break`, `continue` or functions as values.
