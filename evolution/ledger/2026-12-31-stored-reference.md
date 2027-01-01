Demand: short-form-with-types

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Follow a mutable value through a stored reference | Of 34 pairs the first command accepted 21 stale answers. The indexed-store repair accepted zero stale answers and seven correct ones. It refused both sides of 27 pairs. Three were previously supported. | Record the reaching store with key and generation at a read. Require safe recovery on an existing key, a later write and an overwritten store. Require a refusal or the updated value on both mutation directions. | Unsigned. No completion credit for a refusal. |

[Full sequence and measurements](2026-12-31-consumer-order.md)
