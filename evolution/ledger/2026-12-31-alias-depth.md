Demand: short-form-with-types

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Keep both ends of a reference distinct | Pruning the worklist recovered two of thirteen. The seven-case trace returned two typed results. Static review identified an unsafe inference. Depth in the receiving value can differ from depth in the source. | Store depths separately for each endpoint of a link. A value selected from a slice must still be recognized when the original slot is replaced. Keep the earlier name observable after a write through the slice. | Unsigned. Rejected for the direction error. |

[Trials and costs](2026-12-31-alias-completeness.md)
