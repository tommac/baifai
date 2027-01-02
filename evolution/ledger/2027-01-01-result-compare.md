Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Establish structural order and map laws on constructed heaps | Acyclic forward references let two lists with different contents compare equal. The inspected initial heap and allocations preserve the stronger descending invariant given live children and representable lengths. | Let BAIFAI derive structural order from constructors and certify live handles through allocation. Require the checker to reject a non-descending child, swapped map key and value, reversed byte order or a write that loses another key. Require a lookup by an equal key at another handle to see the write. | Unsigned. Lean 4.37.1 replayed [68 claims](../../tests/result_compare.lean) and [18 typed controls](../../tests/result_compare.py). Native derivation and operand provenance remain open. |

The guarded image with SHA-256 `2c6891f4e08dde0219fa41fe6382aae36cfc63efde109b87a1724236e451b53d` supplies the inspected instructions. The test binds the existing comparison and map proofs by digest. It compares signed tags and numeric fields, unsigned octets including UTF-8, nested elements and map pairs in stored order. Read after insertion and deletion covers equal and different key contents without assuming sorted rows. Key handles must be live and each scanned length must fit a signed word. This proves properties of projected instructions. The translation, host runtime and production of valid operands by every caller remain outside this proof.

Visible o200k_base tokens measured 13,449 for the Lean template and 3,248 for the harness. Fourteen retained failed trial logs measured 15,293 tokens, including the final unsuccessful rewrite under a local binding. Provider totals unavailable.
