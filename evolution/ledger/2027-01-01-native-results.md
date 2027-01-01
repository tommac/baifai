Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Prove native ranking results by term equality | Thirteen ranking contracts remained open over arbitrary typed inputs. | Replay a typed proof term for every substitution. Reject each changed body and any missing dependency. | The guest proves the original thirteen. General replay and checker proofs remain open. Unsigned. |

# Replay acyclic result proofs in BAIFAI

Unsigned proposal, 2027-01-01.

## Observation

The guest strict checker left every one of the 13 declared ranking helper
results open. These operate on arbitrary maps, lists and tuples. Even
unusual instructions with surplus operands are part of their domain.
Symbolic execution, splitting Boolean cases and substituting equal terms
proved the results without altering a helper, precondition or postcondition.

The isolated guest probe built from 77a66b2e with the new tactic passed all
23 functions linked by the 13 original helpers in program
`8c233671d4a6130d3a03c7339bcc073f4cde57f89dd81f31b0d6e0eeefae2227`.
All 13 original aliases had solver `native-result-equivalence`. An initial
pass proved four, then nine after constructor decomposition and call
expansion. Length cases added one. Edge and fold proofs followed, and
bidirectional implications with constructor equality distributed through
a conditional closed the last signed-digit proof. An earlier probe command
also failed from a mismatched parenthesis and a missing tactic argument.
The negative module
`af03dc40525751f1c29854888b4ddcd06c0401ef0666d50b2cc10fddd6fc2575`
kept the requirements and changed the 13 implementations. The native
strict gate rejected all 13 with postcondition counterexamples, with no
overruled proof.

The scope is the checked, pure, acyclic SSA with proven ordinary callees
and supported total operations, as interpreted by BAIFAI. The native
guest checker ran on the local Apple silicon machine. Neither a compiler
backend equivalence theorem nor a proof of this tactic follows. No
operator permission, resource limit or external input policy changed.

## Open proof debt

The same probe importing the 33 tactic functions gave eight native
proofs, for q_at, q_failure, q_first, q_index, q_initial, q_length, q_ref
and q_straight. Twenty-five results remain open. The dependency closure
proved 53 of 87 functions in
`357dc1c01e6c7ba8342a2f0f64a66af9c541b52372267b4bd343b77137b69500`
before integrating other checker work. Five generated folds, push_unseen_blks,
total_ssa_insts_ok and total_ssa_blks_ok also lacked proofs. The existing
bfs_cfg measure went negative for an empty block list with a nonempty
pending queue. The witness is independent of the ranking helper inputs.
Early arbitrary-arena counterexamples for q_ext and q_reduce required
validating the resulting term ID. Their revised contracts remain open.
The isolated final BAIFAI payload measured 3,062 whitespace tokens
and 15,857 bytes, with 218 whitespace tokens and 2,120 bytes in the
negative test harness. These are source counts. Provider totals and
discarded draft token counts were unavailable.

## Proposal and acceptance

Give the checker a replayable proof term for each branch split, typed
substitution and finite constructor decomposition. Require checked
references to earlier terms, a valid fuel state through normalization,
exact lengths for lists, both implication directions and proofs for each
called function. Replay should bind to the input program and checker
semantics. Require a self-proof of the replay checker and of each open
helper result. Keep the 13 native results and the independent kernel
tests. Reject a changed map key, omitted list slot, changed result,
false branch assumption, mismatched callee, exhausted arena or stale
certificate. A repair to bfs_cfg must cover arbitrary admitted queues.

The combined gate tracks 36 routines including the cursor collector and both list helpers. Its [proof inventory](../../tests/guarantees/self-proof.json) requires a fresh, completely linked certificate for each of nine helpers. This stricter count excludes q_initial because its linked q_intern dependency is unresolved. The other 27 results are open under this standard. The queue index now decreases against the maximum signed index. Both formerly failing queue inputs and the malformed arena inputs pass the guest controls. The queue body's general proof is still open.
