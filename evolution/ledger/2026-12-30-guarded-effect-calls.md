# Check guard advice on effectful calls

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Check guard advice on effectful calls | A direct guard suffices for the divisor, while a wrong exclusion still fails. | Report the predicate on the path alongside the required predicate. Preserve both refusals. | Guard checks tested. Detailed diagnostic open. Unsigned. |

## Observation and evidence

The [input comparison change](2026-12-30-branch-equalities-at-returns.md)
affected three native command sessions. Two still expected refusals
on valid programs. The third still recommended a named helper where
the direct comparison now works. The original programs and contracts
remain in [the sessions](../../tests/native.txt).

Guest command `cc2373d26f00` proved the integer result of `step`
with `(!= $ret 0)` intact. Its zero branch returns 1 and the other
returns the nonzero argument. It also accepted both guards before
`per`, direct and named. The unguarded call in prefix form still
failed, with advice to guard the call. The unrelated text-length
postcondition remained unproven.

Two additional sessions isolate the integer contract and call. The
same guest command refused replacing the zero comparison with a
comparison against 1 in either program. It also refused removing the
guard. All three faulty programs admit 0. The observed diagnostic was
`E_TOTAL_UNPROVEN_EFFECT_FN`. No counterexample or effect trace is
claimed by that diagnostic.

## Proposal and acceptance test

Report the actual predicate guarding an effectful call alongside the
required predicate when the argument is an immutable parameter. On
the wrong guard identify `(!= $0 1)` and the requirement `(!= $0 0)`.
On the missing guard report that there is no guarding predicate.
Keep both refusals. Prove the same call with its original contract
under the exact guard. For a guard on a different parameter, report
the two parameter indices separately. Produce no extra output effects.
The predicate comparison in the diagnostic is open. Unsigned proposal.
No change to permissions or the signed population.

## Attempts and measurement

The first full command run exposed the three changed replies. Four
isolated guest builds reproduced the two outcomes. The first added
sessions missed the refusal exit statuses and the preservation of an
earlier output as `x.bf.old`. After those expectations were added, all
61 native sessions passed. Separately, the model test timed out in
the 60-second encoder replay during parallel testing. The isolated
rerun passed all 544 calls with the original timeout.

Visible `o200k_base` tokens were 42, 42, 56 and 44 for the probes,
132 for the updated verifier advice comment and its declaration, and
571 and 590 for the two snapshots of added transcript lines. Total
1,477. These exclude prompts, logs, documents and provider totals.
Provider totals are unavailable.
