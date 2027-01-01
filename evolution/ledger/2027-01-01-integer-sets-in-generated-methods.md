Demand: short-form-with-types

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Distinguish field rendering from a literal string | Python comparison f42c3d3bc4/151 printed a set in hash-table order in C27.__repr__. The guest followed the ascending order required by SHORT_REFERENCE. The existing dataclass comparison missed ordinary generated classes. | Let the short form expose the value type and display rule for a field of a generated class. Compare against ascending integers at the point of display. Keep surrounding values and brace-shaped strings exact. Reject swapped, lost, repeated or changed members. | Unsigned proposal. Only the independent test harness changes. No change to the language, compiler or signed population. |

The original failure involved a negative integer of 36 digits and a
positive integer above 64 bits. The isolated reproduction passed all
14 calls after the reference change. Four class displays and a custom
method passed. Six deliberately wrong class answers were rejected.
The raw Python run is retained. Only a second reference run formats a
copy of an integer set for the single-return field displays produced
by the generator. This does not prove equivalence for other methods.

Visible o200k_base tokens were 480 in the failed gate log, 2,754 in
the generated program, 1,890 in the test patch and 108 in the focused
rerun log. Provider totals are unavailable.
