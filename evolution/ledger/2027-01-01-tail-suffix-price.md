Demand: arithmetic-in-proofs

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Price a deferred tail suffix | A skipped suffix can cross blocks. Each copied result and each terminator costs one unit. | Infer an exact signed bill and a no-wrap bound for this traversal. Reject an omitted terminator, altered copy propagation, mistaken result reference or duplicate step. | Open guest rule. The [site projection](../../tests/tail_site.py) checked 13 results, rejected five shapes and failed the altered cost theorem. |

The shared run, failed attempts and token measurements are recorded with [tail costs](2027-01-01-tail-cost.md).
