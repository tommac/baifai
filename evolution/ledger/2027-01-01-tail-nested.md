Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Prove a nested instruction preserves its caller and accounting | Replaying a call can recover a discarded frame. A successful callee must write one handle into the caller snapshot and return its own store. Effects must preserve the charged counters. | Export a checked BAIFAI call rule joining operand selection, the tick, callee, optional replay and destination write. Replay the [nested controls](../../tests/tail_nested.py) against the same image. Reject each altered guard, cursor, store and write. | Open. External checks cover the projection on VM 8d8e857feb6d. Native evidence is still missing. |

The inspected image yielded 41 Lean results and 42 refused changes on
Apple silicon. They cover call preparation, dispatch at 96 and 112 through
119, both successful chain routes, counter preservation on effect success,
and the connection to the instruction batch under its stated contracts.
The nested return theorems require paths with representable stacks. Slot
identities, maps, rendering, mock file changes and diagnostic details remain
abstract. These tests grant no host permission and have no population vote.

Earlier attempts used a reserved identifier, an ambiguous empty list and
a nonexistent word lemma. A tuple pattern broke definitional equality.
Simplification changed the mock condition. Reducing a large argument
without naming its context exhausted the proof budget. The first negative
controls targeted the wrong store field, comparison and namespace. Only
the corrected controls counted. Visible o200k_base tokens for the fourteen
local logs were 1211, 930, 6474, 930, 1150, 2135, 2485, 1928, 1708,
2376, 265, 749, 1099 and 49. The harness and Lean source used 6377 and
9647 respectively. Provider totals are unavailable.
