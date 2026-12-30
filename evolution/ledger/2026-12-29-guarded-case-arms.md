# Guarded case arms

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

GNU marker parsing selects on one token's spelling and a following token's kind or spelling. `case` handles the first value directly, but every combined condition requires another nested `if`. The `1`, `2`, and `3` paths consequently repeat the same invalid-flag and unsupported-flag construction, obscuring the accepted sequences and adding delimiter-heavy control flow.

## Proposal

Allow a pure guard on a `case` arm, written between its literal alternatives and result. For example:

```bfc
(case (@tt flag)
  ("1" ? (== (@tk second) 0) (ok 1))
  ("1" ? (== (@tt second) "3") (ok 4))
  (_ true (err "invalid line marker flag")))
```

Evaluate arms in source order and choose the first whose literal matches and whose guard evaluates to true. An unmatched or false-guarded arm falls through without evaluating its result. The final `_` arm remains mandatory; its guard may make it conditional only when an earlier unconditional `_` guarantees a result, otherwise require the final guard to be `true` or omit it.

## Acceptance test

Cover matching and nonmatching guards, several literals sharing one guard, fall-through after false guards, no evaluation of unselected guards or results, and host/guest equivalence. Verify that existing `case` programs produce identical modules and diagnostics. Compile the marker parser using guarded arms and compare all valid, invalid, and unsupported flag sequences with the nested-`if` version. Update `docs/GUIDE.md` with guard syntax and evaluation rules.

## Compiler implementation evidence

The system-marker slice uses the existing nested form while preserving explicit errors for unsupported flag `4`. Guest self-build with cross-checking passed; the compiler remains tested rather than formally proven (`total_proven:false`). Validation passed 90 BAIFAI unit tests, 140 end-to-end cases, 99 differential programs, 37 differential rejections, and 37 driver cases. The dependency harness now compares 64 scenarios, including exact `-M` and `-MM` output for nested system markers. The unchanged strict comparison reported 64 of 64 agreements and zero faults. The separate Lean gate passed 10 theorems with no `sorryAx` or nonstandard axioms. Native compiler SHA-256: `fec35c173ee7119cdd7fd7029e507237f9384e9eb176c018a7ece736966d5843`.
