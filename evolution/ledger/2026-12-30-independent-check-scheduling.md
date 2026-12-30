# Keep the outcome of each independent check

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Overlap checks that read the same built command | In [Linux attempt 2](https://github.com/tommac/baifai/actions/runs/52845379346) the build and stored sessions finished. The 20-minute limit stopped the generated tests after 92 seconds. A previous run took 235 seconds for that step. | Give BAIFAI a bounded group of independent computations with one result per member. Keep the original deadline. Require two successes. Fail if either child fails, omits its result or times out. Preserve both failures when both fail. | Proposed, unsigned. The test workflow now overlaps the two readers after the build and awaits both. The four combinations of exit 0 and exit 1 passed a local shell control. No performance claim or signed population change. |

The 300 Linux cases, four workers, stored sessions, proof budgets and job deadline
stay fixed. The [local gate](../../tests/gate.py) still needs its own receipt.
The previous candidate passed 14 of 16 parts. Its engine run included twelve
Go cache access failures, one timed-out proof and a 599-second timeout of the
frozen checker during the permission comparison on `2a9ba3e1a2/367`.
Use a writable build cache. A timeout confers no proof or permission.
Keep both the [arithmetic](2026-12-30-arithmetic-input-origin.md) and
[spelling](2026-12-30-short-python-sheets.md) cases when the tree seed changes.

Visible o200k_base counts for the workflow were 1,070 then 1,125.
The native sessions measured 22,265 then 22,554, the engine harness
36,885 then 36,913 and the guide 16,057 then 16,086. These are file
snapshots, excluding logs and this entry. Provider totals are unavailable.
