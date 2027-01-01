Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Make the fast instruction path account for every call and effect | An unconstrained fast result could skip the execution callback while the batch still advanced its counters. | Require a BAIFAI proof that opcodes 96 and 112 through 119 miss the fast path, including both miss returns and both budget paths. Reject each attempted bypass in the [nested checks](../../tests/tail_nested.py). | Open. The extracted selector and batch pass external proof on 8d8e857feb6d. The ordinary fast values remain abstract. |

The [proof](../../tests/tail_nested.lean) links the inspected first operand
and opcode tests to the charged execution path. It also rules out wrapping
depth increments on an admitted incoming frame. Unrestricted malformed
contexts have no such guarantee. Four additional results passed. All
17 new altered cases failed, including each call and effect bypass.
The first two runs exhausted simplification steps while unfolding the
selector before opcode specialization. The corrected proof splits the
finite opcode set first without raising a limit.

Logs on Apple silicon used 2491, 2581, 2463 and 42 visible o200k_base
tokens. The updated harness and Lean source used 7576 and 10881.
Provider totals are unavailable. Unsigned.
