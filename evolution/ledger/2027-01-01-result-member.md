Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Prove membership while scanning a recursive group | The raw guarded round-trip accepted the pinned nonmember binary. The public driver already rejected it. The [successor](../../compiler/successors/member-checked.bf2.json) remembers whether a resolved sibling was the current node. | Give a counted BAIFAI scan a native membership invariant for the prefix visited. Require a witness in the actual key list at success. Preserve success for the valid pair, reject the absent key and changed standalone ID, and refuse all six altered initializers, updates and exits. | Unsigned. The [kernel proof](../../tests/result_member.lean) covers the projected scan and all three successful decode paths under key enumeration and length assumptions. A native rule, complete format validation and maximality are open. |

The first integrated build lacked the two pinned verifier images. Restoring
both from the same guest build exposed an incorrect comparison between
the declaration fragment's empty alias table and the base alias. The
constructor now preserves the original table. Later callers ordered their
dependencies differently. Using the names in the inspected equations fixed
the application without changing the rule. The earlier comparator replay
also caught an incomplete dependency during parallel development.

Visible o200k_base text counts for the fragment, test and proof were 10,861,
4,492 and 6,049. Ten intermediate Lean outputs contained 343, 1,538, 823,
315, 0, 6,399, 2,470, 0, 553 and 0 tokens. The alias and application
diagnostics contained 375 and 674. Provider totals are unavailable.
