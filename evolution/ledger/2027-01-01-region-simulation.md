Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Relate an inspected loop to its functional result | The region evaluator had a decreasing counter in its Lean model. A loop digest alone could not show how the back edge supplied that counter or preserved the previous program counter. | Generate a BAIFAI proof obligation for the loop header, one transition and each exit, including a typed relation between the header arguments and the functional state. Reject a stale measure, retained resume offset or a switch to the successor as predecessor. | Unsigned. [Simulation](../../tests/tail_loop.lean) discharges the relation for the inspected region loop under its store, instruction and expression projection. Native inference for other loops remains open. |

The first attempts failed at nested match reductions and comparisons of
unreduced signed clocks. Factoring the edge arithmetic out of the control
proof and simplifying the frame projections avoided those reductions.
The four retained diagnostics contained 2,531, 162, 186 and 231 o200k_base
tokens in order. The proof file contained 2,207 and the six intentional
failures produced 2,369. These are visible text counts, excluding provider
totals and model internals.
