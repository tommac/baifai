Demand: arithmetic-in-proofs

| Iteration | Observation | Recommendation and acceptance test | Status |
|---|---|---|---|
| Transfer both quotient exclusions | Strict checking left three overflow diagnostics in the v3 compiler. Two guard division or remainder directly. One divides a wrapping product by its second factor. | Let the prover retain a rejected conjunction through two returning branches, including a literal left shift to form the minimum. Require the exact operands, check zero and signed overflow independently and reject bypasses. Accept an independently renamed program. | The guest now proves safety for the three unchanged definitions. More general compound guards and result contracts need separate evidence. Unsigned. |

The two false edges imply a nonzero divisor and exclude the pair of the minimum and minus one. For that divisor, the wrapped product is the minimum only if the first factor is itself the minimum. [Tests](../../tests/self_proof_quotients.py) check the same guest node IDs under new names and replay eleven failed mutations, including an eager division and a wrong factor whose witness is 2^62. Lean 4.37.1 checks the arithmetic implication, assuming the guard facts. It does not prove guard extraction, VM refinement or native execution.

The scratch Apple silicon guest build reduced direct diagnostics from 18 to 15. The first Lean attempt used a reserved name and failed. Its log and the successful replay used 35 and 23 visible o200k_base tokens. The build log used 1,587 and the two test logs used 785 and 821. The declaration replacement and harness used 936 and 1,975. Provider totals are unavailable.
