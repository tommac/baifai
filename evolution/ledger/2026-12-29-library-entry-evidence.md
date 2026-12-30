# Which library entries have a result requirement?

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Which library entries have a result requirement? | None of the 2,860 named entries declares a result contract. | Report per-entry obligation identity and status. Distinguish absent, unproven, refuted and proven results. | Entry manifest tested. Guest field open. Unsigned. |

## Observation

The [library acceptance test](../../tests/guarantee_coverage.py) reads a
Git archive at `cfab56eeafc111b015b2d8e80886091bd0fc319e`. Its
[manifest](../../tests/guarantees/library-entries.jsonl) freezes the path,
program identity, source digest, names, nodes and eligibility. It counts each
function alias that another module can link, including helper aliases.
Tests are excluded. A pure function with only i64 arguments, possibly none,
returning i64 is eligible before any verdict is known.

With guest `e1ecab698581` and command `f6e47b256f0c`, all 1,105 programs
ran 1,114 passing tests. The strict gate accepted 1,000 modules, refuted
85 and left 20 unproven. All 2,860 function aliases lacked a written
postcondition. This counts declarations in the compiled modules. It says
nothing about requirements in a separate test or an external specification.

- **Frozen names** (All entries · 2,860, Eligible · 732)
- **Accepted strict module and proven pure dependencies** (All entries · 2,355, Eligible · 614)
- **First reported refutation is reachable** (All entries · 183, Eligible · 73)
- **First reported unproven obligation is reachable** (All entries · 29, Eligible · 4)
- **Another part of the module blocked a strict receipt** (All entries · 292, Eligible · 41)
- **Effect outside pure proof** (All entries · 1, Eligible · 0)
- **Complete VM refinement** (All entries · 0, Eligible · 0)
- **Complete native refinement** (All entries · 0, Eligible · 0)

The first attempt checked individual functions again in refused modules.
It took 141 seconds. Another 39 names had proven dependencies but no
strict module receipt. They earned no strict credit. The next two runs
used only the freshly checked strict reports, retained the first blocker
and ran the VM tests in 40 and 50 seconds. These are local times on
different builds. Separately, controls rejected an untrusted report
digest, an omitted or changed program, a dropped entry, swapped
eligibility, a changed alias and a changed node. A simulated proof loss
appeared in the comparison. A fresh fourth replay compared with the third
by its pinned report digest and showed zero entry changes.

## Proposal and acceptance test

Add an explicit field to the guest verdict for each exported function
identifying its result obligation as absent, present but unproven, refuted
or proven. Bind a present obligation to its identity and those of the
helpers it calls. Keep this independent of termination and trap proofs.
The signed population is unchanged.

Require all 2,860 frozen entries to report absent unless an operator
supplies a separate requirement. In the guarded-division control,
distinguish the passing program without a postcondition, the proven
fallback at zero and its refuted variant. Removing the requirement must
invalidate a request for that result even if the new program is safe.

Proposed, unsigned. The harness records whether the module declares a
postcondition and tests the current verdicts. It cannot establish VM
refinement or completeness of the intended result.

## Measurement

The temporary inventory harness, three acceptance harness snapshots and
temporary comparison controls took 450, 2,774, 2,772, 2,835 and 397
visible source tokens respectively with `o200k_base`, 9,228 in total.
The generated digest inventory adds 230,623 tokens on its own. These
counts exclude prompts, archived library inputs, tool output and reports.
Provider totals unavailable.
