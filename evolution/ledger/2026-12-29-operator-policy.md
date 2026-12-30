# Pin requirements outside the workspace

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Pin requirements outside the workspace | Pinning preserved tests while increasing reply size. | Shorten successful replies while retaining digest bindings. Identify the changed nested predicate and keep every pinned verdict. | Pure pinning tested. Compact reply open. Unsigned. |

## Observation and implementation

The [first edit guard](2026-12-29-protect-the-base-contract.md) compared
the supplied base with its patch. Replacing that entire base also replaced
the requirement. In a paired local trial every one of 40 substituted bases
had a fresh proof and violated the external examples.

The guest command now accepts an operator digest of the entire approved
module for the first edit. It returns a second digest for the entry,
protected declarations, test definitions, helper identities and the pure
test configuration. The operator can carry that ID across implementations.
The [protocol](../../docs/AGENT_PROTOCOL.md#pin-a-requirement-outside-the-workspace)
describes how to use it. Ordinary strict commits retain their earlier meaning.

## Results and failed attempts

- The first build confused the pair returned by selected tests with the
  triple returned by the full runner. The compiler rejected it. The adapter
  now explicitly selects the verdict and report.
- Guest command `f6e47b256f0c` refused the first nested test helper as
  bounded. The totality gate could prove it. Enabling the existing strict
  tactics for the pinned path produced a proof under the same requirement.
  All functions must still be proven. Guest stages now match at
  `080fc6f0b9a8` with compiler `e1ecab698581`.
- The [operator controls](../../tests/guarantee_policy.py) accepted three
  different artifacts under one policy, rejected 14 other requests and
  refused five invalid option sets. A failing test outside the affected
  functions stopped the commit. Each refused in-place edit left the base intact.
- A stored transcript expected the prover to forget a repeated remainder.
  The same safe expression now passes with or without a binding. The
  added control with different divisors is refuted and the region-local
  case remains unproven. The first transcript update omitted the failure
  exit code. Recording that code restored all 59 guest sessions.
- The [model test](../../tests/guarantee_model.py) compiled seven
  independently pinned Lean sources in fresh directories. The kernel
  accepted the layout assertions, body identity and exact division result,
  including both fallback cases. The proof excludes the actual interpreter
  and the code that executes the postcondition. Separately, 544 VM calls
  to two compiler encoders agreed with the test oracle.
- The five original division variants had nine independently validated
  translation regions and 1,292,232 replay rows. All 18 faulty variants
  in the combined suite were refuted. The full specification has 11
  mutants. The 128 existing proof controls and 1,105 library classifications
  were unchanged. See [the measured plan](../../docs/VERIFICATION.md).
- Using the rebuilt guest command, a clean archive of the `eb5e7e1`
  verification harness and Prover `60f55f6` reproduced the seven archived
  translation receipts byte for byte. All 274 regions and 155,636,041
  replay rows matched. The 11 pass checks required the Makefile's Python
  import path and passed on rerun. Both certificate mutation tests passed.
- The local command suite passed with 1,000 concurrent edits, 470 shared
  sessions against the guest seed and rebuilt command, 59 guest sessions,
  81 reply checks and 41 quarantine cases. The guide passed with 20 proven
  programs, two test-only examples, 28 passing tests and ten expected
  refusals. Linux, external replication and release rollback remain open.

## Further proposal and acceptance test

Add a compact success reply for a previously enrolled policy. Report the
first changed test name, helper or contract edge on refusal. Bind the
short reply to the same base, policy, artifact and compiler, and let
the operator request the full evidence. In the frozen scripted trial,
preserve all 128 accepted valid versions and all 120 negative refusals,
identify the nested predicate in the changed oracle case and reduce the
83,376 visible tokens for valid requests by at least 20%. Never count a
bounded result, omission or timeout as proof.

The pure policy implementation is local. This additional proposal is
unsigned. No signed population was changed.

## Measurement

Visible source snapshots in `o200k_base`. The five BAIFAI part submissions
cost 779, 690, 241, 616 and 2,129 tokens. The two policy test snapshots took
1,568 and 1,614. The model harness took 1,884. The two combined division
harness snapshots took 4,739 and 4,783 including repeated source. The
two additional remainder controls took 50 and 65. These measurements
exclude short replacement commands, generated Lean assertions, prompts,
tool output and API overhead. Provider totals are unavailable.
