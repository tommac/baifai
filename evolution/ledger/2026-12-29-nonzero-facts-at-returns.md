# Nonzero facts at a return

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Nonzero facts at a return | A nonzero divisor bounded above by zero still admitted zero in a result check. | Exclude impossible zero branches even across both signs. Replay all three guarded-division rewrites. | Guest checks tested. Unsigned. |

## Observation

The [guarded division pilot](2026-12-29-preserve-the-required-fallback.md)
reached a path with a divisor in [-1, 0] and a separate fact that it was
nonzero. The projected state retained both facts. The checker still tried
the zero arm of the postcondition on that path. The same loss occurred
without division when a function returned its fallback at zero and a
constant on either side.

## Change and test

`verify_body_exits_post` now applies `dbm_exclude_zeros` to each projected
exit before entering the postcondition, as the checker already does after
a precondition. An integer at most zero that is nonzero is at most −1.
Likewise an integer at least zero that is nonzero is at least 1. Neither
inference transfers a fact from one path to another.

In an isolated guest build (CLI digest prefix `7011ac8fef8e`, guest
`e1ecab698581`), all three original postconditions passed after previously
giving `E_TOTAL_UNPROVEN` with CLI `0317b5f3532b`. All three wrong results
and all three unsafe divisions still gave counterexamples to their
respective obligations. The verifier self-test and all 128 stored controls
passed. An additional matrix varied the sign branch, operand order,
equality or disequality, and three equivalent postconditions. All 24
correct fallbacks passed. All 72 substitutions of the first argument,
the minimum integer or the maximum integer were refuted at zero. No
refusal overruled a proof. This tests the checker. It does not prove the
checker sound or establish VM refinement.

## Further proposal, unsigned

When the interval spans both signs, a separate nonzero fact alone should
discharge an equality-to-zero branch as impossible. The simpler body
`(if (== $0 0) $1 2)` with `! (| (!= $0 0) (== $ret $1))` still gave
`E_TOTAL_UNPROVEN` in both builds. Prove this case and all three forms
of the postcondition with both operand orders. Keep rejecting
`(if (== $0 0) $0 2)` and a branch testing 23 in place of zero. Also
refuse a claim that requires the nonzero input to have a particular
sign. This further rule is open.

## Attempt accounting

Visible `o200k_base` source snapshots measured for this experiment comprise
243 and 269 tokens for the original and revised declaration including the
part header, 4,110 for the nine wire inputs on each of the two runs, 564
for twelve compact probes on each run, and 5,344 for the 96-case matrix.
The total is 15,204, including repeated inputs and failures. Excluded are
unchanged toolchain modules, harnesses, stored controls, prompts and
outputs. Provider totals are unavailable. No signed population change.
