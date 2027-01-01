# Require a bounded native stack at a named call

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Check native tail transfers across forwarding joins | The original ARM64 backend exhausted its stack on 13 million calls and missed a failing measure. | Offer a requirement for a native transfer. Reject a changed result column, a pending check or altered emitted code. | Transfer and trap regressions passed. Unsigned proposal for machine evidence. |

## Observation

The previous native backends recognized a returned call through at most 32 blocks and followed a jump only if it passed exactly one value. The same recursion could therefore run with one frame or exhaust the stack after an edit that introduced a join. A separate shortcut for clamped recursive measures ignored unrelated work in the measure. A division that should fail on the second call returned success on ARM64.

## Proposal

Allow an agent to require a tail transfer at a call in a target-specific build. Return the caller, callee, block, instruction, target and output digest, plus either the transfer mechanism or the operation that still needs the frame. Reject a required transfer if it cannot be checked in the emitted program. A request must leave argument evaluation, preconditions, decreases, result obligations and resource limits intact.

## Acceptance test

Use `tests/tail_native.py` to require transfers through 49 forwarding blocks, repeated and reordered arguments, a dominating register and calls between functions of different arity. Require refusal when the caller must check its result or the return selects another value. Alter a jump into a normal call in a copy of the emitted code and require rejection of the old evidence. A division by zero in the second measure must still trap.

## Evidence

The guest command `cc2373d26f00` exposed no such requirement in its schema. This is an unsigned proposal. The current change improves automatic lowering and checks behavior. It adds no annotation or stack certificate.

On Apple silicon, the old backend `5c241798891c` failed both 13,000,000-call forwarding cases with `E_STACK` and missed the division trap. The rebuilt backend `f24ac9d5ef88` reproduced itself byte for byte and passed all nine cases on guest module `e7610b11368e`, including 4,000,001 mutual calls and 6,000,001 tuple updates. The existing native test also passed its 27 traps, deep calls and memory checks.

The Linux x86-64 backend emitted ELF `f068d4e1354b`. A local Unicorn attempt failed on memory mapping. A Rosetta harness ran the emitted functions with a 4 KiB stack allowance, intercepting the runtime trap entry. All eight non-heap checks passed. This leaves Linux process startup, the Linux runtime, collection on x86-64 and physical x86-64 execution untested here. These runs do not prove general native refinement.

Two additional generated inputs extended the single-value jump chain. One ending at block 1,024 compiled and returned 13,000,001 on ARM64. The input ending at block 4,096 hit the guest assembler's 8,192 MiB limit before the backend ran. No execution claim applies to that case.

Visible o200k_base counts were 102 tokens for the failing measure probe, 410 and 331 for the two replacement inputs, 1,085 for added native source lines, 1,501 for the final harness and 1,676 for its generated module. The two longer inputs measured 15,512 and 67,736 tokens. The local Unicorn and Rosetta harnesses measured 709 and 743 tokens. Counts overlap and exclude provider overhead. Provider totals are unknown.

Demand: tail-transfer-evidence
