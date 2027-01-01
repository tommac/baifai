Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Connect the lookup checker to VM option handles | All five compiler lookups satisfy the abstract checker. A VM returning the wrong cached byte and an absent tag for successful dynamic lookups changed all five answers. | Let BAIFAI state how each VM slot represents an option across heap extension. The strict proof must bind the reserved byte slots, dynamic tags, payloads and sorted search to each original node. Reject the two wrong stores and a reversed search. | Eight Lean claims checked on the projected paths. General BAIFAI rule open. Unsigned. |

Run `python3 -B tests/vm_collections.py CLI GUEST`. The [test](../../tests/vm_collections.py) strictly builds the BAIFAI lookup checker and reassembles the original five compiler nodes with identical IDs. The [proof](../../tests/vm_collections_lean.py) connects the projected checker to the 256 cached byte options, list and map result allocation, preservation of existing payloads, and map search hit and miss behavior. It proves midpoints with 64-bit operations. Bytes and lists default to zero. The integer, string and byte-key maps default to −1.

This assumes faithful inspection and projection, resolved and correctly typed inputs, primitive indexed reads, ordered key comparisons, sufficient fuel, heap length below 2⁶² for allocation and map length below 2⁶³. The comparator implementation, sorted map construction, full instruction execution, native backend and whole-compiler self-proof remain open.

On Apple silicon 19 interpreter calls passed, including negative and boxed out-of-range indices, boxed results, missing keys and empty maps. The mutated interpreter changed five of five successful reads. Eight corrupted inspection records and three separate Lean mutations failed as required. The first Lean attempt lacked congruence of comparison at equal indices. Five captured attempts used 622, 103, 217, 189 and 1,146 visible o200k_base tokens. The test files used 3,231 and 4,186. Provider totals are unavailable.
