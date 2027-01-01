Demand: short-form-with-types

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Stream extrema and specialize a filtered reduction | The previous missing helper recovered. Seventeen of 84 typed cases were then refused. Seven wrong typed acceptances remained in 56 probes because a later filter ran before an earlier projection. | Compose filters and projections into one step and carry the best pair through nested loops. Check zero-length inputs, a skipped element and competing failures. | Rejected development guest. |

[Full sequence and measurements](2026-12-31-consumer-order.md)
