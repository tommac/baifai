Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Check exact digit and depth results with the guest | Three [postconditions](../../compiler/successors/scalar-results.json) obtained native return-path proofs. Seven related claims remained open. | Extend the symbolic term checker to retain literal values and typed empty lists and to distinguish shift, optional byte and slice terms by opcode and operands. Preserve both match arms and their payloads. Reject changed offsets, error text, cursor increments and fallback values. | Unsigned. The three contracts passed guest build-total and check --strict-total. Isolated faults in both increments and the lowercase hexadecimal offset produced counterexamples. |

The member-checked source with only these three added contracts yielded program `cd04d2fbcc3dde13fbe849943f28c1fa6fce86f2dd994e0eb2bfcb640659cd0a`. The required values follow the [guarded result equations](../../tests/self_proof_results.py). Every signed input outside the three ASCII ranges must yield absence. The depth operations add modulo 2^64 to distinct fields and preserve every other field. No domain, body or limit changed. This establishes the guest verdict on the candidate. Runtime refinement remains open.

The trials could not prove the complete results of `bin.byte_u`, `bin.slice_u`, `bin.read_u8`, `bin.read_slice`, `vm.checked_neg`, `wire.parse_u32_json` or `check.term_targets`. The current pure term rules leave unsupported operations in each body. Direct equality, branch joins and case-specific obligations all left gaps. Keep the full contracts as acceptance tests when extending those rules.

Visible o200k_base counts were 635 for the added postconditions, 14,332 for the successful strict build log, 1,728 for the three negative controls together and 2,496 for six retained failed trials. The first trial serialized the signed minimum imprecisely and the guest rejected it. The next trial used the exact integer. Provider totals unavailable.
