Demand: short-form-with-types

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Account for effects during source tracking | The first shifted-index build failed E_EFFECT. A fold step depended on a potentially diverging shape search. | Represent a bounded walk explicitly and verify termination from the remaining path. A fold with that effect must continue to fail. | Rejected at compilation. |

[Full sequence and measurements](2026-12-31-consumer-order.md)
