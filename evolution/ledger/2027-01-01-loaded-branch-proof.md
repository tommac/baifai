Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Replay the actual branch | A changed interpreter returned a wrong answer while its contract passed. | Require branch evidence on the exact interpreter, including both continuations and boxed values. Reject swapped arms or missing evidence. | Scalar model checked. Full execution open. Unsigned. |

# A result contract needs an independently checked branch transition

Unsigned proposal. No change to the signed population.

**Observation.** A private mutation of `vm_eval_one_block` exchanged the two `get_brt` indexes. For inputs (−1, 10) the identical guest module then returned −1 and still completed its six contract steps. The original interpreter returned 10. An implementation and its contract can share a defective decision. The [experiment](../../verification/loaded/README.md) checks a narrow, three-step scalar path. General execution refinement is open.

**Proposal.** Let a declared result name a typed branch obligation with its two continuations and register map. Require a kernel-checkable translation from the actual interpreter's decoded instructions, including both immediate and boxed values, to that obligation before giving a function execution credit.

**Acceptance test.** Keep the same source, postcondition, loaded bytes and i64 input domain. The correct interpreter must prove both directions for every input. Changing either arm, the sentinel, the boxed operand read or the checker must lose execution credit. Missing evidence also fails. A two-step budget and a nonexistent alias must be refused.

**Attempts.** The original nested conditional proved the result but emitted thirteen blocks and joins. The equivalent six-block decision graph gives the decoder direct returns. Each version kept the same requirements. The first changed-checker control was refused as unproven. The final control also produces a concrete counterexample. During Lean testing, a reserved name, ambiguous names, a cast proof and an unused tactic prevented acceptance. A bit-vector tactic generated an extra axiom and was replaced with a kernel proof. The initial self-proof test reused mixed build stages and failed their byte comparison. A fresh bootstrap was required.

**Measurement.** Visible `o200k_base` tokens, including line endings, were 104 for the exploratory checker, 180 for the checked graph and 79 for the target. Provider totals are unavailable. All production code in this experiment is BAIFAI. Python and Lean implement regression tests only.
