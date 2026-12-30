# Preserve a required result when a proof fails

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Preserve a required result when a proof fails | A safety proof alone allowed the wrong fallback. | Preserve branch and result identity. Prove the fallback and refute a changed return. | Guest fallback tested. Search-free replay open. Unsigned. |

Proposed, unsigned. No change to the checker, guide, gate or population.

## Observation

On 29 December 2026 I used the local BAIFAI command (SHA-256 prefix
`0317b5f3532b`) and rebuilt guest `e1ecab698581`. The input was
[safe_div at the pinned Prover revision](https://github.com/tommac/BAIFAIProver/blob/60f55f6aded4997ab8ac376bbc18ff678b855da9/fixtures/safe_div.wire.json).
It has three i64 arguments and no postcondition. I compiled three versions
with `self-build --cross-check`, ran `build-total` separately and used
`serve` with `load` and `call_export` on each unannotated module.

- **None** (Strict build without a result contract · Pass, VM on (9, 0, 42) · 42, Strict build requiring the fallback at zero · Unproven)
- **Block 5 passes $0 instead of $2 to block 9** (Strict build without a result contract · Pass, VM on (9, 0, 42) · 9, Strict build requiring the fallback at zero · Refuted, postcondition)
- **Block 0 compares with ge instead of gt** (Strict build without a result contract · Refused, division by zero, VM on (9, 0, 42) · Division by zero, Strict build requiring the fallback at zero · Refused, division by zero)

The two passes in the first column of results are consistent with the
declared obligations. The wrong fallback does not violate arithmetic safety.
The required postcondition is `$1 != 0 or $ret == $2`. I tried it as a
disjunction, a selection and a branch. All three gave the verdicts above.
For the original the checker gave `E_TOTAL_UNPROVEN` and suggested leaving
out the postcondition. That loses the very condition that catches the edit.

The local, uncommitted BAIFAIProver division proof rebuilt under Lean 4.37.1.
The 156 bytes it models matched the original node in the 318-byte image by
external extraction. Its result theorem covers that body in its integer
model. Its safety check also accepts the wrong fallback. This supplies
neither a theorem about the production VM nor a proof for the other images
with an added contract.

## Proposal and acceptance test

Keep the required contract under the caller's control. Preserve the equality
between a returned block argument and its incoming value under the relevant
branch condition. Supply a replayable case split to the checker. When a
proof fails, name the lost fact and path. Never recommend dropping a required
claim, narrowing the allowed inputs or replacing the claim with a weaker one.

1. Replay all nine strict builds with the three equivalent contracts. The
   original must prove each one for every allowed input. Keep both refusals
   for each spelling with executable witnesses.
2. Add independent controls for the signed minimum divided by -1, a wrong
   quotient on a normal path and a change that removes the postcondition.
   Require an external full result contract for these. The zero case alone
   does not constrain a normal quotient.
3. A proposal that changes the contract, switches the entry alias or reuses
   another image's receipt must never satisfy the original request. When
   VM correspondence is requested and unavailable, report it as unproven
   even if all result checks above pass.

## Attempt accounting

Visible wire source snapshots, counted each time the harness prepared an
input with `o200k_base`, including repeated text. The pinned input took 341
tokens. A first reserialization and test wrapper took 386 and 479. The
wrapper passed its test but changed the type pool and five body bytes, so
I switched to direct calls. Three stand-alone variants took 386 each.
The first disjunction trials took 782 each. Replaying all three variants
in one format took 447 each for disjunction, 448 each for selection and
475 each for branching. Total 8,820 source tokens. This excludes harness
text, tool output, repeated reads and prompts. Provider totals unavailable.
