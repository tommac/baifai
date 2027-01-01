Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| State the exact operand count when verifying a checker | The [guest controls](../../verification/rank-arguments.bfc) call two new helpers directly. A typed register map can carry extra operands even when a checked program cannot. Both helpers rejected the extra operand, but the first draft of each contract missed its count and demanded acceptance. Both tests failed with `E_POSTCONDITION`. | Provide an exact instruction pattern that binds operands and checks arity as one operation. A correct ternary selection and two-operand mask must match. Reject a fourth argument of either selection, a third comparison operand and a third mask operand. Require the same results for all representable helper inputs without an extra precondition. | Both contracts now check arity. All examples pass under VM contract checking. Universal proofs by the guest are open. Unsigned. |

The former test image had program ID prefix `7dcc0f37bedc`. The controls observed a false predicate return and a violated postcondition in both helpers. The updated test program `cbf349fcc246` returns the expected verdicts and checks the result contracts. This tests the internal helpers on typed data. It provides no evidence of an accepted invalid compiler program. The underlying decision logic and the compiler's requirements were unchanged.

On Apple silicon with compiler `e1ecab698581`, the first assembly and failing execution logs used 285 and 2,711 visible o200k_base tokens. The repaired logs used 290 and 200. Strict checking of the thirteen named helpers still returned thirteen form refusals in 963 tokens. Provider totals are unavailable.
