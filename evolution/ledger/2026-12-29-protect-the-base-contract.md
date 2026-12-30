# Preserve the operator's contract across edits

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Preserve the operator's contract across edits | A changed contract made a constant implementation pass. | Bind requirements outside the editable module. Reject a substituted base and accept an equivalent edit. | Pure checks tested. Deployment policy open. Unsigned. |

## Observation

Guest command `0317b5f3532b` accepted a strict commit changing a function
from returning its argument to returning 42 and changing its result
condition to `true`. The only sample passed 42. A second change replaced
the body of a predicate called by the result condition with `true`.
Candidate evaluation compared the spelling of the call and missed the
changed definition. The new proof could be valid for the replacement and
still fail the original request.

## Implementation and acceptance tests

The guest command now compares the protected aliases of the starting
module with the candidate, including the content identities of functions
used by contracts. Test calls can still follow an edited implementation.
The [protocol](../../docs/AGENT_PROTOCOL.md#evidence-for-a-strict-build-or-edit)
defines the scope of each successful reply. Structural comparison also
rejects equivalent contract rewrites. Plain edits can still change goals.

In the local build, the two stages of the guest command matched at
`f17d08dbf55f` with compiler `e1ecab698581`. The final
[regression harness](../../tests/guarantees.py) had digest prefix
`275235b9f860`.

- Twelve strict edits. Eight goal changes refused, two incorrect bodies
  refuted, two equivalent implementations accepted. Seven substitutions
  were also refused by candidate evaluation with and without verification.
  Every refused in-place edit preserved the original bytes. The equivalent
  division edit returned 42 on (9, 0, 42).
- Twelve strict division builds. Five proven and seven refuted as expected.
  The [original missing proof](2026-12-29-preserve-the-required-fallback.md)
  now succeeds in all three forms. See the [verifier change](2026-12-29-nonzero-facts-at-returns.md),
  [diagnostic change](2026-12-29-preserve-contracts-in-proof-advice.md) and
  [initial replay](2026-12-29-replay-refutations-on-guest-output.md).
  The final harness adds two edit calls to the initial 122 VM calls.
- `make guarantees-replay BAIFAI_PROVER=../BAIFAIProver` extracted
  `60f55f6` into scratch space. The default local Prover checkout lacked
  that commit. Four division translations matched the guest program IDs
  and exact pre-certificate bytes across seven regions and 933,459 rows.
- Separately, the seven archived cases were replayed using the
  `eb5e7e1` verification harness, first with the old command and then
  the rebuilt one. The second run re-audited the captured traces. The
  guest outputs, Lean witnesses and receipts matched across 274 regions
  and 155,636,041 rows. All 11 pass checks and two Lean negative controls
  passed. Translation validation still assumes shared operation meanings.
- All 128 proof controls and the 1,105 library classifications matched,
  including 1,000 proven total. The command checks passed locally with
  guest seed and rebuilt command. No Linux run or release gate is claimed.

## Proposed language improvement and decisive test

Give a required entry point a stable, operator-supplied contract identity
independent of any editable module. Include permitted inputs, result,
reachable requirement definitions, effects and limits in that identity.
When it changes, name the first changed dependency. Replacing the whole
base with a version that proves only `true`, swapping a test oracle or
raising an allowance must fail against the original requirement. A new
implementation under the same requirement must pass with fresh evidence.
An incompatible runtime must never inherit an execution claim.

This proposal is unsigned. The supplied-base comparison is implemented.
External enforcement and VM refinement are open in the
[verification plan](../../docs/VERIFICATION.md). The signed population is unchanged.

## Attempt accounting

Visible source counted with `o200k_base`. Five BAIFAI part submissions
took 5,623 tokens, a corrected result type took 5 and the final edited
request excerpt took 515. The three integrated harness snapshots took
3,622, 4,269 and 4,696 tokens including repeated text. The two probe
scripts took 225 and 273. Three compact examples and three initial edits
took 255 combined. Guide additions relative to the starting copy took
399, 388 and 426 tokens. The first two attempts exceeded the default
29,500-character limit at 30,732 and 29,544. Moving the example into
Errors and shortening the proof advice passed at 29,382. No limit changed.
Counts exclude generated variants, prompts and tool output. Provider
totals unavailable.
