# Replay a refutation against its exact guest module

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Replay a refutation against its exact guest module | A witness required a separate compilation to identify executable bytes. | Include the pre-certificate module digest. Reproduce the failure only on matching bytes. | Harness replay tested. Diagnostic field open. Unsigned. |

## Observation

The [regression harness](../../tests/guarantees.py) uses the pinned
[guarded division fixture](../../tests/guarantees/safe_div.wire.json) and
two one-operation edits. It gives each one no result contract, then the
same fallback requirement as a disjunction, selection and branch.

With guest compiler `e1ecab698581`, the old command `0317b5f3532b` proved
two safety claims, refuted seven programs and left all three valid result
contracts unproven. The tightened test fails on that command at the first
disjunction, even under Python's optimized mode. The isolated BAIFAI build
`7011ac8fef8e` with the verifier change proved all five expected claims.
Both versions accepted returning 9 instead of 42 on (9, 0, 42) when no
result was specified. Adding any of the three requirements rejects that
edit. The zero-divisor trap is refused in all four versions.

The final replay made 108 calls to division, including seven counterexample
replays and five saved-certificate checks, plus 14 calls to the compiler's
byte encoders. Each refusal moved the previous build to `.old`. A loaded
certificate was reported as claimed. The 122 calls are tests of the VM.
General VM refinement and correctness of every ordinary quotient remain
outside this evidence.

## Proposal and acceptance test

Today a refused strict build gives the witness and function identity. To
bind the witness to the bytes and replay it, the harness must separately
compile the wire input and load that module. Include the pre-certificate
guest module digest, program identity and entry identity in the refusal.
Let an agent request a replay using that identity without saving an
executable from the refused build.

Replay all seven refutations, checking the exact entry arguments and trap.
Change one body operand or the binding of the entry, then require replay
to reject the stale identity even if both versions trap. Leave no strict
output after refusal. Keep a replay distinct from an all-input proof.

Proposed, unsigned. Only the regression harness implements the replay here.

## Measurement

Three visible harness snapshots cost 2,114, 2,202 and 2,265 `o200k_base`
tokens. The unchanged wire fixture cost 341 more per snapshot, for 7,604
combined. Counts include repeated source and exclude generated variants,
prompts, command output and provider usage. Provider totals unavailable.
