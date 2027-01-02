Demand: equal-values

# Reuse a verified result under equality of all observed inputs

On v2.3.2, running a file checked a decoded module, then checked the returned module again. Checking can extend the type table. Comparing table lengths or relying on a successful first verdict would lose evidence. The first initialized table had 9 entries on Astra and Sol and remained at 9. On the ray tracer it grew from 14 to 15, on the compiler from 133 to 154 and on the VM from 271 to 292.

| Iteration | Observation | Proposal and acceptance test | Evidence |
|---|---|---|---|
| Reuse the type key | A missing key caused a second call with the same table, index and walk allowance. | Recognize equal pure calls after a successful return. Preserve the first stop and the original insertion position. | Implemented locally. The kernel checks the fold and the stopping case. A change to the insertion index fails. |
| Reuse the checked module | The node traversal carries a whole module through 23 functions. It reads only nodes and primary names in addition to the supplied type pool. | Generate a checked record of the fields observed through calls, tuples and loops. Allow reuse only if the complete inputs so observed are equal. Reject a raw type read in a transitive callee, a stale index, lost diagnostics and a missing fallback. | Two guest builds. The first recalculated the original seed. The second returns it directly and covers the legacy server too. The general language feature remains open. |
| Preserve load failures | A successful group check covers the same ordered siblings. A stored ID can still disagree with its key. | Extend the rule to prove the same first refusal, even if a pure helper can stop. Require a changed sibling ID, missing membership, a changed walk bound and an invalid digest to stay refused. | The local test harness checks the projected instructions and the [Lean statements](../../tests/loader_reuse.lean). It does not authorize reuse across processes. |

The requested general capability would emit the equality proof and the read set with their source and compiled identities. Require a fresh proof if any callee, input, policy or limit changes. A failed proof retains the original work. This is unsigned feedback. No gene, release decision or change to the prover's authority is implied.

The first Lean attempt failed on implicit types and a missing lemma. A later flag proof introduced a native decision axiom and was replaced by a kernel proof. The first group proof used an unavailable lemma and the type-walk proof used a reserved name. The initial comparison harness mishandled a branch-local value. A detached compiler invocation exhausted the existing 8192 MiB cap. Both pinned guest stages succeeded through the normal build with that cap unchanged.

On physical macOS arm64 the seven initial declaration extracts used 5,511 visible o200k_base tokens. The two sets of replacement declarations used 5,600 and 5,834 respectively. Ten saved Lean logs including failed attempts used 15,423. Counts include repeated text, exclude tool internals and are not provider totals. No model benchmark responses were generated.
