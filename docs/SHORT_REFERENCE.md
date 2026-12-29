# BAIFAI, short form: reference

[One page](SHORT.md) is enough to write it. This says what else a program may use, for those who read one. Blanks separate arguments, list items and the entries of maps. `f(` and `xs[` have no blank, and `f(a -b)` has two arguments, `f(a - b)` one. In a function in Python's spelling (`def` and a colon) blanks mean what they mean in Python: `f(a -b)` has one argument, `xs [0]` and `f (x)` are what they are without the blank, and a backslash at the end of a line goes on with the next. A last line without `return` is the function's value, but a function whose first line ends with a colon, `def f(x):`, gives `none` there, as in Python; `def f(x) = x + 1`, and `def f(x)` without a colon, give the value.

```
rec Item name price stock            # a record: Item("pen" 120 4), it.price
rec Dir name subs                    # its parts may hold others of its kind, or none
one Tree = Leaf n | Node a b         # one of several forms: Leaf(1), taken apart with match
TAX = {"food": 7 "tool": 20}         # a constant
gross(price kind) = price + price * TAX[kind] // 100
parse(s)                             # "pen:3 ink:10 ?" to {"ink": 10 "pen": 3}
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
      if y not in seen: seen.add(y); q.append((y n + 1))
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
top(sales least)                     # {name: amount} to rows, the largest first, and a total
  r = [(k v "high" if v > 9 else "low") for (k v) in sort(sales.items() -.1 .0) if v >= least]
  r + [("total" sum(r .1) "")]
report(rows)
  for (k v w) in rows: say "{k:<6}{v} {w}"     # the function's value is the text of all lines
depth(t)
  match t
    Leaf n: 0
    Node a b: 1 + max(depth(a) depth(b))
size(d) = 1 + sum(d.subs size(it))
```

