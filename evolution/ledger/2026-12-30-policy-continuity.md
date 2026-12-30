| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Preserve a policy across the very next edit | The 2.3.0 guest accepted a new postcondition and reported the approved policy. An immediate empty edit on that artifact failed with the same pin. | Represent a pinned transition as one checked value binding both complete requirement sets to the external policy. Refuse an added protected name or contract before writing. A pure helper without a contract must still admit the next empty edit. | Regression reproduced. Checked transition proposed, unsigned. |

Run `python3 -B tests/guarantee_continuity.py target/cli/baifai target/baifai/rebuilt.bf`.
Guest `2318b9bd1b3c` with compiler `e1ecab698581` improperly accepted six
cases. A precondition, postcondition and alias of a protected declaration
each passed under both pin modes. The new postcondition was true. The
failure concerns authorization to add it. The original base and policy
were prepared separately on the approved test fixture, before any edit.

The tests cover the two pure guide commands and do not grant execution
authority or establish runtime refinement. Visible `o200k_base` tokens with
tiktoken 0.12.0 were 88 for the fixture, 4 for no-op enrollment, 108 for
the first accepted postcondition patch and 1,687 for the regression test.
Counts exclude prompts and replies. Provider totals are unavailable.

The same six undesired approvals reproduced on the original release candidate
41f7551055f1. The fix compares every protected name on a pinned transition
and keeps alias filtering only for the historical unpinned comparison.
The changed declaration including its part header took 224 visible tokens,
up from 208. Run the controls under make guarantees before promotion.
