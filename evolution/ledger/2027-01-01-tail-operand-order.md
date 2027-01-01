Demand: arithmetic-in-proofs

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Preserve operand order and charged state | Inline handles and arena slots share a signed representation. Argument evaluation can allocate a slot without changing either clock. | Export a signed scan rule that proves the fold of operand reads in order and preserves all non-arena fields. Refuse advancing the index by two, a different measure or a slot that overwrites the step count. | Open guest rule. The [operand replay](../../tests/tail_operands.py) checked 14 results, five rejected shapes and a failed altered index theorem. |

The shared run, failed attempts and token measurements are recorded with [tail costs](2027-01-01-tail-cost.md).
