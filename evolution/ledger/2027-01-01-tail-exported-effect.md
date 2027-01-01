Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Relate strict postconditions to exact export costs | The [relay](../../tests/tail_loaded.bfc) proved its return value with both contracts, while strict build deferred the output test. | Add machine-checked result evidence for ordered guest output and exact execution costs under a fixed capability set. Require the relay to return its payload, print the countdown then the payload once, and reject a lost postcheck or one step too few. | Open. The guest and independent Lean reference agree on the selected exports. This gives no native or universal VM proof. |

The guest strict gate bound artifact 4de8a9621698. Its test ran separately
with 36 ordinary and 24 contract ticks. Direct invocation through
eval_export returned 27 after printing 3, 2, 1, 27 with 32 ordinary and
24 contract ticks. Checks covered signed payload extrema and refused an
invalid precondition, denied output and insufficient depth or steps. A
changed return kept the postcondition, failed strict build and failed the
runtime postcheck when separately assembled. Contract trust was disabled.

The completed-path model proves 8n+8 ordinary and 5n+9 contract ticks.
Finite observations test the correspondence to the VM. Combining these
eight direct runs with the previous eighteen gives 26 replays, 14 Lean
results and ten rejected observations in the [harness](../../tests/tail_loaded.py).
The first argument to the Lean conjunction reduced to True and needed
its constructor. The Apple silicon logs used 1461, 396, 99, 597, 971 and
971 visible o200k_base tokens. The harness, proof and BAIFAI fixture
used 5552, 1361 and 129. Provider totals are unavailable. Unsigned.
