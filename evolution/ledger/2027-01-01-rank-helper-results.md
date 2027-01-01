Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Exact definition, operand and instruction selection in the loop checker | The guest did not discharge the structured result equalities for `rank_def`, `rank_arg` and `rank_inst`. [Independent kernel tests](../../tests/self_proof_rank.py) establish each result and uniqueness of the result allowed by each postcondition. | Give BAIFAI congruence for repeated pure map reads and structural equality through a join. Require all three original postconditions on unrestricted inputs. Reject tag 5 instead of 6, selecting slot 1 when 0 was requested, and accepting either the opcode or the operands alone. | All six Lean claims pass and changes to each body or postcondition are refused. General guest rules remain open. Unsigned. |

The tests pin the inspected v2 functions and both fallback dependencies. Lean 4.37.1 checks the projected body and postcondition over arbitrary partial integer maps, instruction tuples, signed comparisons and lists. Negative indices and missing values retain their fallback. The projection assumes the guest inspector, faithful pure operations, tuple representation and immutable reads. This proves three helper results. It leaves general loop proof soundness, executable refinement and resource limits open.

On Apple silicon the first attempt used the wrong tuple projection at a repeated call and an unavailable simplification lemma. The second failed to infer decidability for opaque postconditions. The final controls use the proved equivalences to exhibit concrete violations. Four captured attempt logs used 687, 648, 450 and 488 visible o200k_base tokens. The harness used 3,149. Provider totals are unavailable.
