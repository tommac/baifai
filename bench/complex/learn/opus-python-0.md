These notes come from eight modules, each of which passed its hidden tests on the first submission. I didn't explore the directory, run any scratch tests or do any rewrites.

**Workflow**
- Don't look around the directory: the spec is all you need.
- Write the file with one quoted heredoc (`cat > NAME.py <<'EOF'`). In that same command, run one short `python3 -c` with a few asserts. Choose the clauses you find most surprising, with expected values worked out by hand from the spec. If they pass, stop.
- Don't re-read the file or write a separate test file. Keep the final reply to a line.

**Before writing, settle these from the spec**
- The order of checks. "First failing check" may mean one check across the whole input before the next check starts, or all checks on one item before the next item. Structure the code in the same order as the spec.
- What an error reports: which index or text, and whether earlier side effects remain.
- What happens with empty input, a zero limit, and ties.

**Traps the specs set**
- `bool` is an `int`, and `True == 1` also holds in dict keys and `in`. Map values to a `(type rank, value)` tuple and use it for equality, sorting and grouping.
- `\d`, `isdigit`, `strip()`, `split()` and `splitlines()` accept more than ASCII or the listed separators. Use explicit character classes, `fullmatch` and `split("\n")`.
- `//` floors. For truncation, divide absolute values and then set the sign.
- `sort(reverse=True)` keeps ties in input order; reversing the sorted list doesn't.
- Where depth or length is unbounded (reference chains, nesting, backtracking), use an explicit stack: recursion will overflow.
- For endless sequences, work out a finite horizon first, including anything that can move items into range
