Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Bind nested forwarding to loaded bytes | The [two-function fixture](../../tests/result_forward.bfc) passes strict build and strict recheck. The pure helper has a native result verdict. Its effectful caller receives no separate native result verdict. Its instructions start at offsets 246 and 284 of the 547-byte strict image. | Add a native result rule for effectful callers. Compose a verified pure callee with its actual arguments, slot write, permission check and emission. Require forwarding the returned value exactly once without relaxing runtime permission or budgets. Reject a changed return register, extra output or unverified callee. | Unsigned. The [kernel test](../../tests/result_forward.lean) discharges the instruction shape and fresh-slot requirements for this layout. The [harness](../../tests/result_forward.py) also checks direct guest executions. Native effectful result coverage remains open. |

The guest SHA-256 is
`ca83c817541981c7a58d411dcb46e99da3b46ca2638d6d7e84fee6aa267c528f`.
The interpreter SHA-256 is
`8d8e857feb6d0208aca72cbeeda48d5cb07b154b2f94ff0d9b9364f89b56b828`.
The proof uses this layout’s one-byte field widths and instruction offsets
as abstract instruction identities. It derives the caller’s operand,
initial empty slots, forwarded handle, output suffix and local charge
from the supplied successful projected batch and valid starting counters.
Resolution of the callee, reaching the batch through the loader, value
display and the complete interpreter still need proofs.

With trust off, 27 and both signed extremes return and print the input at
four steps, four contract ticks and depth limit two. The harness verifies
witnesses at the emit instruction for denied output and a two-step limit,
at return for a three-step limit and at the call for a depth limit of one.
The permitted nested test passes at eight steps and four contract ticks.
The eleven Lean claims include three changed instruction fields that
invalidate the required pattern. The failure observations establish no
general rule for partially buffered effects.

The fixture, template and harness use 73, 1,764 and 2,455 o200k_base tokens.
A failed reduction and a local Python compatibility error left 553 tokens
of diagnostics. The first strict build, recheck, nested test and export
reports use 1,776. The combined kernel input uses 114,344 and the passing
summary 45. These measurements cover local text and exclude provider totals.
