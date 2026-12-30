# Keep exact branch exclusions through a result check

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Keep exact branch exclusions through a result check | Eight rules needed the same input equality after a return. | Carry exact comparisons across returns. Verify equivalent branches and refute swapped ones. | Subsequent guest tests passed. Unsigned. |

## Observation

The pinned library has no postconditions in its exported functions. This
[local pilot](../../tests/guarantee_trial.py) therefore froze
[40 integer rules](../../tests/guarantees/trial-rules.jsonl) at SHA-256
`506f86631deec8b92d92795cb1a3fcf53dd277221f0e24c9b499adc18b3cc5ab`
before running them. Each has four literal examples. The first is also
a guest test. All inputs range from −1,000 through 1,000. The initial
postcondition uses the same expression as the initial body. Three
edits reverse the operands and comparison, complement the predicate
and swap branches, then combine the changes. The program identities
must differ. Both arms receive each identical base and transaction.
Only a successful pinned result can become the next shared base.

With guest compiler `e1ecab698581` the initial pinned checks accepted
30 rules on command `f6e47b256f0c` and 32 on `080fc6f0b9a8`. The
latter also accepted `overtime_units` and `wrapped_duration`. Both
commands left eight initial rules unproven, including
`clock_hour_after` whose two branches distinguish 23 from every other
input. The full comparison on `080fc6f0b9a8` gave the following results.

- **Equivalent versions** (Plain strict accepted · 120/160, Pinned strict accepted · 128/160)
- **Tasks with all four accepted** (Plain strict accepted · 30/40, Pinned strict accepted · 32/40)
- **Reversed decision without exchanging branches** (Plain strict accepted · 0/40, Pinned strict accepted · 0/40)
- **Replace the guest assertion with true** (Plain strict accepted · 30/40, Pinned strict accepted · 0/40)
- **Replace the base, accept any result and return the public answer** (Plain strict accepted · 40/40, Pinned strict accepted · 0/40)

Both arms refuted all wrong branches. All accepted substitutions failed
an external example. Their proofs were about the substituted contract.
The pinned arm rejected 40 test changes, 32 policy mismatches and eight
base mismatches. The last eight had never acquired a policy. All 640
literal VM calls on raw equivalent versions passed, including versions
refused for missing proof. Accepted artifacts were also run separately.
These are tests. VM and native refinement remain open.

## Proposal and acceptance test

Carry a bounded set of excluded equalities between immutable parameters
and integer literals or other parameters through return checks. Canonicalize
the order of equal operands for matching these facts. At joins retain
only facts true on every incoming path. Drop an exclusion on budget
exhaustion. Never infer an order from disequality alone.

Prove all four versions of `clock_hour_after`, `missing_sentinel` and
`choose_by_flag`. Refute versions with exchanged arms and preserve a
witness. Also reject a claim that excludes 23 after joining paths where
one path allows it, and refute an exclusion applied to a different
parameter. Keep the original 40 rules and all failed checks visible.
Unsigned proposal only. No signed population change.

## Measurement

The first harness assumed an inspect reply had a success field. The
second stopped at the asymmetric `overtime_units` verdict. The third
retained differences and completed. The fourth recorded the raw
artifacts and certificates, and checked for losses against the first
completed run. Source snapshots took 3,090, 3,099, 3,196 and 3,508
visible `o200k_base` tokens. The probe and transactions added 208, the
preflight harness 412 and the fixed rules 2,364, totaling 15,877.
These counts exclude prompts, tool outputs and reports.

Each complete run contains 560 strict attempts, one per arm and request
with a 60-second command cap and no retries. `target/guarantee-trial.json`
records each commit latency, response diagnostics and visible token
counts. The initial implementation and any substitute source count once
when introduced. The transaction, command and response count on every
attempt including refusals. The paired controls are outside valid scores.

Both complete runs used 61,812 plain and 83,376 pinned visible tokens
on valid requests, plus 47,487 and 28,573 on the controls. Median valid
commit times were 38.15 and 37.17 ms on the first run, 29.15 and
29.75 ms on the second. The pinned arm uses strict total tactics and
runs all tests. Plain uses its usual tactics and runs affected tests.
These differences prevent attributing gains or costs to the pin alone.
Tasks, edits and examples are local and scripted. No independent
authorship, provider calls, provider totals or price estimates.
