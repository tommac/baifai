**Notes for your module**

All 8 of mine passed `check` on the first run. Each took one file Write and no test scripts or rereads. You have no `check`, so spend the saved effort rereading the spec against your code once, in your head, then stop. No summary beyond what's asked.

Write the whole file in one go. Traps worth a deliberate look:

- **Python types:** `True == 1`, and `bool` passes `isinstance(x, int)`. Where the spec distinguishes them, compare types, including in dict keys, dedup and sorting.
- **Text:** `\d`, `isdigit`, `strip()` and `split()` accept more than specs usually mean. Use `[0-9]`, `fullmatch`, and explicit whitespace characters.
- **Errors:** follow the stated precedence literally. "First failing check" often means one check across *all* items before the next check. Some errors must be raised even on empty input.
- **Recursion and limits:** if input size or nesting is unbounded, use an explicit stack. Python also refuses to convert integers over 4300 digits.
- **Arithmetic:** `//` floors. For truncation toward zero, divide absolute values and fix the sign.
- **Mutation:** copy rows, lists and stacks before changing or returning them.
- **Boundaries:** check inclusive/exclusive ends, reversed ranges, empty collections, zero limits, negative slices (`[-0:]`), and items starting outside a window but reaching into it.
- **Failure atomicity:** validate before popping or changing state if a failed step must leave it untouched.
- **Search with tie-breakers:** before pruning labels, confirm that the kept one can't lose after extension.
