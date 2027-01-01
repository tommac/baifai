Demand: short-form-with-types

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Preserve a producer inside one pass | The helper and loop trial restored 83 of the 84 diagnostic cases. But the key for an earlier value could be evaluated after a later yield failed. Three wrong plain and four wrong typed verdicts in 60 probes. | Give single-use consumers an ordered reduction. Require the original per-element key or default failure to win, preserve ties and never conflate a generator with an eager list. | Rejected development guest. |

[Full sequence and measurements](2026-12-31-consumer-order.md)
