# BAIFAI, short form: reference

## Typed command

The standalone executable includes the short compiler, its library and the guest assembler. Plain `baifai FILE.b` and `baifai run FILE.b` use the interpreter. The notes below on automatic switching describe the checkout tool `b`.

| Command | Behavior |
|---|---|
| `baifai check FILE.b --json` | Infer types, assemble and cross-check the bytes, check completeness, run the written tests and explore calls. |
| `baifai FILE.b --json`, `baifai [run] FILE.b --typed` | The same checks. Omit `--json` from a typed command for text. |
| `baifai compile FILE.b NEW.bf --json` | Run through the written tests. Write the module only on success to an unused destination. Skip exploration. `baifai run NEW.bf` replays the assertions. |

For example, save these lines in `square.b` and run `baifai check square.b --json`.

    sq(x) = x*x
    ? sq(2) == 4
    show sq(3)

One JSON object carries `mode` (`typed`), `success`, `status`, `source_sha256`, `artifact_sha256`, `output`, `generated`, `diagnostics`, `repairs` and `proof_scope`. Check the exit code and status. A `show` expression reports an observation. If it divides by zero it can display `fails:` and still exit 0. A passing assertion elsewhere can still give `written.status` of `passed`. Use `?` for every required result. A division by zero inside an equality assertion fails the check with `E_SHORT_TEST` and no artifact. Never parse the output to decide whether a requirement passed. A digest is empty when unavailable. The artifact digest names the exact guest module even when it stays in memory.

In `schema_version` 1, use these fields to locate the first unfinished stage. `not_run` means an earlier stage or usage error prevented execution. `unknown` means no trustworthy stage information survived, for example after a fatal tool error.

| Field | Values |
|---|---|
| `lowering.status` | `complete` after type inference, assembly, byte cross-check and static checks, or `failed`, `limit`, `not_run`, `unknown`. |
| `written.status` | `passed` when at least one assertion ran and all passed, `absent` when the written run finished with zero assertions, or `failed`, `limit`, `not_run`, `unknown`. The written run includes display expressions. |
| `written.assertions` | Number of assertions emitted by the compiler, or `null` if unavailable. A stopped run may have executed fewer. Program output cannot alter this count. |
| `exploration.status` | `complete` when all scheduled calls finished, `skipped` for a successful explicit compile, or `failed`, `limit`, `not_run`, `unknown`. |
| `next_action` | Advisory only. Use `review_diagnostics` on failure. On success use `add_assertion` for zero assertions, otherwise `inspect_observations` for a check or `verify_artifact` for a compile. |

- Exit 0 means `complete`. The program type checked and the written run finished with all supplied assertions passing. A file can have zero assertions. Generated calls are observations, including possible failures. No result or safety certificate is issued.
- Exit 1 means `failed`. Use the `code`, `line`, `message` and `next_step` of each diagnostic. The line is one-based or `null` if unknown. An earlier compiler refusal can prevent the tests from running. Failed written assertions are reported together. The command never switches to untyped execution.
- Exit 2 means `usage`, including a missing source or unavailable destination. Exit 3 means `limit`. An internal compiler failure exits 101. No failure authorizes a write or a proof.

The VM allows no program I/O and checks contracts. The written run and exploration share a budget of 30 million steps with depth 1,000. The command checks the combined body and contract cost after each invocation. A limit during exploration leaves the written test report in `output` and fails the check. Even if `written.status` is `passed`, `exploration.status` of `limit` forces `success` false and exit 3. The artifact digest is empty. No partial result permits a write, proof or continuation.

The generator uses the program's calls, words and numbers. Without examples it tries to construct inputs for eligible functions. A nullary function needs one call. Each parameterized function gets 100 rounds for 1–2 targets, 16 for 3–6, 4 for 7–15 and 1 for larger groups. A group may yield several lines or no new observation. The search is finite and does not infer an expected answer from a result.

