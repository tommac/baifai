# Remember comparisons of wrapping expressions

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Remember comparisons of wrapping expressions | All 20 valid branches passed and 17 negative controls were refuted. | Match repeated wrapping additions. Prove the boundary case and refute checked or saturating substitutions. | Branch controls tested. Wrapping expression comparison open. Unsigned. |

## Observation

The [branch checks](../../tests/guarantee_branches.py) exercise the
[three previously blocked rules](2026-12-29-paired-edit-trial.md) on
their original domains, plus a parameter comparison and a nested
decision over all signed 64-bit pairs. For each rule the four versions
change only the first branch. Each keeps the original result contract.

With guest compiler `e1ecab698581`, command `080fc6f0b9a8` stopped at
`clock_hour_after` with `E_TOTAL_UNPROVEN`. A separate measurement
continued past refusals. All 20 valid versions remained unproven.
Guest command `5c7a16744027` proved all 20. Source digests, raw module
digests and program identities matched across runs for all 37 builds.

Both commands refuted the same 17 controls with 13 result violations,
three divisions by zero and one overflow. Each witness and an explicit
failing input reproduced the trap on the corresponding raw guest
module. For the eager selection after a branch, inputs (23, 0) and
(22, 1) returned 7 and 22. Input (23, 1) exposed the invalid exclusion.
The new run made 124 raw VM calls and 88 calls on certified images.
These calls are tests. The strict proofs cover the stated contracts,
safety and termination under the guest checker's semantics. VM and
native refinement remain open.

A separate stress probe used `case` with 257 explicit keys, 100 through
356, each returning 7. It required `(!= $ret 23)`. Both commands
proved fallback 0, refuted fallback `$0` at 23 and found division by
zero in fallback `(/ 1 $0)` at 0. These runs took 10 to 34 seconds
per build and stay outside the fast suite. They exercise a long path
without establishing how many facts the checker retained internally.

## Proposal and acceptance test

Both commands still left comparisons of a repeated `w+`, `band`,
`sadd` or `bits` expression against 23 unproven. Start with wrapping
addition of an immutable argument and a literal. Match a branch fact
at a return only for the same operation, operand identities and
64-bit values. Keep the existing limits on stored facts. Local
register numbers can name unrelated expressions in different regions.

Prove all four branch rewrites of this function over its full domain.

```bfc
!bf2 feedback
fn f(I)->I ! (== $ret (if (== (w+ $0 1) -9223372036854775808) 8 9)):(if (!= -9223372036854775808 (w+ $0 1)) 9 8)
```

On `5c7a16744027` the original remained unproven. The raw VM returned
8 at MAX and 9 at MIN, zero and MAX − 1. Replacing only the body's
`w+` with `sadd` violated the postcondition at MAX, while checked
addition overflowed there. Changing only the body's literal 1 to 2
violated the postcondition at MAX − 1. Keep all three counterexamples
and replay them on the matching bytes.

Unsigned proposal. No signed population change.

## Measurement

The first harness covered 16 controls. The second added the eager
selection and checked the program identity in the guest reply. Visible
`o200k_base` counts were 2,086 and 2,195 for these snapshots, plus
2,577 for six probe scripts and six individual source probes. The
6,858 tokens include repeated attempts. They exclude other generated
variants, prompts, command output and reports. Provider totals are
unavailable.
