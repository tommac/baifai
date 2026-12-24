**Notes for your module** (all 8 passed their hidden tests first time)

**Workflow:** write the whole file in one Write call, straight from the spec. No exploration, scaffolding or prose. Without `check`, run at most one short inline script that exercises the edge cases, then stop.

**Before writing**, turn each precise sentence in the spec into a line of code, especially order of checks, tie-breaks, "even if empty" and "never mutated".

**Python traps these specs tend to probe**
- `True == 1` and `isinstance(True, int)`: use `type(v) is int`, or compare `(type rank, value)` keys, also for dedup and dict keys.
- `\d`, `isdigit()`, `strip()`, `split()` and `splitlines()` accept more than the spec means: use `[0-9]`, `fullmatch`, `strip(" ")`, `split("\n")`.
- `//` floors; "truncate toward zero" needs `abs`, then the sign.
- `int()`/`str()` fail beyond 4300 digits.
- `x[-0:]` and negative slice limits: check the zero case.
- Recursion dies on long chains or "no depth limit": use an explicit stack for graph walks, backtracking and nesting.
- Copy inputs, including nested lists you return.

**Logic traps**
- Validate the whole input before processing when errors must precede work; don't let `all`/`any` short-circuit validation.
- Descending stable sort: `sort(reverse=True)` keeps tie order; reversing the result doesn't.
- Cycle detection: only members of a cycle are cyclic, not cells depending on them (use SCCs, including self-loops).
- Ordered output from dependencies: heap-based topological sort.
- Limits on generated series: apply in the spec's stated order; items moved or started outside a window may still belong in it.
- Shortest path with tie-breaks: heap of full tuples `(cost, …, path)`.
- Parsers: decide for each error which index is reported, and what happens at end of input.
