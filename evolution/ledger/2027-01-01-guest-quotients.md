Demand: arithmetic-in-proofs

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Prove both checked compiler arithmetic entries | Lean 4.37.1 checked two projected five-block bodies for every signed word pair. A 15 by 15 grid for each operation agreed with the guest VM. | Give BAIFAI a typed rule for checked quotient and remainder. Require identical error tags and messages on both exceptional cases and prove the ordinary quotient, reconstruction and remainder bound. Keep all 22 altered graphs and both swapped-operation kernel controls failing. | Model proof and regression tests implemented. Guest checker rule and VM refinement open. Unsigned. |

The [test](../../tests/guest_division_results.py) uses the v3 guest with SHA-256 starting e1ecab698581. It assumes faithful inspection and projection, the opcode semantics and correct execution of the test. No strict blocker is removed. An early bounds proof left both limits folded. A negative control initially relied on a tactic message that changed between the two altered operations. The test now requires both the concrete contradiction and rejection of both universal results. One 450-call session exceeded 90 seconds. Thirty independent loads of 15 calls each passed under the same timeout per session.

The two complete harness snapshots used 3,249 and 3,359 visible o200k_base tokens. In order the seven trial logs used 835, 787, 270, 568, 548, 377 and 463. The separate negative transcript used 609. Provider totals are unavailable.
