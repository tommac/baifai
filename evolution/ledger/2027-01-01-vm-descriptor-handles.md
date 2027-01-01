Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Preserve the checker's four input words | In a private VM with one altered store, the checker accepts [0, −9223372036854775808, 1, 0] on the same checked bytes. | Let BAIFAI prove that allocating the entire argument vector preserves each comparison in the final arena. Refuse the altered store. | Checked in the projected integer model. Production mapping open. Unsigned. |

# Compare from the final arena

**Observation.** Proving a checker over integers leaves open whether it reads the integers presented to it. Replacing the payload of every boxed integer with −1 makes the existing checker accept an invalid descriptor even with runtime contracts enabled. The original guest VM returns 0 in five body steps. The deliberately broken guest VM returns 1 in nine.

**Proposal.** Permit a BAIFAI result contract over a list of allocated argument handles. Relate the initial arena, final arena, original values, literal comparison outcomes and returned verdict. Require a proof that subsequent allocations preserve earlier reads and that handles cannot collide with the fallback code. Derive the storage bound from the number of arguments and keep the whole signed input range.

**Acceptance test.** The [transition replay](../../tests/vm_transition.py) must prove the comparison with any inline integer literal after all later arguments have been allocated. Check a four-word descriptor through the VM graph against the loaded rule. Require an admitted descriptor to produce the specified result on every pair of target inputs. Reproduce the changed verdict under the one-store mutant in the Lean model and the guest VM.

**Boundary.** The [proof](../../tests/vm_transition.lean) extends the [body control proof](2027-01-01-vm-transition.md). It discharges the symbolic integer observations in an append-only arena of kind and payload pairs. For a list of length n, the initial length plus n must be at most 2⁶². The four-word checker and two-word target use separate arenas. The meaning of the inspected VM's operations, translation from inspected SSA, scalar field projection, adequate comparison fuel and entry to the checked body remain assumptions. The changed guest VM is a private failing control. This grants no production authority.

**Attempts and measurement.** The first draft left tag-bit equalities unresolved and attempted kernel decisions before simplifying tuple projections. Reducing those expressions explicitly preserved all inputs. The two drafts took 1,634 and 1,749 visible `o200k_base` tokens. The integrated Lean and Python tests took 6,303 and 3,753. Provider totals are unavailable.
