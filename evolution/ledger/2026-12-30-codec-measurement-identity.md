| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Tie a tuned codec result to its measured runtime | The codec and tuned source identities changed since the historical speed table. A fresh 40-file round trip reproduced a size advantage but timing depended on the method. | Attach source, codec, runtime, kernel, input and measurement identities to any performance receipt. Refuse comparison after a one-byte change or a timing statistic change. Check empty, damaged, truncated and oversized records before reporting a speed. | Proposed. Unsigned. |
