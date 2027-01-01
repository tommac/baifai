Demand: arithmetic-in-proofs

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Prove both VM routes for signed division and remainder | The immediate path checks zero. Its signed right shift makes MIN impossible. Dividing −2⁶² by −1 still requires a boxed result. Both checked compiler functions stay open in strict verification of the replay module. | Let a BAIFAI result rule compose the tag-bit invariant, checked operation, allocation and readback. Require exact tagged guest results for every signed pair. Reject a changed fast quotient, slow remainder, error selector or fallback. | Lean 4.37.1 checked the projected dispatch and guest pair. Guest rule open. Unsigned. |

Run `python3 -B tests/vm_arithmetic.py CLI GUEST PROVER`. The [harness](../../tests/vm_arithmetic.py) cross-checks guest compilation of the interpreter and pins the inspected data and control paths. The [kernel test](../../tests/vm_arithmetic_lean.py) uses signed bit vectors and the projected arena. It proves value readback and raw VM error codes, including zero and MIN with −1 for both opcodes. The checked guest wrappers instead return the exact error strings without executing a failing instruction.

The proof uses resolved integer handles, enough fuel and an initial arena length plus two below 2⁶². It trusts inspection, projection, primitive operations and evaluation of the guest guards. General decoding, register resolution, effects, resource accounting, native execution and complete VM refinement remain open.

On Apple silicon, loading the entire 175,630-byte compiler through the nested VM exhausted the outer step budget during hashing. Without raising the limit, the test reassembles both exact nodes with their original IDs alongside two guard mutants. Strict verification refuted both mutants. Twenty original VM calls include four raw traps. Of four calls through a private interpreter with two operation swaps, exactly the two predicted results changed. Each swap separately broke the Lean proof. Eleven altered inspection records were refused.

Three failed Lean attempts needed explicit signed bounds, bit equalities and option reductions. Six captured prototype logs used 4,212, 501, 712, 379, 423 and 175 visible o200k_base tokens. An early strict zip failed on Python 3.9. A mutation initially targeted the unchanged arena operand and now targets the value. The successful integrated report used 974 tokens. The two test files used 4,044 and 3,699. Provider totals are unavailable.
