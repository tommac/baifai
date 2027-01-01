Demand: short-form-with-types

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Test constructor incompatibility | The shape filter recovered nine of thirteen. Four refusals still required distinguishing a list of tuples from a list inside a tuple or distinguishing an earlier store from a later mutation. This version still included the depth error. | Retain the destination constructor in the write summary. Treat incompatible, unfinished and missing information separately. A missing shape cannot eliminate a possible write. Test mutually nested calls with a shared result and a disjoint map. | Unsigned. Rejected for incomplete coverage and the depth error. |

[Trials and costs](2026-12-31-alias-completeness.md)
