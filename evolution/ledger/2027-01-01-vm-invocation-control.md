Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Bind the postcondition to the returned handle | The two 2.3.1 invocation procedures have 65 blocks. A change to the failure coordinate initially disappeared during projection. Carrying the coordinate now catches the fault. | Add a BAIFAI rule for postcondition discharge which requires the subject, original arguments, verdict, trust authority and failure location. Reject the eight [controls](../../tests/vm_invocation.py) even if the inspector and artifact still agree. | Open. External projection only. |

On Apple silicon the nine [Lean results](../../tests/vm_invocation.lean) passed.
They assume total interpretations for the callbacks. The result relates a
returned handle to a successful body and the active postcondition. It does
not assert general arena preservation, trace payload equality or correctness
of certificates supplied by callers.

The first projection failed on an early return. The next attempts exposed
signed-order, let-binding and result-state errors. The nine retained logs
measured 23, 691, 652, 131, 420, 197, 174, 213 and 224 visible o200k_base
tokens. The proof and projection measured 3,234 and 3,370. Provider totals
are unavailable.
