**Notes for a BAIFAI module (`NAME.bfc`)**

**Command** (skip `--help` and exploring):
```
baifai edit NAME.bfc <<'EOF'
(whole module)
>>> f(1)
EOF
```
The file is ordinary Python with no floats and 64-bit integers. Keep the `'EOF'` quoted. Send the whole module once, with test lines, in that same command.

**What worked:** top-level imports and constants, classes and custom exceptions, nested functions with `nonlocal`, lambdas, generators, and `re`, `heapq`, `datetime`, `calendar`.

**Rejected, although valid Python:**
- `re.compile(...)` used inline, as in `re.compile(p).match(s, i)`. The message says to keep it in a plain variable; I used `re.match(p, s[i:])` instead.
- `datetime.date.fromisoformat` ("no method"), including as a module-level alias. Use `datetime.date(int(s[:4]), int(s[5:7]), int(s[8:]))`.

**After a compile error** the file is still saved, and you "send the functions to change": resend only those. For a module-level line, I instead fixed the file with `sed -i ''` (macOS), then ran `baifai edit` with only `>>>` lines, which worked.

**Testing:** you have no hidden tests, so make the `>>>` lines count. In the first command, add a few short calls that hit the spec's trickiest rules (tie-breaks, error precedence, boundaries, empty input), and work out the expected results from the spec, not from your code. If they match, stop.

**Traps to check in the spec:**
- `True == 1` and `isinstance(True, int)`; use `type(v) is int` where bools must be excluded.
- `\d`, `\s`, `isdigit()` and `strip()` accept more than ASCII digits or spaces; spell out `[0-9]`, `strip(' ')`.
- Division truncating toward zero is not `//`.
- Long chains or deep inputs can exceed recursion limits; use an explicit stack.
