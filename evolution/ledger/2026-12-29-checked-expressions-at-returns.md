# Reusing checked arithmetic in a postcondition

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Reusing checked arithmetic in a postcondition | The same checked operation recurs in a result contract. | Canonicalize commutative operands after checking safety. Prove swapped products and reject reversed subtraction. | Exact ordered operands tested. Canonicalization open. Unsigned. |

## Observation

The [zero-divisor pilot](2026-12-29-nonzero-facts-at-returns.md) left
the quotient and the overflow fallback unspecified. Giving the exact
result in [division.bfc](../../tests/guarantees/division.bfc) exposed
another gap. The original guest command `f17d08dbf55f` returned
`E_TOTAL_UNPROVEN`. After a checked division the zone could bound its
value but could lose its identity before the contract repeated it.

## Change and evidence

After a successful check for integer addition, subtraction, multiplication,
division or remainder, the verifier relates the result to a variable for
that operation on those immutable inputs. The variable records the opcode,
both operand kinds and both values in order. Only literal integers and
function parameters qualify. Tags 64 through 83 are separate from ordinary
zone variables. Region-local registers and block arguments are excluded.
At a return, keep the bounds between these variables and the result.
Each occurrence still goes through the existing trap checks. The argument
for equality is determinism on identical inputs, conditional on success.
This change can enlarge the zone and consume more of a bounded proof budget.

The contract first checks zero. At −1 it returns the fallback for the
minimum i64 and uses checked negation otherwise. Every other divisor uses
signed division. The [harness](../../tests/guarantee_division.py) compares
the emitted body and input domain to the pinned wire program before
checking the result. The isolated guest command `25061be83184` and
integrated command `f6e47b256f0c`, both with compiler `e1ecab698581`,
gave the same twelve results. The strict build proved the full contract
and refuted eleven changes. Each refutation replayed in the VM on a fixed
input and on the checker's input. The certified module matched an
independent magnitude-and-sign calculation in 507 calls. The proof covers
the guest contract. The VM calls are tests. VM and native refinement remain
open.

In the isolated build the verifier self-test, all 128 stored controls and
the previous pilot passed. An additional 63 compact probes covered all
25 pairs of checked arithmetic operations, exchanges of operands, branch
locals, two calls on different arguments, nested calls and calls inside
contracts. Seventeen proved and 44 were refuted with postcondition
counterexamples. No counterexample overruled a proof. Two true claims
remained unproven.

## Further proposal, unsigned

For checked multiplication and addition, canonicalize the two immutable
operands by kind and value after safety checks. With both inputs strictly
between 0 and 1,000,000, prove `! (== $ret (* $0 $1))` for `(* $1 $0)`
and for a call to the same product with arguments exchanged. Both gave
`E_TOTAL_UNPROVEN` here. Require counterexamples for the analogous
exchange under subtraction, division and remainder and for a product
that uses the first parameter twice. Refuse an unchecked overflowing
product even if both occurrences agree.

## Attempt accounting

Visible `o200k_base` source snapshots for this iteration total 47,018
tokens. The verifier parts were 847 original, 1,197 proposed, 384 for a
stale-header retry, 844 reread and 1,194 applied. The compact contract
was 87 tokens on nine build inputs. Initial wire probes used 7,783.
The two harness revisions used 1,901 and 1,924. The first mutation set
used 7,937 and made a postcondition block unreachable, so the last case
failed with `E_WIRE`. Keeping that block reachable and dividing there
used 7,949 per set on two runs. The additional probes used 5,042 plus
1,284 for their test harnesses. Counts exclude unchanged dependencies,
existing suites, command output, prompts and other agents' runs. Provider
totals are unavailable. No signed population change.
