Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Follow a nested result through emission and both local charges | A counter bound for each successful instruction did not say whose value was printed or account for the caller’s two ticks separately from work inside the child. Instruction lookup and register writes were abstract ports. | Let BAIFAI express a relation between a call, its return, the resumed instructions, the effect sequence and the two counter deltas. Generate required obligations for the register written and read, output permission and both charge paths. Require the same output and exact counts with tracing on and off. Reject a substituted slot, lost line, stale child store or double charge. | Unsigned. The [Lean check](../../tests/result_vm.lean) and [projection test](../../tests/result_vm.py) cover a successful fresh-register call and emit batch. Native proof of this composition remains open. |

The subject is the interpreter with SHA-256
`8d8e857feb6d0208aca72cbeeda48d5cb07b154b2f94ff0d9b9364f89b56b828`.
The linked batch starts at index zero with empty slots and valid counters.
The supplied fields identify an ordinary call into slot zero and an emit
from that slot into slot one. For every successful result, the actual
projected invocation of the closed runner succeeds, including any retry.
Argument reads can change only the arena. Output permission must be on.
The final slots contain the child handle and unit. The caller appends
the displayed child result and a newline to the returned output and
preserves the returned mock and overlay state. The increase in total
ticks is exactly the child’s counter delta plus two. Both local charges
select the applicable counter. Disabled output or less than two available
ticks across the counters precludes success.

The [existing runner](../../tests/tail_turn.py) supplies the interpreter
equations. This checks a necessary condition for success. It does not prove
a successful run exists for arbitrary code, decode instruction fields from
a loaded program, define display and all primitive operations, or account
for partial output on failures. No authority, limit or trust setting changes.

Seventeen named results passed the kernel check. Four mutations in the
inspected instruction lookup and register writer failed at their expected
equalities. Eight retained trial and diagnostic logs contain 9,368 visible
o200k_base tokens, including failed splits and reduction timeouts. The
template and harness use 5,032 and 1,428 tokens, the combined check and
controls 110,851 and 1,400 and the final summary 43. These measurements
exclude provider totals.
