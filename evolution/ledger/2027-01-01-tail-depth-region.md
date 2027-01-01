Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Carry an ordinary call bound through an entire region | Agreement of two nested runners at smaller remaining depth must cover both the instruction batch of an ordinary block and the batch before a tail transfer. | Give BAIFAI a compositional rule for replacing a nested runner under a depth guard. Require equal full replies on every ordinary block, tail prefix and loop exit. Reject a different child depth or a step that uses another context. | Open guest rule. The [region composition](../../tests/tail_depth_region.lean) has five externally checked results. |

The result lifts child agreement to the projected VM region under the
signed call-depth guard. It retains failure replies, result handles and
the projected store. It assumes the same interpretation of primitive
operations and branch selection. The region proof alone does not select
the initial call bound or establish native execution equivalence.

An early local check used a stale compiled dependency missing the frame
depth theorem. The corrected check used the new dependency and the actual
batch proof. Lean 4.37.1 reported only the three standard logical axioms.
Both snapshots used the same 769 visible o200k_base tokens. Provider totals
are unavailable. No population vote.
