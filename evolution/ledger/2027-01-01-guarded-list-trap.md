Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Use a loop guard to justify a trapping list read | The successful guard in hash.scc_colors bounds the exact read. | Replay the head induction and reject all six changes to the seed, guard, list or control flow. | Guest rule checked. Kernel transfer is open. Unsigned. |

The compiler's `hash.scc_colors` traps on a missing element, but its successful loop guard already establishes a valid index into that same list. The [guest test](../../tests/self_proof_successor.py) now requires the original node to pass and six faulty graphs to be refused. The rule verifies the zero seed, exact list and length, unit step and all possible predecessors of the read, trap and latch. It assumes typed SSA, ordinary option tags, stable immutable input and representable lengths. Its safety result does not specify the returned colors.

Expose a checked index fact at a matching read. A new kernel test should replay the head induction and show absence impossible for every iteration. Reject a swapped arm, a negative seed, a different index, an inclusive guard, a stationary position or a read reached from the false arm. All six mutations produced guest counterexamples. A general transferable fact and a proof of that transfer remain open. See the companion [iteration record](2027-01-01-type-arena-successor.md) for the shared harness measurements. Unsigned.
