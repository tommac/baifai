Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Preserve aliases when sharing typed tuples | Two records can agree on their first three words and differ in the last byte. A shared list can have several reachable lengths. | Let a BAIFAI result state that every previously valid index in every reachable prefix still denotes the relocated value. Require a typed relocation witness before sharing a physical tuple. Accept matching records at distinct addresses. Reject a changed final byte, type, epoch or shorter copy. | Unsigned. The conditional model passes. Deriving its premises from native execution remains open. |

The [Lean check](../../tests/retention_alias.lean) proves the capacity
bounds for an owned buffer with a valid 32-bit header and elements up to
16 bytes wide. It covers all prefixes of the one used length under a
common relocation map. It bounds a masked entry in the 65,536-byte
scratch space. For an active cache and well-shaped records, forwarding
requires an address inside the old half, equal types and complete byte
equality, and an existing nonzero forwarding address. Under immutable
decoding and a valid previous copy, updating a second handle preserves its
value and the forwarding entries of all other handles.

The [harness](../../tests/retention_alias.py) binds the review to the
source, the three collector fragments and the model by SHA-256. The
correspondence was checked manually. Lean 4.37.1 checked six claims,
including seven refusals and the two sides of the 131,072-element
cutoff. The refusals cover a type substitution, a last-byte change,
addresses below and above the permitted range, a missing forwarding
entry, a disabled table and a short record. Those examples use no
axioms. The general claims use only propext, Classical.choice and
Quot.sound.

The model assumes stable old bytes, typed lengths, a current collection,
valid readonly roots, faithful comparison and copying, and addresses
whose arithmetic fits the representation. It leaves cache lifetime,
native code, fault behavior, physical allocation and complete graph
traversal to separate checks. The test grants no authority to a new
runtime or a different set of proof inputs.

The first proof draft failed on unavailable list and order lemmas.
A second draft exhausted instance search on one compound control.
Using the available lemmas and checking the conjuncts separately
retained all claims. The final proof, harness and successful JSON
report measured 1,550, 719 and 338 visible o200k_base tokens
respectively. Provider totals were unavailable.
