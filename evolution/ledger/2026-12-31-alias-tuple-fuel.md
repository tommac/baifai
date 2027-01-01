Demand: short-form-with-types

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Refuse to infer immutability at exhausted tuple fuel | Review found an unscanned tuple suffix classified as immutable. The instrumented guest with source depth, unknown variables and conservative tuple traversal recovered nine of thirteen. It reported the remaining possible writes separately. | Use an explicit unknown value at every exhausted traversal, including a wide tuple with its mutable element after 99 scalars. Keep a failing control on the shared element and a positive control on distinct lists. | Unsigned. Diagnostic build only. |

[Trials and costs](2026-12-31-alias-completeness.md)
