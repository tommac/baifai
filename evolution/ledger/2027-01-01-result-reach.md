Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Derive reachability for the compiler’s queue search | The queue equation allowed a missing answer when the worklist outlived its observation bound. A separate visited-bit lemma did not connect a negative answer to the absence of a path. | Give BAIFAI a proof rule for finite worklists. Derive capacity from distinct marked vertices and prove that the processed prefix is closed under eligible outgoing edges. Require both directions of the path result on cyclic graphs with repeated edges, invalid targets and missing or partial exclusion masks. Reject an omitted mark, a changed terminator classification or a false answer on exhaustion. | Unsigned. [Lean](../../tests/result_reach.lean) derives the result for the [inspected search and seven helpers](../../tests/result_reach.py). A native BAIFAI rule remains open. |

The test binds the same eight node IDs in both compiler images. The result
uses signed-representable lengths for the block list and its branch lists,
typed list and word operations, and faithful inspection and SSA projection.
It does not require an acyclic graph. It proves neither dominance nor the
correctness of the executing VM.

The first attempts failed at signed index conversion, dependent rewrites
and reduction of the full search. Factoring out individual helper equations
let Lean check the proof. Nine retained nonempty diagnostic logs contained
7,514 visible o200k_base tokens. The Lean template and test harness contained
8,305 and 1,790, and the passing summary contained 37. These measurements
exclude provider totals and model internals.
