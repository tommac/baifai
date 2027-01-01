Demand: planted-faults

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Compare three postconditions with original examples | Three wrong answers passed the tests. All failed strict compilation with the proposals. | Distinguish equivalent rewrites by proof. Require a refutation for each of the three wrong results and preserve both signed extremes. | Provisional contracts tested. Equivalence open. Unsigned. |

# Distinguish an equivalent rewrite from a missed fault

The [three proposed results](../../docs/LIBRARY_RESULTS.md) all earned fresh strict proofs using command `0f3919248fc3` and guest compiler `e1ecab698581`. Three wrong implementations passed the existing tests. Each contract refuted its corresponding change. Removing the obligations, moving the upper percentage bound and substituting a fixed fallback were separately refused by the fixture digest check.

`faults --proof` tried 27 mutations on the three certified modules. Tests noticed 15 changes and proofs noticed eight more. Four remained under `unnoticed`. Choosing the other minimum at equality and switching the clamp branch exactly at zero or 100 produce the same answer. For integers, comparing with `< 1` instead of `< 0` in the lower clamp also changes only which zero is returned.

**Proposal.** Equip the command with an equivalence verdict for a pure change that provably preserves both the result and all traps. Bind it to both original and changed bytes, the domain and the operation semantics. Require independently checkable evidence. A missing proof leaves the change open. Proposed and unsigned. The test harness still records the four as unnoticed.

**Acceptance.** Classify the four equivalent changes above, keep the three concrete refutations, and refuse equivalence for an implementation that stops at either signed extreme. A timeout, a changed input domain or a changed operation must never count as equivalent. Leave the signed population and frozen library inventory unchanged.

## Measurement

With `o200k_base`, the six exploratory sources and their guest replies took 971 and 2,129 visible tokens. The proposed clauses took 161. Two successive full harness snapshots took 2,077 and 2,305, with JSON reports of 2,206 and 2,797. The temporary negative fixture checks took 169 and returned 13. These counts exclude prompts, repeated identical replays and build logs. Provider totals unavailable.

`make guarantees` passed. On the isolated base `29cec94c`, `make demands` moved `planted-faults` from four to five and left it open. The shell also refused the unrelated resident memory measurement. Even `/usr/bin/time -l /usr/bin/true` returned exit 1 on `sysctl kern.clockrate`. Only the measured fault count change is included. The final `make demands-check` disagreed solely on `loops-without-lists`, whose prior result remains unchanged. No fresh memory result is claimed.
