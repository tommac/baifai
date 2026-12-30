| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Distinguish a different record from a short tuple | A match returning Q was described as a missing component of P. Nine unrelated expressions got the same unsupported attribution. | Carry the authored construction and branch identity to each lowered return without changing module IDs. Only name a missing position when construction, arity and types agree. Require the same mismatch for Q returned as P, and distinguish a direct short tuple from a call or alternate arm with the same shape. | Direct scalar tuple evidence implemented. General origin tracking proposed, unsigned. |

The unchanged slips input with `go(Q Move)->P` failed on guest
`710e5171ea13` with a misleading field diagnosis. The first correction
`3f4f1be04de6` restored agreement but lost direct positives because
the scan passed an end index to range where a count was required.
The corrected guest core `ac30c9befb56` with compiler `e1ecab698581`
matched reference `9ff10b70a049` on that mutation using the existing
slips comparison. All 43 original field controls passed unchanged.
Nine indirect expressions preserved ordinary errors. Two direct tuples
including scalar arguments retained the uniquely supported field name.

The diagnostic uses the original local scalar record, exact declared
return, full body, supplied component count and checked types. It does
not repair source or change the acceptance gate. The focused comparison
covers this mutation only. The full release gate remains separate.

Visible `o200k_base` tokens with tiktoken 0.12.0 were 677 for the first
declaration edit, 210 for its correction, 461 for the mutation, 502 for
the additional inputs and 1,100 for their harness. Counts exclude replies,
prompts and provider totals, which are unavailable.