Top-level mutations and the bindings that depend on them can require a common block. For example, the two lengths below observe different points in the same update.

    values = [3]
    alias = values
    earlier = len(values)
    alias.append(2)
    ? earlier == 1
    ? len(values) == 2

An assigned result such as `x = alias.append(2)`, a change through a helper or an alias in a container can still give `E_SHORT_LOWER`. Preserve the original assertion. Dropping an assignment is safe only if its value and binding are unnecessary and all required effects still occur in order. Success covers the written and explored cases for this compiled artifact. It gives no general equivalence guarantee for mutations.

A shallow copy can retain references to the original elements. For `a = [[3]]`, `b = a[:]`, appending to `b` does not extend `a`. Appending to `b[0]` must also change `a[0]`. The same risk applies to concatenation, copying a map, and assignments within branches and loops. When the compiler cannot preserve the update it can return `E_SHORT_LOWER`. Keep the original check on the shared element.

A helper in a shared initializer can read a top-level binding outside the ordered computation or call back into that computation. A snapshot taken before a write can also read the final value through a helper. Typed lowering conservatively refuses these cases, even for some scalar results. Direct reads can retain their position in the ordered computation. Pass the required binding as an explicit argument when that preserves the original order, sharing and effects. Retest the unchanged requirement. A refusal produces no new module or successful check.

The typed wrapper evaluates the initializer block before observations. A failing unused initializer such as `x = 1 // 0` can fail the written run even with zero assertions. The count is the number of user assertions in the compiled program. An initializer contributes none. A later `? ... fails` cannot catch a failure in this block. A definition-only file still explores calls when checked.

Typed lowering refuses a class declaration, an unsupported top-level statement such as a bare `assert`, `raise` or `del`, a return from the initializer, and an initializer after a test or display whose order it cannot preserve. A fresh literal binding used only by later observations may still lower. A later function may use a fresh number or text if earlier lines mention neither the name nor a function defined after that binding. A reference from an earlier check, a rebind or a dependency on another binding prevents that exception. A function that tries to change an outer value can give its more specific type error first. This includes possible reads inside text, even without an explicit formatting prefix. Within initialization a read of a later binding, including a read through a helper, or interpolation of a shared value can also cause refusal. A name such as `class(x) = x + 2` is a function declaration. Keep the original statement and all its effects when repairing a refusal. Moving an assertion below a write can change its answer.

A typed map has a single value type. For `{"id":"a","rating":5}`, a refusal can say `int and text differ (map values at 'id' and 'rating' need one type)`. The extra detail requires the first value and the rejected value to be direct integer and text literals in either order. Their keys must be distinct text literals of 1–32 ASCII letters, digits, underscores or periods. The command keeps the refusal and never converts a map to a record. Use explicit records only when the required semantics allow them.

When the required map values are tagged alternatives, declare one type for both tags. These tags are part of the data and affect equality.

    one Value = Text s | Number n
    row() = {"name":Text("Ada"), "score":Number(1)}
    ? row()["name"] == Text("Ada")
    ? row()["score"] == Number(1)

On a rejected source, a missing closing parenthesis on a final simple call such as `show sq(2` can produce a repair. The candidate must itself compile and pass its written checks in memory. Each suggestion contains `source_sha256`, `candidate_sha256`, `change` with a zero-based byte offset and the full `candidate`. The original stays failed and unchanged. Check both digests and the intended requirement before using the candidate. The repair carries no authority to change a pinned requirement.

## Complete views

Use `baifai part FILE.b NAME ... --complete [--limit BYTES] [--source SHA256]` for the named dependency closure in one call. Without `--complete`, the concise view still lists callers and can defer deeper dependencies under `# and those`.

The first line is `# baifai SHA256` for the original UTF-8 file. The second is `# complete names` for the editor's transitive named dependencies in source order, or `# complete file` for the entire file. Methods retain their class. Shared definitions appear once and cycles stop at visited names. A complete file can include tests and top-level actions. Inspect its scope before execution. Completeness covers the editor's local name graph only. A source can still be ill-formed, use an undefined name or behave differently under dynamic lookup. Check changes against the original file and external requirements.

