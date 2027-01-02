Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| State byte framing, two-octet order and masked shifts inside the compiler | Four [result compositions](../../compiler/successors/encoding-results.json) pass strict checking. The pointwise one-byte result, equivalent reordered shifts and a direct spelling of UTF-8 framing without the delegated byte framer remained unproven. Larger widths exhausted trial deadlines. | Before expanding nested encoder calls, match each pure result against a separately pinned expression using callee identities and every operand. Add an octet lemma for the 256-byte lookup and a rule for ordered concatenation. Check the full length, byte positions and values for both endiannesses on all words. Require the same contract to reject swapped halves, altered shift counts, corrupted lookup tables and character counts substituted for UTF-8 byte counts. | Unsigned. Four strict successes in a separate candidate. The byte lemmas are external and the additional native proof rules remain open. |

The sidecar specifies only postconditions. It was applied to the
member-checked compiler source without changing a body, precondition,
measure, effect or limit. The guest `build-total` cross-check and
`check --strict-total` succeeded on the resulting 182-function candidate
with program ID `1c49c7f02dcdf1218f113bdcf68743a1bd01ce26f3406dcc7b7650e42caec705`.
This ID covers those four additions in isolation. Combining other result
families requires a fresh replay.

The native composition rule compares the exact sequence of operations,
including referenced helpers. Its acceptance alone does not specify the
helpers. A separate Lean 4.37.1 replay on this candidate's inspection used
the [byte projections](../../tests/self_proof_bytes.py) and the
[rotation theorem](../../tests/self_proof_words.py). The 12 byte lemmas and
`rotateResult` used only standard axioms. These claims assume faithful
inspection, projection and primitive semantics.

- `bin.raw_bytes` prefixes the original payload with ULEB128 of its byte
  length modulo 2^32. `exactRaw` uses `exactVar`.
- `bin.raw_str` applies this rule to UTF-8 bytes as specified by `exactText`.
- `bin.u16_le` emits the low octet followed by the next, as specified by
  `exact_u16_le` and `exact8`.
- `sha256.rotr32` masks to 32 bits before and after combining the two shifts.
  The counts are reduced modulo 64. A conventional 32-bit rotation is
  intended only within the usual count range. No security claim follows.

Four trials altered one full-compiler body at a time with the postconditions
held fixed. Replacing the UTF-8 payload with empty bytes, moving the length
after the payload, shifting by seven instead of eight and changing the
complement from 32 to 31 each produced `E_COUNTEREXAMPLE` on the expected
function. An earlier test accidentally accumulated changes. The corrected
trials checked the exact one-body differences before counting them.

The native result for `bin.u8` remains open. The list packer in the guide
is surface syntax. Neither attempted wire opcode assembled. A direct result
requiring length one and the precise first byte assembled but did not prove.
The proposals for `bin.len_u32_bytes`, `bin.u32_le`, `bin.i64_le`,
`bin.u32_be` and `bin.u64_be` receive no credit here. A run including
the fixed-length prefix timed out after 480 seconds. The reduced
`bin.u32_le` trial exceeded 16 seconds with the result and completed in
under 0.1 seconds without it. The latter was a timing control only.
Two broader experiments were stopped after selecting the four passing
results. Interruptions and timeouts count as missing evidence.

Trial files and rejected diagnostics were retained in
`target/encoding-trial`. The sidecar measured 363 visible o200k_base tokens,
eight unsuccessful diagnostics 1,454, four isolated full-compiler
counterexample logs 910 and the two Lean logs 970. These counts exclude
provider totals and model internals.
