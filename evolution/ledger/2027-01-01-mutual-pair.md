Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Prove the result of an alternating pair of mutually recursive functions | The strict build refused the [pair](../../tests/member_pair.bf2.json) with E_TOTAL_UNPROVEN for mutual recursion. The two guards use different signed comparisons but select the same base case. Both call edges preserve the payload and lower the count. | Add simultaneous induction on a common well-founded measure for a recursive component. Discharge every base case, every edge’s argument and descent conditions, and both postconditions before exporting any result. Accept the pair for all signed i64 inputs. Refuse an unchanged count, a jump with the wrong payload or a postcondition equating the return to the count. | Unsigned. The [independent test](../../tests/result_pair.py) and [Lean proof](../../tests/result_pair.lean) cover this pair. Native mutual induction remains open. |

For either entry, count n and payload v, the inspected bodies return v in
exactly max(n, 0) + 1 logical calls, alternating between the two entries.
The proof rules out signed subtraction overflow on every recursive step.
It also proves uniqueness for the body equations without using postchecks.
This assumes faithful full inspection and projection of the pinned binary.
The count is not a bound on actual VM steps, memory or stack requirements.

Lean checked 17 claims and rejected ten changes to guards, returns, calls,
measures and postconditions. Separate tests rejected eight altered inspections
and an altered binary. Two failed Lean attempts exposed case-split and
simplification errors. Their retained diagnostics contain 1,854 visible
o200k_base tokens. A successful trial emitted 320 warning tokens. The two
passing summaries use 60 tokens and strict rejection uses 74. The fixture,
Lean template and harness use 342, 1,968 and 2,139 tokens respectively.
These measurements exclude provider totals and model internals.
