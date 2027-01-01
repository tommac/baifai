Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Tie a result claim to loaded bytes and observable effects | The same nested invocation can fail with an exhausted budget, a denied capability or a division trap. An incorrect replay may duplicate output while reporting the expected error. | Have BAIFAI produce checkable evidence for each loaded call tree including observed values, ordered effects, failure coordinates and charges. Reject a wrong handle, omitted step, changed depth or doubled output in the [loaded tests](../../tests/tail_loaded.py). | Open. Finite replay and an independent Lean calculation cover the pinned examples. General evidence remains missing. |

The guest compiler e1ecab698581 rebuilt two declaration pairs from
tail_vm.bfc and two isolated negative programs. VM 8d8e857feb6d ran the
four byte strings with and without tracing. The unchanged clocked test
returned 33 through four calls with 36 ordinary and four contract ticks.
Thirty-five ticks or depth four were insufficient. The trap on tick 24
exposed 4, 3, 2, 1 once. One tick less reported exhaustion instead. The
two negative programs subtracted the mock values and emitted a constant.
The original assertions were preserved. All nine paired observations
agreed with the finite reference path, including counter, return and
output checks. Nine deliberately wrong observations failed in Lean.

The first probe used a wrong RPC list type and the whole test module
exceeded the outer interpreter's two-million-step budget. The guest
command isolated the tested declarations with part. No limit was raised.
Three Apple silicon trial logs used 1163, 4550 and 19291 visible
o200k_base tokens. The test, Lean source and final log used 3801,
875 and 789. Provider totals are unavailable. No population vote.
