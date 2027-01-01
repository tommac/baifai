Demand: python-spelling

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Decide emptiness before converting a range to a signed span | Tree 67e168517d refused an empty range from 255577498328323693956078763928809039121500432 to 3228447. Its start is wider than a signed machine word. | Give BAIFAI a checked conversion from arbitrary-precision ranges to iteration spans with a separate proof of emptiness. Require preservation of bounds, direction, slice metadata and error order. Refuse a nonempty unrepresentable span. | Unsigned. The untyped guest checks integer arguments and a nonzero step before comparing full endpoints. Only the empty wide case gets an empty iteration span. |

The original implementation also lacked range attributes. The first harness tried to compare Python's representation with the short display of a sequence and treated a displayed failure as a process error. Another attempt sliced inside a short show expression, which yields a list. The corrected harness requests the elements explicitly and exercises Python slices inside a Python function. Thirteen comparisons and three explicit refusals passed on Apple silicon with CPython 3.13 and 3.14. Replaying 1,200 values and 39,400 names at 67e168517d gave zero unexpected differences.

Visible changes to sources, tests and documentation measured 7,132 o200k_base tokens on the first attempt and 7,194 after correcting the harness. Provider totals are unavailable.
