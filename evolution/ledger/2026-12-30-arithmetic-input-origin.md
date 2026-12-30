# State which inputs support a reused arithmetic result

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Arithmetic after inlining | The guest proved a safety check by reusing two literal remainders across calls on different arguments. The independent checker left it open. | Emit a checkable explanation of each reuse. Require ordered operand origins and two separate safety checks. Refuse a changed operand or missing check. | Safety rule exercised locally. Explanation proposed, unsigned. |

## Disagreement

The [engine comparison](../../tests/engines.py) found case
`2a9ba3e1a2/386`. The original `f1` ignores its inputs and returns
`493981585066739490 % 8`, which is 2. The two calls in `f14` therefore
leave a denominator of 1 for every input. The smaller program below
preserves the disagreement.

```bfc
!bf2 proofs
fn f1(I)->I:(% 1 2)
fn f14(I)->I:(/ 1 (+ 1 (- (@f1 0) (@f1 1))))
```

Guest `8e635c69c8fe` proved both versions with
`native-measure-induction`. The frozen 2.2.0 command left both
`E_TOTAL_UNPROVEN`. Its two zone evaluators check remainder traps
without tracking a common result. Its separate rule for a pure call
by contract requires the same callee and identical known arguments.
An unproven verdict gives no authority to build.

## Implementation and checks

In [the verifier](../../toolchain/verifier.bfc), safety checks may
reuse a checked arithmetic result keyed by ordered immutable operands
when at least one operand is an input parameter. A declared result
contract can still relate two literal operands. Each occurrence must
pass its own trap checks. Restricting all reuse to declared results
would lose the direct input guard in [the native sessions](../../tests/native.txt).
The gate, operator, inputs and contracts are unchanged.

With guest compiler `e1ecab698581`, the isolated first-stage command
`01a3623513fe` and the frozen checker both left the original and
smaller safety checks open. Replacing `(% 1 2)` by `(% $0 2)` made
the denominator zero. Both reported `E_COUNTEREXAMPLE` with
`E_DIV_ZERO`. The guest retained the direct guard and exact result
contracts for `(% 1 2)` and `(% $0 2)`. Six incorrect result or
trapping variants were refuted. The comment-bearing verifier rebuilt
to the same bytes, SHA-256 prefix `a9db4209e3a2`.

A direct call to the test helper first exhausted Python's default
recursion depth. Running the harness through its usual entry point
with the isolated guest passed the exact seed, with 63 calls, 11
traps, 16 functions and 9 proofs. These checks cover this source
and checker pair. They provide no general VM or native refinement.

There is still a difference outside this seed. A helper with body
`(% $0 2)` receiving the same input and two different unused second
arguments lets the guest prove an analogous safety check. The frozen
checker leaves that case and the existing direct guard open. This
change does not establish universal agreement.

## Acceptance test for the proposed explanation

Name the opcode, each ordered operand's origin and the two checked
instructions. Replay the direct guard and both exact remainder
contracts independently. Reject an explanation if either divisor
changes, a register comes from a different region or either safety
check is absent. Keep replay of the zero-divisor witness. No signed
population change.

## Measurement

The two visible `o200k_base` declaration submissions took 287 and
326 tokens. The two original declarations took 262 each. The 52
scratch program snapshots took 2,679 tokens and the two saved probe
harnesses took 336 and 250. Counts include the unsuccessful probes
and omit reruns, existing dependencies, commands, outputs, prompts
and this record. Provider totals are unavailable.
