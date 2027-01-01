# Bound live activations independently of logical calls

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Measure live VM activations separately from logical depth | The guest exhausted its stack at 500,000 calls. The new loop passed one million, preserving the logical depth refusal. | Require a bound for self and mutual transfers. Check exact step counts and reject stale evidence or a changed return. | Execution tested. Unsigned proposal for activation bounds and continuation proofs. |

## Observation

With room for 500,010 logical calls and 5,000,000 steps, the original guest
command `cc2373d26f00` exhausted the machine stack on a 500,000-call
countdown. Peak resident size reached 1,412,825,088 bytes. The depth limit
also protects the operator from excessive work. A call in tail position
must still count, including when an intervening function has a contract.

## Open language proposal

Allow a function to state a bound on simultaneously live activations.
Report peak activations, logical depth, delayed result checks and trace
records separately. Bind evidence to the entry, module, runtime and
configuration. A change to one budget cannot relax another. Reject
evidence for different bytes or a different contract policy.

Require the same activation bound for 50 and 500,000 tail transfers in
the countdown. Adding an operation that needs the result must invalidate
that bound. The default depth refusal, every step boundary and the
failing postcondition in [the guest tests](../../tests/tail_vm.py) must
still agree with the reference execution. Require a separate accounting
of retained data when a trace or a deferred postcondition needs it.
The rebuilt command enforces logical limits but exposes no such
activation evidence. Unsigned proposal. No population change.

## Build and execution evidence

On Apple silicon, the original integration workspace at `665ec28f`
with concurrent verifier changes produced two guest stages that agreed
on SHA-256
`3e291affff1925ec69b738679d27766969c8fd6999c06906bb4012cde53cfb94`
for the command and
`8d8e857feb6d0208aca72cbeeda48d5cb07b154b2f94ff0d9b9364f89b56b828`
for the VM. The compiler digest began `e1ecab698581`.
At the 32 MiB guest memory setting, the checked-in countdown and mutual
recursion tests took 3,500,009 and 4,000,020 ordinary steps respectively.
Additional guest module `d80eea588992` completed 1,000,001 self transfers
with swapped arguments and 1,000,001 mutual transfers under that setting.
This observes a configured heap limit, not total process memory.

On identical input bytes, 139 exit status, stdout and stderr comparisons
with the original guest agreed, including traces and exhaustion during
returns. The 57 step boundaries, output, mocks, decreasing measures,
caller witnesses, missing permission, postconditions and non-tail traps
have persistent controls. Two more byte comparisons covered calls inside
a precondition. At the default step setting all three probes passed.
With ten ordinary steps the contract allowance was 500,000. The first
probe used 499,995 contract steps. The next two failed on step 500,001
in the precondition and in a delayed body return respectively. Both
exact call stacks are checked in the harness.

`make tail-check`, `make guarantees`,
`make self-proof`, `make guide`, `make silent-check`, `make parts-check`
and the native backend checks passed. The replies harness passed its
81 answers, 200 value pairs, 40 random replies and 300 damaged inputs.
The Linux gate now requests all three tail targets. The workflow syntax
was checked locally. No hosted run was performed.

## Proof boundary and open obligations

The strict checker used induction on the nonnegative countdown in
`carry` to prove preservation of the second signed integer argument
under BAIFAI's checked semantics. The test binds its proof report to
the exact guest artifact, SHA-256
`159adcdc2471f8a61bab9c8b9d91c2bb29a38895b29a1363fb550adf82eb2d24`
in this build. Changing the transported value refutes the unchanged
postcondition. A separately assembled mutant still fails at execution
with trust requested. The proof assumes the checker and its semantics.
It does not establish interpreter or native refinement.

Open proof proposal for the new VM helpers and backend transfers.
Express equivalence between an ordinary continuation and a delayed
return, including exact cost, value, observable effects, failure site
and pending checks. Prove that discarding a caller preserves these
results on a validated control-flow graph. Reject a changed return
column, removed tick, skipped check or duplicated effect. Existing
strict checks cannot certify these whole modules. The native strict
attempts had the same diagnostic counts by function and failure kind
as the originals, 106 on ARM64 and 142 on x86-64. In both versions
`returned` ran out of verifier paths. A 90-second strict check of the
rebuilt VM timed out. With 260 seconds per VM, both the original and
the rebuilt module timed out. These attempts establish no equivalence.
See the separate
[native](2027-01-01-require-native-tail-transfer.md) and
[Wasm](2027-01-01-wasm-tail-transfers.md) records.

## Retained attempts and measurement

An assertion in a function was refused with `E_ASSERT_CONTEXT` and an
out-of-order block with `E_COMPACT_SYNTAX`. The first mixed chain
through `outer` and `wrapped` charged 56 instead of 57 ordinary steps.
Retaining each pending check's preceding return cost fixed that loss.
The original discrepancy is retained locally in `target/tailcheck`.
A scratch trace suffix selected the assembler by mistake. Renaming it
left the seed digest intact. Guide runs at 30,070 and 29,704 characters
exceeded the limit. The passing run used 29,076.

Visible o200k_base counts were 4,539 for added VM lines, 1,959 for the
guest harness and 231 and 718 for its two fixtures. The harness and deep
fixture previously measured 1,664 and 160. Nine intermediate VM inputs
totaled 6,917, eleven fixture snapshots 1,575 and three local comparison
scripts 805. Counts overlap. They exclude prompts, logs,
documentation and other agents' edits. Provider totals are unavailable.

## Release integration at `29cec94c`

The standalone command differs from the original workspace. Its clean
build starts from the two programs verified against `toolchain/start.txt`.
Both native tests and the guest and Node regressions passed on the
second-stage core. The first attempt to regenerate demands used a core
without the short front end. It could not reproduce two Python rows.
The standalone command reproduced those rows. The existing short-form
timeout control was retained. An explicit request for a frame bound
remains unsupported. The new demand therefore stays open.

The old 20-million-step loop test could not get peak memory here because
`time -l` failed at `sysctl kern.clockrate`. A local probe measured the
child's own `wait4` peak RSS in Darwin bytes, requiring a successful exit,
positive measurement below the same 20,000,000 bytes and the exact sum
199999990000000. This run measured 1,327,104 bytes. Require future frame
evidence to identify the counter, unit and runtime. A missing reading,
zero or a wrong unit must grant nothing. The old and trial demand fixtures
measured 239 and 288 visible o200k_base tokens. The proposed frame check
measured 307. Provider totals are unavailable.

The release candidate incorporates the exact draft tree of `7db7ff3d`.
Its existing cross-platform peak RSS test takes precedence over the local
probe. Its two correctness repairs and proof checks remain in place.
The tail changes are a separate 2.3.2 candidate.

Demand: tail-transfer-evidence
