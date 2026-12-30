| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Carry record names through type checking | A local record with one missing field lost all names at tuple lowering. The guest recovered them from the same source on failure. Unnamed tuples of the same shape cannot establish a field name. | Preserve a field origin table separate from module identity. Carry the original path through nested records and imported signatures. Refuse to name a field with missing or stale origin evidence. Require unchanged compiled bytes, all error locations and the full possible range for repeated types. | Local direct result gaps implemented. Nested and imported origins proposed, unsigned. |

The original guest failed `tests/diagnostic_fields.py` on the first missing
field. Guest core `466eb26af9ef` with compiler `e1ecab698581` passed 22
unique, 18 ambiguous and three unrelated return errors. The controls run
under the guide check and use build-total, assemble and self-build. Each
error retained its code, alias, coordinate, node ID, expected and found
types and local scope. No failed module was written or repaired.

For the six 14-field errors in `tests/diagnostic_baseline.py`, the text
replies fell from 594 to 120 tokens for a unique omission and from 588
to 132 for an ambiguous one. Default JSON fell from 1,640 to 1,518 and
from 1,620 to 1,479 respectively. The full evidence still costs more than
the text summary. The completed record and repaired six-fault program
retained their artifact digests. The earlier five failed rounds stayed
unchanged. This is a diagnostic improvement only.

Visible counts used tiktoken 0.12.0 and `o200k_base`. Six declaration
submissions took 4,612 tokens including unchanged context. The focused
test file took 955. A preliminary self-build invocation rejected the
unsupported link option. Building beside the imported module succeeded.
Counts exclude prompts and other command output. Provider totals unavailable.
