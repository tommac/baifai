Demand: python-spelling

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Move argument checks without changing their diagnostics | Tree 96a22ce7eb passed both generated comparisons but changed three fixed diagnostics in one of 2,334 whole-program runs. Two dictionaries and one set reached indexing errors instead of the existing sequence check. | Allow the signature to specify a delayed check that still uses its original diagnostic. Test all three recorded messages, the negative positional and keyword lower bounds, an empty interval on a scalar and a valid insertion. | Unsigned. The guest now invokes the sequence argument checker after checking the lower bound. The original expected output is intact. |

The diagnostic and guide changes measured 2,109 visible o200k_base diff tokens before this note. Provider totals are unavailable.
