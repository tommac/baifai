Demand: python-spelling

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Preserve argument failure order at empty boundaries | Gate tree 99820bccae failed on empty bytes decoded with an unknown name and on a set searched from the least signed index. A search with lower bound 1 and the largest signed upper bound also overflowed while computing its midpoint. | Give built-in calls an ordered validation specification. Derive checks for simultaneous argument faults, zero work and arithmetic at both signed endpoints. Compare the first exception and successful values against Python. | Unsigned. The short interpreter now defers codec lookup on empty input and sequence inspection until after the lower-bound check. No general validation generator is claimed. |

The first gate passed 16 of 17 parts. The old interpreter failed the added paired test with an integer overflow. With the rebuilt guest all 17 calls agreed with CPython 3.13 and 3.14 on Apple silicon. The cases include bad argument types, embedded NULs, a nonempty unknown codec, positional and named negative bounds, an empty search of a non-sequence and a valid insertion. The search uses the nonnegative interval width to compute its midpoint. Existing exception classifications and gate seeds are unchanged.

The visible source, test and documentation diff before this record measured 5,839 o200k_base tokens. Provider totals are unavailable.
