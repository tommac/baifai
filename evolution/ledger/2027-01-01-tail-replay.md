Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Preserve the starting call during diagnostic replay | The fast chain may discard frames and defer their ticks. A failure after this transfer can only be reconstructed from the original state. | Have BAIFAI prove that a retry restarts with the same arguments, state and authority, and that every transfer advances the bounded clock. Reject the changed replay flag, clock and entry in the [chain checks](../../tests/tail_chain.py). | Open. The supplied sequence must still be proved for every actual turn. |

The two-stage 2.3.2 build produced CLI 820f8e515921 and VM 8d8e857feb6d.
The extracted start, restart, completion and invocation equations and the
reviewed loop and counter graphs yield 19 additional Lean results. The
same run rejects 12 new altered instructions. Comparing the 2.3.1
invocation render against its previous version gave identical bytes.
A depth branch needed the context unfolded before simplification.
A scratch test ran in the wrong directory. The first detailed-retry
mutation indexed the wrong instruction. A stack-size lemma needed the
signed equality rewritten before arithmetic automation.

The eight successive logs used 903, 655, 136, 253, 796, 761, 701 and 974
visible o200k_base tokens on Apple silicon. The chain proof and test
harness used 2,644 and 2,710. Provider totals are unavailable.

A second pass added all 40 blocks of `vm_invoke_body` from the new
interpreter. The first projection overwrote the node's regions field
while adding its key. With both fields preserved, the refreshed Lean
check covers precondition routing and strict decrease on a supplied
recursive measure. There are 22 additional kernel results and 17 new
negative controls in this revision. The final harness and proof inputs
used 3,102 and 3,635 tokens, and the final two logs used 757 and 1,008.
The supplied measure still needs to be linked to the correct ancestor
at every call. The region interpreter remains a callback.