- **Types are found from the use of values**, so write none. **A file holds functions only, no calls and no tests**: `b` calls each function itself with values made from the program's own words and numbers, and prints the calls that show something new, failures too. That is the whole check. Where types can't be found, the program runs without them, as Python would, and calls nothing itself: end it with lines like `show f(2)`. With types, lists, map values and branches hold one type; `(a b)` is a tuple with parts `.0 .1`; everything may be `none`.
- **Failures.** A failed `need`, `fail "text"`, a missing key or place or a division by zero fails the caller too, unless a `try` catches it. In a test, `? f(1) fails "text"` holds only if the failure says that text. `no key 'b'`, `no place 7`, `3 values for 2 names` and `a division by zero` hold with and without types; Python's words, such as `KeyError: 'b'`, only without.
- **Changes** as in Python: `p.x = 1`, `m[k] += 1`, methods; where nothing stands at `k`, `m[k] += 1` starts at 0, `""` or `[]` in the short spelling, but fails in Python's unless `m` is a `defaultdict` or `Counter`, and `m[k].append(x)` fails in both; `xs += ys` adds the elements of a list, a text, a tuple; one number or record is one element. A function that changes a parameter changes it for the caller. So does a change through a second name: `b = a`, `x = xs[0]`, `for x in xs`.
- **List functions** take a list, set, map (its keys) or text, then an expression over `it`: `map(xs e)`, `keep(xs cond)`, `all any count(xs cond)`, `sum min max(xs e)`, `sort(xs key key)`, `dict(xs key value)`, `group(xs key)` lists by key. `.0` is `it.0`. Name the element where they nest, or take it apart: `map(xs x: keep(ys it > x))`, `sum(ps (a n): n)`.
- **All else is as in Python**: functions and methods, those of `itertools` too, comprehensions, `re.` functions (`m[1]` is a group), `"{n:>8,}"`, slices, `a if c else b`, `x or y`. Maps keep the order of insertion, sets are in ascending order. A function takes a function by its name or as a `lambda`. Floats, classes, `try`, imports, functions in lists and maps and values of mixed types work too, without types.
- **Classes** mean what they mean in Python, or are refused with their line: the order of base classes, `super()`, properties, `classmethod`, `staticmethod`, descriptors, `__slots__`, operators and other `__..__` methods, keys by a class's own `__hash__` and `__eq__`, `dataclass`, `namedtuple`, `Enum` and its kinds, `ABC`, `total_ordering`, `cached_property`, `raise .. from`. Refused so far: a class that comes from `dict`, `list`, `str`, `int` or another class of the language but failures and those of `enum` and `typing`; a metaclass other than `ABCMeta`; `__del__`, `__getattribute__`, `__class_getitem__`; `__dict__` and `__bases__` of a class; `InitVar`. Classes run without types only. A class that counts the calls of its `__eq__` may count more than in Python.
- **`.5`** is a number behind a comma and wherever nothing binds `it`; elsewhere `.0` is `it.0`, so write `map(xs it * 0.5)`.
- **Texts** show the values in their braces, with `f` or without. Without `f`, braces that hold no value stay as they are, as in Python: `"{"`, `"{}"`, `'{"a": 1}'`, `"a{2,3}"`, `"{{"`, and names that nothing binds. `r".."` holds none. `"a" "b"` are two values, but one text behind a single name, `x = "a" "b"`. A function in Python's spelling (`def` and a colon) is read as Python reads it: texts side by side are one, only `f` makes a text show values, and without `return` it gives none, whatever its last line is. Each function and each method is read by its own spelling, so a file may hold both. A file without functions doesn't show its spelling, so what the two read differently is refused there.
- **Functions in place**: `lambda x: x + 1`, `x->x + 1`, `(a b)->a + b`, `()->5`. `{k v for ..}` is `{k: v for ..}`.
- **Names of your own** come first: a program that makes a function `need`, `fail`, `say`, `emit`, `show` or `print` calls that one, `need(c m)`. Only `not`, `yield` and `it` can't name a function.
- **A name that a function gives a value** belongs to that function from its first line to its last, as in Python, also where something of that name stands outside: `total = total(xs)`, `max = max(xs)` and `n = n + 1` fail there, and so does `n` behind `if c: n = 1` where `c` doesn't hold. Take another name, or say `global n`. Only `n += 1` in the short spelling changes the `n` outside.
- **Modules** are there without types, imported or not, and answer as Python's do: `math`, `statistics`, `json`, `datetime`, `calendar`, `textwrap`, `fractions`, `decimal`, `re`, `random`, `itertools`, `functools`, `collections`, `heapq`, `bisect`, `operator`, `string`, `enum`, `contextlib`, `hashlib`, `difflib`, `fnmatch`, `colorsys`, `urllib.parse`, `os.path`, and of `io` its `StringIO`, which `print(.., file=f)` writes to. `mean(xs)`, `log(x)`, `date(2024 1 31)`, `Decimal("0.1")` need no name before them. `bytes` and `bytearray` are there without types, `b"\x00a"`, `t.encode()`, `n.to_bytes(4, "big")` and `h.digest()` included; patterns work on text only, so decode first.
- **Characters beyond a to z** are letters, digits and blanks where Python has them so, in methods and in patterns (`\w \d \s \b`, `(?i)`). Patterns look around with `(?= (?! (?<= (?<!`, with groups inside only if they are `(?:..)`.
- **Generators and iterators** are Python's in Python's spelling (`def` and a colon, or a line that only Python's spelling has): a generator runs as far as its values are asked for, with `next`, `send`, `throw`, `close` and `yield from`; `zip`, `map`, `filter`, `enumerate`, `reversed`, `iter`, `(.. for ..)` and the functions of `itertools` give their values once; `keys()`, `values()` and `items()` are views that follow the map. In the short spelling these functions give lists, and what goes through a generator still asks for one value at a time. Refused: a generator that is left standing inside `finally`, `with` or an `except` for `GeneratorExit` when the program ends (`close()` it), a `yield` in a `lambda` or deep inside an expression, `values() == values()`. With types there are lists only, so a program in Python's spelling that keeps an iterator or view, or has a generator, runs without types. `contextlib` has `contextmanager`, `suppress`, `closing`, `nullcontext`.
- **With types a list, map or record is a value**, not a place that several names lead to. What Python would answer differently is refused with types and runs without them: right, only slower. That is a loop that changes what it goes through, as in `for x in xs: xs.remove(x)` (it keeps its types if it only adds to the end of the list, gives the current place a new value, or leaves with `break` or `return` right after the change); one list or map under two names or in two places, as after `a = g[0]`, `d[k] = xs`, `[[0] * n] * n` or `dict.fromkeys(ks, [])`, if it is changed later, the other one is still read, and the change can't be written as one to the first; a function that changes a list or map from outside of it, `memo[n] = r`: hand it over as a parameter, or use `@cache`. Types don't always tell a `defaultdict` or `Counter` from a plain map either: where such a program misses a key with types, `no key 'b'`, it runs again without them.
- **`raise` alone** raises the failure again whose `except` runs in the same function; anywhere else it is refused.
- **A `def` of a name that is given a value more than once** at the edge takes effect at its place, as in Python; any other function is there from the start.
- **Without types** a program runs first, with its own `show` lines, and only if it takes more than 30 million steps (values stored, calls), which don't hang on the speed of the computer, are its types found and used. Whole numbers have any size; with types they have 62 bits, and a program that needs more runs without them. Without types a function may call itself 100,000 deep; in a file with `def` it is 1,000, as in Python, until `sys.setrecursionlimit` says otherwise. `random` is there too. `show a b` may stand anywhere, in a function or loop too. `f(a b) a + b` in one line needs no `=`. A value alone at the end of an `if`, `else`, `except` or arm with more lines behind it is what the function gives, as if `return` stood there; a call there is only made. Statements, `show` lines and tests run one after the other, as in Python; one that needs a value from further down waits for the end. A `show` line that can't be read or names something unknown costs only itself: `fails: ..`, and the others still print.
- **The meaning that a program was written for** has a number. There is one so far, 1, that of BAIFAI 2.2.0 and later. The first line can say it, `!b1` or `!b1 NAME`, and a program without a number is of meaning 1, now and later. The number goes up when a right program would give something else, and from then on a new program begins with `!b2`. A compiler refuses a program of another meaning than its own, in every command, and says which it has: nothing is ever read with a meaning it wasn't written for. 2.2.0 itself doesn't know the number yet, so leave it out there.
- **Parts of a program**: `b FILE.b NAME ..` prints these functions, classes or values, what they use, directly or not, and who uses them, so that a change needs no reading of the whole. `K.m` is the method `m` of the class `K`. Functions on stdin take the place of those of the same name, and new ones are added; `b` says `replaced f (-1 +3), added g`. Where a program gives a name a value at several places, one that is given back takes the place of the last, which is the one that holds. If a part would mean something else beside the others, because of its spelling, nothing is changed and `b` says so. A class that is given back with some of its methods keeps the others, and `class K` alone keeps its bases and decorators. `b FILE.b 'f(1 2)' < NEW` then prints the value of the call; a call may be statements too, `'x = g(1); show f(x)'`. `show` lines among the functions run once and aren't kept.
- **Beyond Python**: `find(xs x)` gives -1 if absent, `flat(xss)`, `tokens(text "<= ->")`, `1..n` includes n, `0..<n` doesn't, `do n: ...` repeats.
