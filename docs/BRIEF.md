# Writing BAIFAI programs in Python: `!brief`

A `.bfc` file whose first line is `!brief NAME` holds ordinary Python. BAIFAI compiles it to the same checked modules as its other source forms. Models already know Python, so there is no syntax to teach. The savings come from two commands that keep the text a model has to read and write small.

```
baifai edit FILE.bfc <<'EOF'
def area(w, h):
    return w * h
>>> area(3, 4)
EOF
```

- `edit` reads whole functions and constants from standard input. It replaces those that exist, adds the others and prints what each `>>>` line returns, as Python would print it. A missing file is created. `del NAME` removes a definition. A line that fails prints its exception, and the lines after it still run.
- If a change does not compile, a file that worked stays as it was. A new file is saved anyway, so only the wrong functions have to be sent again.
- `view FILE.bfc NAME ...` prints the named functions and everything they need, without comments and optional spaces.
- `try FILE.bfc "f(1)"` prints results without changing the file.
- `assemble FILE.bfc OUT.bf` builds the module with the self-hosted compiler. `test NAME: EXPRESSION` lines in the file become tests for `baifai run`.

## How a program is compiled

The compiler tries three ways in turn and keeps the first that accepts the program:

1. **Static types.** Types are inferred. This gives the smallest and fastest code.
2. **Types at run time.** For lists of mixed values, dicts with fields of different types and similar programs.
3. **Functions as values.** Closures, decorators, functions in tables and default arguments that hold state.

`!brief NAME static` stops after the first way and says why it does not fit. `!brief NAME dynamic` starts with the second.

The meaning is the same in all three. Text counts characters, not bytes, whenever a program can hold characters beyond ASCII.

## What is there

Functions, nested functions, generators, iterators, comprehensions, `try`, `match`, f-strings, slices, sets, dicts, exceptions of your own with fields and `__str__`, classes with methods, constants, inheritance, `super()`, `@property` and `@staticmethod`, `re`, `collections`, `itertools`, `functools`, `heapq`, `bisect`, `math` on integers, `string`, `textwrap`, `csv`, `html`, `copy` and `operator`. From `datetime`: `date` and `timedelta` in days. From `calendar`: `monthrange` and `isleap`.

Integers have no limit where values carry their types, and `try` and `edit` run the lines after `>>>` that way. A program that `assemble` built with static types has 64 bits and stops with an overflow instead of giving a wrong number. Write `!brief NAME dynamic` in the first line where a built program needs larger numbers.

A float can be passed, stored, printed and asked for its type, which is enough to test how a function rejects it. It does not compute.

## What is refused

A program that would behave differently from Python should be an error at compile time or a loud failure at run time.

- Special methods other than `__init__`, classes that extend a built-in type, `@dataclass`, `namedtuple`, the module `fractions`, `with`, `async`, `**` parameters, `deque(maxlen=)`.
- A method used as a value, unless it is `self.name` with a fixed number of arguments, as in `self.chain(self.term, ops)`.
- An exception that is made and kept. A helper that returns one works if every use is `raise helper(...)`, and a helper that takes a caught one, as in `return report(e)`, if it never gets anything else.
- A keyword argument that a library function does not have here, such as `print(sep=)`. It is never ignored.
- Arithmetic and comparisons with floats, `/` and `math` functions that return floats.
- `datetime.datetime`, `date.today()`, `timedelta` below a day, and years beyond 9999 as in Python.
- Regular expressions that are not known when compiling. A constant, a sum of constants or an f-string of constants is fine.
- Keyword arguments to a function that was stored in a variable or a table. `f = min if up else max` is fine.
- Unicode spaces, and a few characters whose upper or lower case has a different length, such as `ß`.
- Modules not listed above, if the program uses them.

Known differences: a function prints as `<function>`, an object as `<Name object>`, an iterator as `<iterator>`. Recursion stops at 4,000 calls, not 1,000. `is` treats equal text as the same object. The first part of `monthrange` prints as a number; new versions of Python print `calendar.MONDAY`. A generator is computed as a whole, and module-level state starts fresh in every test and every `edit`.

## Checks

| Check | What it compares with Python |
|---|---|
| `bench/complex/same.py` | small programs, each compiled statically and with types at run time |
| `bench/complex/corpus.py check` | unmodified programs by models that did not know about BAIFAI |
| `bench/complex/sweep.py` | forms of the built-in functions and methods |
| `bench/complex/keywords.py` | keyword arguments of library functions |
| `bench/complex/unicode_check.py` | character tables and random text beyond ASCII |
| `bench/complex/prelude_check.py` | library functions on random input |
| `bench/complex/guest_check.py` | builds by the self-hosted compiler and the host, byte for byte |

[The token trials](../bench/complex/README.md) compare the same work in BAIFAI and in Python.
