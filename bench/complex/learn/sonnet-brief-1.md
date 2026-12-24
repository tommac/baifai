**Workflow**

- You don't need `baifai --help`, `view` or any exploring. Write the whole module in one call:
```
baifai edit NAME.bfc <<'EOF'
import re
...
>>> f(edge_case)
>>> g(other_edge_case)
EOF
```
- Quote `'EOF'` so backslashes survive.
- Imports, constants, classes, nested functions, lambdas, generators and exceptions all work as in normal Python.
- The docs say integers have 64 bits, but a 40-digit parse and multiply worked. No floats: use `//`, never `/`.
- To fix something, resend only the changed functions. `del name` removes a definition.

**Getting it right without tests**

Put `>>>` lines in that first call, aimed where the spec is subtle, and compare each result with what you derive from the spec by hand. Fix only what differs.

Check these while writing:
- `bool` is an `int` and `True == 1`. Where the spec separates them, use `type(v) is int` or type-tagged keys, including in dedup and dict keys.
- Division toward zero: `q = abs(a)//abs(b)`, then apply the sign.
- "First error wins": code the checks in the spec's order. Whole-input validation must happen even when there's no data to process.
- `$` and `\d` in regexes are looser than specs: use `re.fullmatch` and `[0-9]`.
- `str.split()` and `strip()` eat more than spaces: pass the exact characters.
- Never mutate arguments: copy first.
- Deep chains or unbounded nesting: use an explicit stack, not recursion.
- Empty inputs, reversed ranges, negative limits and clamping: handle each as stated.
