Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Separate loader evidence by VM edition | The 2.3.2 tail-call VM changed 15 compiled bodies and added 25 declarations. Both earlier instruction checks refused this VM. | Let BAIFAI prove that a decoded body with no calls cannot schedule a tail call. Keep the initial PC, register vectors, skip count, postcondition result and release identity explicit. | Projection and runtime witnesses for two call-free modules. General tail-call and invocation refinement open. Unsigned. |

# Separate call-free entry from tail-call execution

Unsigned proposal. No signed population change.

**Observation.** The 2.3.2 candidate at 40df4c39 moves the initial PC into `vm_start`, calls `vm_invoke_body` through `vm_chain` and `vm_turn`, and checks the result through `vm_finish` and `vm_post`. The 2.3.1 projections first failed on the changed return and body dispatch. The [loader replay](../../tests/vm_loader.py) accepts a separately specified 2.3.2 source with `--vm-2.3.2 PATH/TO/vm_host.bfc`. It retains the original default VM expectations. The [projection](../../tests/guarantee_loaded.py) binds all three new VM images to their own pins. A changed source or a cross-edition profile grants nothing.

**Proposal.** Support a BAIFAI contract quantifying over a block's instruction vector. Prove that if the block contains no call then tail-site selection returns zero cost, preserving the original entry state and postcondition result operand. Bind the proof to the implementation of the selector and initial state.

**Acceptance test.** Keep all existing 2.3.1 controls. On the 2.3.2 interpreter rebuild both private faults, reject exchanged image identities and repeat the signed-extrema and resource witnesses. Reject wrong first PC, skip count, tail opcode, dispatch edge or post argument. Add a separate proof of deferred calls, return processing and trace replay before extending coverage to tail calls.

**Boundary and measurement.** The 436,583-byte interpreter rebuilt to the same digest as the release candidate. The original and two private faulty VMs passed the expected runtime checks, including six reversed branches and two wrong boxed results. These are development Mac observations. The Lean integer model has the original narrow scope. These checks confer no production invocation, tail-call, VM or native refinement. Retain failed attempts and the separate proof output with the gate. Provider token totals are unavailable.
