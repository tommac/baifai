Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Check what a straight-line result proof certifies | 16 of 31 native postconditions use one-block SSA composition. A verdict alone cannot establish that its postcondition replays the same instructions or selects the same output. | Have BAIFAI emit a replay witness containing each typed instruction, operand, target, equality register and exit. Independently recheck those fields. Reject a changed operation, comparison source or return even if the solver label is unchanged. | Unsigned. The [inspector test](../../tests/result_repeat.py) and [Lean model](../../tests/result_repeat.lean) replay the pinned instances. A native witness exporter and proof of extraction remain open. |

The 28, 29 and 31 result images produced 13, 14 and 16 matches. Lean
checked each accepted row and rejected all 39, 42 and 48 changed rows
respectively. The three harness replies were the decimal counts of the
rejections, one visible o200k_base token per reply without its newline.
Provider totals are unavailable.

The theorem uses common deterministic partial instruction meanings for
both prefixes. Given a successful body, replay answers true with one
local tick per instruction plus equality and return. Insufficient local
fuel refuses. This does not prove termination, the contents of external
callees, the cost of nested calls or the verifier's other rules. The
result statement itself still needs independent review against intent.

For the [two additional results](../../tests/next_results.lean), the
independent body projection also checks the exact tag set and padded
byte concatenation over the full signed word domain. A first bitvector
automation attempt introduced unsupported native axioms and was rejected.
The final proof uses per-bit equalities and integer arithmetic. Lean
checked five claims with only standard axioms in input
`e386f486b4b8e3f71d5c2df2656983d71d5bb8df7a100390063ae327156f19ce`.
