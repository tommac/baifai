Demand: arithmetic-in-proofs

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Keep suspended caller charges | Completion can restore several callers, run their postconditions, trace their values and charge each retained debt. | Provide a return-stack rule that sums each discharged nonnegative debt exactly once. Refuse a skipped charge, success after an error or a stack with a different cap. | Open guest rule. The [return proof](../../tests/tail_return.lean) checked 12 results under explicit callback and configuration hypotheses. |

The shared run, failed attempts and token measurements are recorded with [tail costs](2027-01-01-tail-cost.md).
