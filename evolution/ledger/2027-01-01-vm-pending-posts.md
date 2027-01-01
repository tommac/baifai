Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Preserve pending contracts across tail calls | The 2.3.2 VM separates postchecks from invocation. Every discarded frame must be the identity for postchecking. A saved result still needs the original context, node and arguments. | Have BAIFAI prove that skipping frames preserves the ordered sequence of required checks. Require the [guard mutations](../../tests/vm_tail_post.py) to fail, then detect a reversed unwind, a missing charge and a replay against the wrong state. | Open. Five Lean claims cover the postcheck fold, conditional on the return order. |

The source beginning fcac1c54b523 built image 8d8e857feb6d with the pinned
guest. A first proof needed explicit reduction of the trust flag. A second
attempt indexed a nonexistent operand of the list append mutation. All five
faults were then rejected. The source and binary are separate from the older
VM and no frame budget was changed.

On Apple silicon the three logs measured 841, 132 and 258 visible o200k_base
tokens. The proof and test used 653 and 1,678. Provider totals are unavailable.

The subsequent projection of all eight unwind blocks adds four Lean results.
A signed counter reads each saved frame in reverse order and terminates at
zero or the first failure for any representable stack. The resume callback
is arbitrary. With postchecking as the callback, the earlier equivalence
now applies directly to the saved stack. All 11 altered graphs were
rejected. The first rewrite of the loop did not elaborate. A case-specific
simplification succeeded. The two logs used 438 and 191 visible tokens,
and the extended Lean and Python sources used 1,829 and 2,204. The full
charge, body resume and trace observations remain open.

The continuation proof now checks the actual projected blocks of
`vm_resume`, `vm_finish` and `vm_charge`. It keeps the resumed caller,
callee result, next instruction, return trace and deferred charge in
the stack theorem. A positive charge beyond the callback budget must
return the resource error. The primitive budget, storage, nested region
interpreter and diagnostic details are still outside this projection.

The first proof needed let reduction before splitting on cache presence.
One altered charge used a configuration slot instead of a signed amount.
The harness refused to count a type error. The corrected mutation reached
the intended theorem. All fifteen kernel results and sixteen negative
controls passed on the pinned graph. The four logs used 893, 266, 385
and 266 visible o200k_base tokens. The Lean and test inputs used 2,944
and 3,114. Provider totals are unavailable.
