Demand: short-form-with-types

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Narrow an incomplete search by its possible writes | Treating every other write as an alias preserved the refusal through all thirteen cases. A diagnostic build followed four cases and recovered one in that smaller selection. | Include the changed root and the deepest affected place in each call result. Test a caller that mutates a child, a replacement of a separate map slot and a call with no returned effect summary. | Unsigned. Rejected for lost coverage. |

[Trials and costs](2026-12-31-alias-completeness.md)
