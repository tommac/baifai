Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Preserve agreement through a tail transfer and a saved return | Ordinary child calls can occur in a precondition, the recursive measure, a body, a postcondition or the suffix restored from a saved caller. The caller’s depth bound must hold for every such region. | Teach the BAIFAI verifier to propagate a caller’s signed depth bound across all saved contexts. Require unchanged complete replies, including failures and charges, when two child runners agree at the smaller remaining depth. Refuse a proof that uses the callee’s room for a restored caller. | Unsigned. Nine [turn and resume lemmas](../../tests/tail_depth_turn.lean) lift the bound through projected regions, trace, elision, transfer and restored state. A guest rule remains open. |

Lean 4.37.1 checked all nine results against the batch and region proofs on Apple silicon. Only propext, Classical.choice and Quot.sound were reported. The results assume faithful inspection, the same machine parameters and runner agreement for ordinary child entries. Establishing the bound for all saved frames and applying it at invocation are separate steps.

Three provisional runs reached reduction limits, with an additional unresolved charge goal in the first. Factoring trace, skip, suspension and charge agreement avoided expanding the interpreter. The failed logs measured 1,354, 142 and 71 o200k_base tokens. The fourth interface check passed, followed by the full dependency replay. The proof source, combined replay input and successful axiom report measured 1,219, 3,090 and 201 visible tokens. Provider totals are unavailable.
