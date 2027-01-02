Demand: what-a-verdict-rests-on

# Separate contract and evaluator-owned fixture evidence

## Observation

The public challenge kit uses three pure integer BAIFAI functions, each with a fixed range contract and 16 independent examples. With the 2.2.0 guest, the constant-zero control proved all three contracts and passed 11 of 48 cases. Three deliberately incorrect formulas also proved their contracts and passed 26 of 48 cases. Three answers with a contract violation outside the fixtures passed all 48 examples and proved zero contracts. Only the references passed both checks. A single green status for either check would mislead an evaluator.

In the tested guest build, build-total on a false assertion returned E_TEST_ASSERT and no per-case test list. A separate run on the assembled program returned named case statuses. The harness therefore builds an answer without tests for the contract, then assembles the answer with independent tests and executes it. This uses three CLI calls per task. A grammar restriction and trusted headers prevent entries from adding tests or weakening a contract.

## Proposal

Let a trusted evaluator attach a separate immutable fixture set to an existing BAIFAI function contract. Bind a single expression to the evaluator-owned signature. Report contract proof, executable completeness, exact case identities and individual test outcomes independently in one machine-readable result. Include the program and fixture digests. Reject extra declarations, participant-supplied tests, changed contracts and requested effects before executing cases. Keep the existing strict success rule.

## Acceptance test

Run the same reference, zero, formula mutation and unproved controls from this audit. Require respective contract counts of 3, 3, 3 and 0, passing case counts of 48, 11, 26 and 48, and combined task counts of 3, 0, 0 and 0. Refuse missing, repeated, skipped or renamed cases and all six invalid entry controls. Show the two independent outcomes in one call per task instead of three. Confirm byte-stable digests and matching case identities across reruns on the official guest. Retain failed fixtures in the evidence.

## Status and measurement

Unsigned proposal only. The kit implements a local test harness for this comparison. No compiler, product, repository or signed population change was made. Observed on a Darwin arm64 guest using compiler digest e1ecab6985814e6b205fd3bec2028c1e03b266cdecf5625962798b85ef128beb. The released CLI's separate status shapes were checked in build and run output. The proposed unified interface remains unimplemented here.

Visible BAIFAI source token counts with cached o200k_base were 260 across initial probes, 209 for references, 140 for zero controls, 154 and 151 for the rejected controls, 196 for formula mutations and 244 for unproved controls. Counts refer to each retained source once within its group. See counts.json for the breakdown. They exclude repeated execution, hidden reasoning, conversation and tool overhead. Provider totals are unknown.
