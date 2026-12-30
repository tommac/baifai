# Prove division of a nonzero value by itself

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Prove division of a nonzero value by itself | Both commands passed 151 shared controls and left guarded self-division open in separate probes. | Prove checked self-division for nonzero inputs. Reject a missing guard and a changed numerator. | Paired controls tested. Self-division open. Unsigned. |

## Observation

Preparing the guest command on the public base `eb5e7e1` exposed a
coverage gap shared with the frozen 2.2.0 comparison tool. In 21
positive probes with 21 mutants, the earlier guest `cc2373d26f00`
proved 20 positives and the frozen tool proved 11. Both refuted
every mutant. Both left this case unproven with `E_TOTAL_UNPROVEN`.

```bfc
!bf2 control
fn f(I)->I ? (!= $0 0) ! (== $ret 1):(/ $0 $0)
```

The 2.3.0 candidate `ec35d7157d1f` and frozen command both passed all
151 shared controls, including four new pairs. The guest compiler
was `e1ecab698581`. The candidate also accepted all 160 valid pinned
edits in the local trial and refused the 120 controls. The trial
checks written requirements in the verifier's semantics. It supplies
tests of the VM and no general proof of the interpreter.

## Proposal and acceptance test

For checked signed division of the same immutable parameter by itself,
prove 1 only on paths that exclude zero. Keep the check on the divisor
before simplifying anything. Prove the case above across the entire
signed domain except zero, including MIN. Removing the guard must
produce a division-by-zero witness at zero. Replacing the numerator
with 0 must refute the postcondition. Division of two different
parameters cannot use this rule. Replay each failing input on the
corresponding guest bytes.

Open, unsigned proposal. No change to the signed population.

## Measurement

Three batches of probe sources took 476, 618 and 585 visible
`o200k_base` tokens, including failed attempts. The same inputs went
to both commands, 3,358 tokens counting both copies. The submitted
version declaration took 31 and the added control lines 622. Counts
exclude prompts, documentation, command output and generated files.
Provider totals are unavailable.

The first integration rebuild rejected the prose-only feedback records.
Each record now has a single ledger row followed by its detailed evidence.
The original ledger validator and the signed population remain unchanged.