The optional limit counts UTF-8 bytes on standard output, including both headers. An oversized view returns exit 3, empty standard output and a diagnostic on standard error listing the omitted top-level bindings, the exact size needed and the original digest. To retry, keep the same names and replace the options following `--complete` with the arguments after `# retry`. A changed byte invalidates the source pin. A missing name or stale digest exits 1. Bad options or an unreadable file exit 2. To edit, send only the first header and changed declarations to `put`.

## Program forms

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
- **List lookup.** Without types, when `xs.index(x)` misses in a list, `str(e)` on the caught `ValueError` gives `list.index(x): x not in list` (CPython 3.14). Searching never formats a missing object to describe this error. A scalar can appear in the uncaught `show` report.
- **Failures.** A failed `need`, `fail "text"`, a missing key or place or a division by zero fails the caller too, unless a `try` catches it. In a test, `? f(1) fails "text"` holds only if the failure says that text. `no key 'b'`, `no place 7`, `3 values for 2 names` and `a division by zero` hold with and without types; Python's words, such as `KeyError: 'b'`, only without.
- **Changes** as in Python: `p.x = 1`, `m[k] += 1`, methods; where nothing stands at `k`, `m[k] += 1` starts at 0, `""` or `[]` in the short spelling, but fails in Python's unless `m` is a `defaultdict` or `Counter`, and `m[k].append(x)` fails in both; `xs += ys` adds the elements of a list, a text, a tuple; one number or record is one element. A function that changes a parameter changes it for the caller. So does a change through a second name: `b = a`, `x = xs[0]`, `for x in xs`.
- In Python spelling without types, an empty `dict`, `Counter` or `defaultdict` answers `d.pop(k, fallback)` with `fallback` before hashing `k`. With no fallback it raises `KeyError(k)`. An `OrderedDict`, a nonempty dictionary and `d.get(k)` still hash the key, so a list key raises `TypeError`.
- **List functions** take a list, set, map (its keys) or text, then an expression over `it`: `map(xs e)`, `keep(xs cond)`, `all any count(xs cond)`, `sum min max(xs e)`, `sort(xs key key)`, `dict(xs key value)`, `group(xs key)` lists by key. `.0` is `it.0`. Name the element where they nest, or take it apart: `map(xs x: keep(ys it > x))`, `sum(ps (a n): n)`.
- **All else is as in Python**: functions and methods, those of `itertools` too, comprehensions, `re.` functions (`m[1]` is a group), `"{n:>8,}"`, slices, `a if c else b`, `x or y`. Maps keep the order of insertion, sets are in ascending order. A function takes a function by its name or as a `lambda`. Floats, classes, `try`, imports, functions in lists and maps and values of mixed types work too, without types.
- **Classes** mean what they mean in Python, or are refused with their line: the order of base classes, `super()`, properties, `classmethod`, `staticmethod`, descriptors, `__slots__`, operators and other `__..__` methods, keys by a class's own `__hash__` and `__eq__`, `dataclass`, `namedtuple`, `Enum` and its kinds, `ABC`, `total_ordering`, `cached_property`, `raise .. from`. Refused so far: a class that comes from `dict`, `list`, `str`, `int` or another class of the language but failures and those of `enum` and `typing`; a metaclass other than `ABCMeta`; `__del__`, `__getattribute__`, `__class_getitem__`; `__dict__` and `__bases__` of a class; `InitVar`. Classes run without types only. A class that counts the calls of its `__eq__` may count more than in Python.
- **`.5`** is a number behind a comma and wherever nothing binds `it`; elsewhere `.0` is `it.0`, so write `map(xs it * 0.5)`.
- **Texts** show the values in their braces, with `f` or without. Without `f`, braces that hold no value stay as they are, as in Python: `"{"`, `"{}"`, `'{"a": 1}'`, `"a{2,3}"`, `"{{"`, and names that nothing binds. `r".."` holds none. `"a" "b"` are two values, but one text behind a single name, `x = "a" "b"`. A function in Python's spelling (`def` and a colon) is read as Python reads it: texts side by side are one, only `f` makes a text show values, and without `return` it gives none, whatever its last line is. Each function and each method is read by its own spelling, so a file may hold both. A file without functions doesn't show its spelling, so what the two read differently is refused there.
- **Functions in place**: `lambda x: x + 1`, `x->x + 1`, `(a b)->a + b`, `()->5`. `{k v for ..}` is `{k: v for ..}`.
- **Names of your own** come first: a program that makes a function `need`, `fail`, `say`, `emit`, `show` or `print` calls that one, `need(c m)`. Only `not`, `yield` and `it` can't name a function.
- **Using `match` as a name.** In a function, `match = value` binds an ordinary local. With no cases below, `return match`, `match[1]` and `match is None` read that binding. With indented cases, `match x` and `result = match x` choose a case. The typed compiler refuses `match x` without cases even when both names have values. Use a comma for a pair.
- **Named arguments.** Parameter names in a function definition must be distinct. Repeat an explicit keyword in the same call and both modes report `duplicate named argument`. Names in a nested call are separate. For `f(a b=2) = 10*a + b`, `f(a=f(a=1) b=4)` gives 124. Giving the same parameter both a positional value and a named one, as in `f(1 a=3)`, fails. In Python spelling without types, `def f(a, /, **kw):` can receive both `a` at its position and `"a"` as a key of `kw`.
- **Unpacking call arguments without types.** Each `**mapping` and each consecutive group of explicit keywords contributes names to the call. A repeated name across groups raises `TypeError` before the function runs. In `f(**{"x": 1}, x=g(), y=h(), **later())`, both `g()` and `h()` run before the conflict, and `later()` never runs. If a mapping supplies its own `keys()`, a repeated text key stops the lookup before its `__getitem__`. Ordinary dictionary construction still keeps the last value.
- **A name that a function gives a value** belongs to that function from its first line to its last, as in Python, also where something of that name stands outside: `total = total(xs)`, `max = max(xs)` and `n = n + 1` fail there, and so does `n` behind `if c: n = 1` where `c` doesn't hold. Take another name, or say `global n`. Only `n += 1` in the short spelling changes the `n` outside.
- **Repeated captures without types.** For `m = re.fullmatch("(?:(a)|(b))+" "ba")`, the last capture to close is group 1. `m.lastindex` is 1, `m.span(1)` is `(1, 2)` and `m.span(2)` remains `(0, 1)`. `lastgroup` names the last capture if it has a name. Both attributes are `None` if no capture participated.
- **Modules** are there without types, imported or not, and answer as Python's do: `math`, `statistics`, `json`, `datetime`, `calendar`, `textwrap`, `fractions`, `decimal`, `re`, `random`, `itertools`, `functools`, `collections`, `heapq`, `bisect`, `operator`, `string`, `enum`, `contextlib`, `hashlib`, `difflib`, `fnmatch`, `colorsys`, `urllib.parse`, `os.path`, and of `io` its `StringIO`, which `print(.., file=f)` writes to. `mean(xs)`, `log(x)`, `date(2024 1 31)`, `Decimal("0.1")` need no name before them. `bytes` and `bytearray` are there without types, `b"\x00a"`, `t.encode()`, `n.to_bytes(4, "big")` and `h.digest()` included; patterns work on text only, so decode first.
- **Empty bytes and search bounds.** In untyped Python, `b''.decode('missing')` and `bytearray().decode('missing')` return empty text. Nonempty input still needs a known codec. A NUL in the encoding or error name raises `ValueError` even on empty input. A negative integer `lo` in `bisect` or `insort` raises `ValueError` before sequence lookup. Passing a non-sequence with an empty search interval still raises `TypeError`.
- **Empty ranges without types.** `range(2**80, 1)` has no elements. The original `start`, `stop` and `step` remain available. Direction and equality use the full integers. A zero step raises `ValueError` even if the bounds coincide. A nonempty range with an argument outside the signed 64-bit domain raises `OverflowError`.
- **Characters beyond a to z** are letters, digits and blanks where Python has them so, in methods and in patterns (`\w \d \s \b`, `(?i)`). Patterns look around with `(?= (?! (?<= (?<!`, with groups inside only if they are `(?:..)`.
- **Equality and defaults.** A true left operand can fail an equality assertion. In `m.get(k, d)`, evaluate the arguments in order including `d` when `k` is present. This also applies to the explicit defaults of `pop` and `setdefault`. In `next((f(x) for x in xs), d)`, create the generator and evaluate `d` before asking for its first item.
- **Generator consumption.** `next`, `any` and `all` take only the values they need from a direct generator. Evaluate the outer source once, then any explicit default, then bind, filter and yield each requested element. Skip all later bindings, filters and yields once the answer is known. Zero, false and none can be answers. A typed fold can still traverse the tail or reach a resource limit. A list comprehension builds the entire list before the consumer starts.
- **Order and keys.** With a supported generator, `min` and `max` examine each key before requesting the next element. A tie keeps the first. In a filtered comprehension, a selected value is evaluated before the next filter. Which expression fails first can decide an assertion. A generator and its materialized list can therefore give different results.
- **Limits with types.** Some direct collection builders and single-pass helpers can consume generators. Returning, storing, sharing or passing a cursor to an unknown consumer can be refused at lowering. A materialized collection or a different key expression can change the behavior. Keep the original assertion and its failure order.
- **Mutable values.** A later indexed read can share a value with the original argument of a store, insertion, update or default. Both names observe a write. Where typed lowering cannot establish independence or carry the change through both paths it can refuse even a correct program. List indices can move. Removing an element with `pop` preserves references to it. An incomplete type shape does not establish that an inner value is immutable. A copy within one map can preserve a shared value. A binding or store can exceed the search for shared values and receive `E_SHORT_LOWER` before any tests run. A read of an absent list, text or tuple element can report the kind after the index, as in `no place 3 (text index)`. A typed `show` line presents a canonical `line N: no place K` diagnostic without this suffix. Written assertions can still match the suffix. Keep `no place 3` for a portable error substring.
- **Once and in order.** The middle of `a < f() < c` is asked once, and `c` only if `a < f()` holds. Any comparison can stand in such a chain: `a > b is None` means `a > b and b is None`. `a or f()` and `a and f()` have the value of one side, not a truth. What stands on the left fails first. `m[k] += xs.pop()` reads `m[k]` before it takes the element out.
- **`is`** asks whether two values are one and the same: `1 is True` and `[1] is [1]` are false. Types can't tell equal values apart, so `check` refuses `is` unless one side is `none` or both are numbers, texts or truths of one type. Whether two equal numbers or texts are one object isn't defined in Python either; here they are.
- **Default values** are made once, where the function is defined, and all calls share them: after `def add(x, acc=[])` a second `add` finds what the first one put there. With types a default value has to be a number, a text, a tuple of those, a function, or a name above that has such a value and keeps it. A list or map of such values will do if the function, and all to which it passes the value, only read it: `len(acc)`, `m.get(k)`, `x in acc`, `for x in acc`. Otherwise give `none` and make the value in the function.
- **Wrong patterns** fail as in Python 3.14, already in `re.compile`, as `re.error` with its words: `missing ), unterminated subpattern at position 0`. A pattern that is right in Python but can't be used here yet, such as `(?>a)` or `(ab)\1`, ends the program. `except re.error` doesn't catch that, so no program takes it for a wrong pattern.
- **JSON text without types.** `json.dumps` checks the separator pair before quoting a top-level string. Quoting the string never expands indentation. With ASCII escaping enabled, U+007F is escaped even in a nested string.
- **Generators and iterators** are Python's in Python's spelling (`def` and a colon, or a line that only Python's spelling has): a generator runs as far as its values are asked for, with `next`, `send`, `throw`, `close` and `yield from`; `zip`, `map`, `filter`, `enumerate`, `reversed`, `iter`, `(.. for ..)` and the functions of `itertools` give their values once; `keys()`, `values()` and `items()` are views that follow the map. In the short spelling these functions give lists, and what goes through a generator still asks for one value at a time. Refused: a generator that is left standing inside `finally`, `with` or an `except` for `GeneratorExit` when the program ends (`close()` it), a `yield` in a `lambda` or deep inside an expression, `values() == values()`. With types there are lists only, so a program in Python's spelling that keeps an iterator or view, or has a generator, runs without types. `contextlib` has `contextmanager`, `suppress`, `closing`, `nullcontext`.
- **With types a list, map or record is a value**, not a place that several names lead to. What Python would answer differently is refused with types and runs without them: right, only slower. That is a loop that changes what it goes through, as in `for x in xs: xs.remove(x)` (it keeps its types if it only adds to the end of the list, gives the current place a new value, or leaves with `break` or `return` right after the change); one list or map under two names or in two places, as after `a = g[0]`, `d[k] = xs`, `[[0] * n] * n` or `dict.fromkeys(ks, [])`, if it is changed later, the other one is still read, and the change can't be written as one to the first; a function that changes a list or map from outside of it, `memo[n] = r`: hand it over as a parameter, or use `@cache`. Types don't always tell a `defaultdict` or `Counter` from a plain map either: where such a program misses a key with types, `no key 'b'`, it runs again without them.
- **`raise` alone** raises the failure again whose `except` runs in the same function; anywhere else it is refused.
- **A `def` of a name that is given a value more than once** at the edge takes effect at its place, as in Python; any other function is there from the start.
- **Without types** a program runs first, with its own `show` lines, and only if it takes more than 30 million steps (values stored, calls), which don't hang on the speed of the computer, are its types found and used. Whole numbers have any size; with types they have 62 bits, and a program that needs more runs without them. Without types a function may call itself 100,000 deep; in a file with `def` it is 1,000, as in Python, until `sys.setrecursionlimit` says otherwise. `random` is there too. `show a b` may stand anywhere, in a function or loop too. `f(a b) a + b` in one line needs no `=`. A value alone at the end of an `if`, `else`, `except` or arm with more lines behind it is what the function gives, as if `return` stood there; a call there is only made. Statements, `show` lines and tests run one after the other, as in Python; one that needs a value from further down waits for the end. A `show` line that can't be read or names something unknown costs only itself: `fails: ..`, and the others still print.
- **The meaning that a program was written for** has a number. There is one so far, 1, that of BAIFAI 2.2.0 and later. The first line can say it, `!b1` or `!b1 NAME`, and a program without a number is of meaning 1, now and later. The number goes up when a right program would give something else, and from then on a new program begins with `!b2`. A compiler refuses a program of another meaning than its own, in every command, and says which it has: nothing is ever read with a meaning it wasn't written for. 2.2.0 itself doesn't know the number yet, so leave it out there.
- **Parts of a program**: `b FILE.b NAME ..` prints these functions, classes or values, what they use, directly or not, and who uses them, so that a change needs no reading of the whole. `K.m` is the method `m` of the class `K`. Functions on stdin take the place of those of the same name, and new ones are added; `b` says `replaced f (-1 +3), added g`. Where a program gives a name a value at several places, one that is given back takes the place of the last, which is the one that holds. If a part would mean something else beside the others, because of its spelling, nothing is changed and `b` says so. A class that is given back with some of its methods keeps the others, and `class K` alone keeps its bases and decorators. `b FILE.b 'f(1 2)' < NEW` then prints the value of the call; a call may be statements too, `'x = g(1); show f(x)'`. `show` lines among the functions run once and aren't kept.
- **Beyond Python**: `find(xs x)` gives -1 if absent, `flat(xss)`, `tokens(text "<= ->")`, `1..n` includes n, `0..<n` doesn't, `do n: ...` repeats.
