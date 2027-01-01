Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Prove a complete little-endian read across nested half reads | The v3 u16 reader accepts a wrapped cursor on empty input. At that same start u32 and i64 return EOF, but a symbolic signed-length sequence refutes the two wider results when the last half wraps. | Add a native result rule for two successive reads. Require width, input identity, both byte groups in order, the exact EOF result and a representable final cursor. Reject each altered shift, a missing check and a second call using the original cursor. | Unsigned. The [test harness](../../tests/self_proof_widths.py) checks three guarded candidate results independently. Native contracts remain open. No v3 reader is credited. |

The checked guarded image starts with SHA-256 `2c6891f4e08d`. Lean 4.37.1 checked ten claims over the inspected typed branches, calls, shifts and byte lookup, using signed cursors and byte lists of length below 2^63. For a legal start the value combines successive low and high byte groups and the cursor advances by exactly the width. Every invalid start returns the original u16 EOF error. Guest inspection, the translation into Lean and the correspondence between the typed operations and VM execution remain trusted. This gives no guarantee of allocation, resource sufficiency or native execution.

At length 9223372036854775807, the zero-filled v3 model returns success and cursor −9223372036854775808 at starts 9223372036854775804 and 9223372036854775800 for the four- and eight-byte reads. The witness is symbolic. The real guest ran 27 small v3 cases including three expected assertion failures, 24 guarded cases and three isolated faulty shifts. Each bad shift failed the same offset check as its unmodified reader passed.

Visible o200k_base tokens in the retained scratch logs were 112 for an unset compiler path, then 134, 983, 139 and 994 for the two Lean-only and two combined trials in order. The final harness measured 4,877 and generated Lean 4,123. Provider totals unavailable.
