Demand: short-form-with-types

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Read after an aggregate update | Nine more wrong answers were reproducible with aggregate writes, including append, extend, insertion and map updates. A later 195-case run had no wrong pass. Plain passed 91 correct assertions. Each typed command accepted 46 and refused 45, including 44 alias cases. | Carry key sets and index shifts through aggregate writes. Distinguish indexed reads of list, text and tuple in failures. Retain both the portable place and kind in read diagnostics. Test negative cases across the three kinds. | Unsigned. The broader analysis can also reject disjoint writes. |

[Full sequence and measurements](2026-12-31-consumer-order.md)
