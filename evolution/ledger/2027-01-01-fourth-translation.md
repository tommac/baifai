Demand: what-a-verdict-rests-on

| Iteration | Evidence | Recommendation and test | Status |
|---|---|---|---|
| Bind every self-build and translation receipt to its actual evaluator | Adding two results changes the compiler program ID. A self-build uses a different compiler and runtime from the reference translation. A direct fixture test without the Makefile environment looked for the wrong compiler and failed closed. | Have BAIFAI name the compiler bytes, interpreter and runtime in every nested build. Replay after changing a result. Reject a missing or changed receipt field and require the same source bytes whether launched through Make or with an explicit guest path. | Unsigned. Four development translations have independent receipts. Universal compiler and native VM correctness are open. |

The local compiler-as-compiler tests used the BAIFAI command
`bd8115260139a0637487348ddf56521bd6dcc983c5a3d638ca0506cadd483442`
built for Apple silicon from driver bytecode
`e526376c41f20d96de1be0a81ce1a52a6115a7b9bfa703a72ae48400537a636d`,
guest VM `58c81c04196ce5d68e05bc9162256a0effe3292faa87c800d4c7c4972d90cee3`
and runtime `eb3d28f7114bdf6b967d7de968d130064cabec7d5438fe6886024af947362368`.
At 3,584 MiB, all 28, 29 and 31 result images reproduced themselves
and all 88 altered implementations failed. The [contract harness](../../tests/result_contracts.py)
binds both sets of bytes, counts and step charges. The reference
command performs strict checks and rejects the changed implementations.

Separately the [translation check](../../tests/result_translation.py)
used the locked prover and the reference v3 compiler. The 31-result
input gave 225 region proofs and 151,549,548 replayed rows with receipt
`5e04bd091b4a07709b07ad77e44b3b5bfa7a5a95ee03753a5b0f6cdb6b4d9570`.
All 28 controls on the new receipt passed. These rows describe how v3
compiled that one input. They do not describe the compiler running on
itself. Neither runtime received new production permissions.

Measured with o200k_base, the visible fourth translation log used 562
tokens and its receipt 527. The direct missing-compiler failure used
126. The fixture harness now uses the explicitly supplied guest with
or without the exported environment. Provider totals are unavailable.
