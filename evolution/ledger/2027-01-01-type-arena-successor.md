Demand: recursion-in-a-circle

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Descend through a shared type graph | The v3 recursive index fails for an acyclic forward reference. | Give typed graphs an ancestor-aware traversal. Require the same result for either storage order and reject cycles. | Candidate built and checked. General result proof and promotion remain open. Unsigned. |

# Descent in shared type graphs

The unrestricted v3 parser traps on a valid acyclic list type when the child follows the parent. The [regression](../../tests/self_proof_refusals.py) also exercises a cycle. The same problem occurred on an empty graph with a nonempty work queue in the verifier's reachability routine. The queue length can exceed the graph size on an admitted input.

The [candidate](../../compiler/successors/type-arena.bf2.json) uses a path-local set and a remaining depth initialized from the arena size. Its worker proves descent and the exhausted return. The public entry proves exact delegation. The unchanged v3 compiler must still fail on the original example. The candidate must compile itself, pass both valid orders and return an error on cycles. It must accept sharing. Its independent translation check covers one wire image under shared operation semantics. No new compiler lineage or trust anchor is asserted.

The verifier now checks both guard paths for each recursive call. For the work queue, the index starts nonnegative and advances only when strictly below its representable length. The distance to the maximum representable index decreases at every recursive call. This works on duplicate entries and does not require a membership invariant just to prove termination. The [runtime guards](../../verification/verification-inputs.bfc) retain the empty graph, duplicate entries and three malformed proof inputs.

Add a built-in well-founded traversal over a typed graph with separate rules for shared nodes and active ancestors. Preserve the original index domain. Prove that all noncyclic paths fit within the original size and that the returned type and pool match the recursive specification. Reject a missing decrement at any of the five calls, bypassing the order guard, an altered exhausted result or a stale successor digest. Require every typed arena, including malformed references, and replay in the guest and the independent kernel. The full result, generalized traversal, verifier queue proof and release transition remain open. Unsigned.

## Iterations

On Apple silicon, visible o200k_base counts for the candidate BF2 slice, additional cases and initial harness were 13,741, 978 and 3,426. The failed reserved-name attempt logged 53, an initial build 857, a subsequent trial 800 and the refused and proved parser slices 151 and 846. Independent replay logged 535. Two harness response-shape failures logged 228 and 223. A timed-out candidate trial logged 604. The first two-stage build logged 13,561, a rejected unused fold element 160 and the interrupted traversal-based build 9,192. Subset and helper trials logged 588 and 231 on failure, followed by a successful helper trial of 2,024. A timed-out compiler trial logged 362 and the new seven-refusal run 511. These are selected local source and log measurements. Provider totals are unavailable.

The first combined verifier used the sum of unvisited blocks and the number of pending entries. Computing that measure required a whole-graph fold at each visit. The final version instead uses the distance from the queue index to the maximum signed index. Lean checks the signed bound, both guarded descent implications, the original failure and the list lookup implication. These arithmetic results assume the identified guards, list semantics and correctly typed inputs.
