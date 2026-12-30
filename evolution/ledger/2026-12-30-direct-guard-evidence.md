# Distinguish a guard from one of its operands

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Direct comparison evidence | Two of 1,034 historical versions changed strict verdict relative to the frozen checker. Restrict reuse to complete comparisons, including a negated equality. | Report the parts of a compound call requirement that lack independent evidence. Reject an omitted, swapped or incorrect guard. | Diagnostic proposed, unsigned. |

## Observation

On guest CLI `e85bf75e613e`, the comparison rule proved two previously
unproven modules, `haiku-old-brackets.evaluate-0-15` and `-16`. The frozen
2.2.0 checker left both unproven. The bounds exclude the signed division
overflow and each path to division excludes zero. All 322 permitted calls
in a boundary sample matched the expected quotient or zero fallback.
Both commands refuted five variants that excluded 1 instead of 0.
This evidence alone cannot replace the required agreement.

The first revision moved comparison reuse out of recursive Boolean
reasoning and intermediate register evaluation. It restored both
refusals but lost the direct call and result proofs in the native tests.
Scalarization lowers a disequality to a negation of equality. The
second revision recognizes that single wrapper. A conjunction or
disjunction still needs its own proof. The original examples, tests,
contracts, resource limits and expected verdicts remain fixed.

## Proposal and acceptance test

When a call with a compound precondition stays unproven, identify each
missing predicate by its argument and operator. Preserve both input
bounds and the required nonzero divisor. For a guard on the dividend,
identify the divisor as the missing check. With no guard or a guard
against 1, replay a violating zero input. Require independent agreement
before crediting a new compound proof. Never suggest dropping a bound.

## Measurement

The two full declaration edits cost 5,046 and 352 visible
`o200k_base` tokens. The added lines of the final verifier and guide
take 511 and 75 respectively. The two original probes took 467, the
five mutants 1,200 and a repeated probe 201. These counts exclude
prompts, generated outputs and this record. Provider totals unavailable.

The revised first-stage guest `41f7551055f1` matched the frozen
checker on both refusals and all 151 shared controls. All 51 native
sessions passed, including direct calls, wrong guards and missing guards.
The original 160 valid pinned edits remained accepted and 120 faulty
edits were refused. These checks cover the verifier and sampled guest
executions. Full VM and native refinement remain open.
