**Tool behaviour**
- One command does everything: send the whole module in a single quoted heredoc (`<<'EOF'`) with the `>>>` lines at the end. It saves, checks and prints the reprs. No separate file reading or Python run is needed.
- Put many cases in one `>>>` line, e.g. `>>> [f(x) for x in [...]]`. Prints only show what you test, so work out the expected results from the spec and compare.
- After an error the file is still saved. Resend only the changed top-level functions, plus the `>>>` lines, because these did not run.
- A resent class replaces the whole class. Sending only some of its methods loses the others, so prefer top-level functions to big classes.

**Constructs the checker rejects, though valid Python**
- Bound methods as values: `self.chain(ops, self.term)` fails with "call the method where it is needed". Call it directly, or select it with a parameter. Lambdas as `key=` are fine.
- Exceptions built outside `raise`: `return ValueError(...)` fails with "unknown function 'ValueError'". Write `raise ValueError(kind, index)` in place, or in a helper that raises.

**Known to work, so no need to probe or avoid**
- `import re, heapq, datetime, calendar`
- classes, nested functions, closures, recursion
- comprehensions, generator expressions, `while/else`, `for/else`
- f-strings with format specs, star-unpacking of tuples in loops, slice assignment
- `try/except ValueError as e` with `e.args[0]`, `e.args[1]`
- docstrings, comments, default `dict`/`set` methods

**Where hidden tests are likely to bite**
- `True == 1`: check `bool` before `int`, and compare or deduplicate using type-aware keys.
- Use `re.fullmatch` with `[0-9]`, not `\d` or `$`. Use `strip(" ")` if only spaces count as whitespace.
- Use explicit stacks where input depth or length is unbounded.
