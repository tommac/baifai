Demand: short-form-with-types

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Consume only the requested values | The direct generator trial preserved all 371 typed cases of 700. A separate 80-program probe still found a typed false acceptance when an iterator itself supplied the next iterator. | Give the checker a first-class pull operation with separate result, exhaustion, failure and budget states. Compare the source, filter, yield, key and stop sequence against the ordinary run, including a failure one element after a decisive value. | Unsigned, finite examples only. |

[Full sequence and measurements](2026-12-31-consumer-order.md)
