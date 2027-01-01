Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Keep VM arithmetic and collection evidence bound to the interpreter version | Tail-call support changed the call dispatch, type pool and block entry. It moved register numbers even in ordinary return and match paths. | Add a BAIFAI proof rule for renaming registers and types across a separately checked, unchanged control path. Bind source, compiler and output first. Require the same branch operands and targets and reject mixed VM evidence, changed trace conditions or dropped resume arguments. | Two explicitly reviewed versions pass the scoped projection checks. General rule open. Unsigned. |

The [arithmetic](../../tests/vm_arithmetic.py) and [collection](../../tests/vm_collections.py) tests retain the 2.3.1 source, image, graph and mutant pins. The source at 40df4c39, SHA-256 starting fcac1c54b523, independently builds with guest e1ecab698581 to 8d8e857feb6d. Each version requires its own complete scope and type pool. Blocks 0 through 181 of instruction dispatch agree after accounting for two final return targets relative to the end. The implementation of call opcode 96 differs.

For branch readback the test checks the new complete block evaluator before removing its additional trace guard and resume argument in a private projection. Undoing the two-register shift and five changed type references must reproduce the old complete declaration. This checks the existing proof slice. It gives no assurance about resume behavior, tail calls, depth limits or the rest of either VM.

The first comparison missed two changed type indices. The second recovered the original declaration exactly. Both mixed-version controls and both missing-resume controls were refused. The two comparison logs used 2,349 and 918 visible o200k_base tokens. The final projection report used 137 and the test diff used 4,922. Provider totals are unavailable.
