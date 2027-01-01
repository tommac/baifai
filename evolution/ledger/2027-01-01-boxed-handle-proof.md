Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Preserve an input through allocation | Replacing one payload changed both extreme results on the same target bytes. | Prove that two allocations preserve both inputs. Refuse changed stores, changed evidence during replay and stale handle claims. | Checked for the projected integer path. VM mapping open. Unsigned. |

# Express value preservation through allocation in BAIFAI

Unsigned proposal. No change to the signed population.

**Observation.** The [loaded branch experiment](../../verification/loaded/README.md) initially assumed that a boxed integer lookup returned its original value. In a private VM copy, replacing the payload operand of `vm_mk_i64` with −1 made both signed 64-bit extrema return the fallback 10. The guest contract completed successfully on both wrong results. A Lean test now proves that the original allocation preserves both integers across appends in a projected arena. The test checks the compiled operand paths against the model. Their translation remains a trust boundary.

**Proposal.** Let a BAIFAI result contract relate the old and new arenas, the returned handle and every later extension of the new arena. Support word-level proofs of the low tag bit, the recovered slot index and exclusion of reserved handles under an explicit allocation bound. Bind these obligations to the actual compiled field reads and writes. Keep production VM refinement open until this translation has independent evidence.

**Acceptance test.** Check the existing i64 domain, including both extrema and −1, for a first allocation followed by a second allocation. Prove both reads preserve their input values and that the first handle cannot select the second slot. Reject replacing the payload with −1, reading the kind field, reading another register vector or losing the arena bound. Keep insufficient fuel and malformed evidence as explicit failures.

**Attempts and measurement.** A proof attempt about arbitrary odd handles failed on the inverse bit operations. Restricting that intermediate lemma to the actual allocation output preserved the full input domain and discharged the proof. The old interpreter and compiler binaries stayed pinned. The initial and final allocation proof drafts took 1,894 and 1,862 visible `o200k_base` tokens. The composed replay took 492 more. The complete regression harness grew from 6,923 to 12,883. Provider totals are unavailable.
