# One loaded equality branch

This experiment checks one decision rule and one two-input guest module. The command uses the Apple silicon guest CLI and rebuilt compiler. It requires Lean 4.37.1 and the five source files pinned by [the existing development model test](../../tests/guarantee_model.py). It reads those sources from a BAIFAIProver checkout and builds fresh Lean objects in a temporary directory. A release checkout of BAIFAIProver may lack them.

```sh
python3 -B tests/guarantee_loaded.py target/cli/baifai target/baifai/rebuilt.bf ../BAIFAIProver
```

The [target](sentinel.bfc) selects the second input when the first signed 64-bit input equals −1 and selects the first input otherwise. Both inputs may have the same value. Inputs have no preconditions. The [checker](checker.bfc) accepts a descriptor of the input slot, comparison literal, equal-arm result slot and unequal-arm result slot. Its domain is one pure i64 equality branch with immediate results from the inputs. The harness checks this shape before extracting the four numbers. A descriptor alone never certifies a module.

The [test](../../tests/guarantee_loaded.py) rebuilds both functions with their result contracts under `build-total`. It requires the reviewed source and artifact hashes. The Lean kernel checks both concrete image layouts including the single alias, node reference, purity, signature and body bounds. The pinned decoder reads both executable regions. The proof ignores serialized verdicts and checks the result independently of the declared postcondition bytes.

- For every admitted path the decoded checker implies the required result for all input pairs in the integer model. The concrete target decodes as one such path. This covers both i64 extrema.
- The scalar simulation separates equality, branching and return. It relates the projected target selection of the rebuilt guest interpreter to the model, including the inline signed comparison with −1. It checks both Boolean handles.
- `readAfterPush` proves integer handle creation and lookup in the projected arena, even after appending more slots. `readBoth` checks both input values after both allocations. `handleRefinement` composes these results with the decoded target's comparison, register, branch, return and unboxing. It equates the resulting value with the integer model for **all** signed 64-bit input pairs. The initial arena must have length plus one below 2⁶² so both boxed allocations can use nonnegative handles, distinct from the VM's −4 fallback code.
- The actual CLI replays both modules via `load` and `call_export`. The guest interpreter also runs as a module via `eval_export` with contracts enabled. A two-step budget must fail at the three-step target. An unknown entry must fail.
- An incorrect return and an incorrect checker must fail strict compilation. The harness separately builds each without evidence to reproduce the violation. Swapping destinations in a private interpreter copy makes both the body and its contract take the wrong branch. Six changed results must be observed on identical target bytes, including −1 in place of 10 for inputs (−1, 10).
- A second private copy writes −1 instead of the supplied payload when boxing. On the same target bytes, the VM must incorrectly return 10 at both i64 extrema with fallback 10. `corruptPayload` checks the minimum case in Lean. Both planted faults can pass the guest contract. Four separate inspection controls must reject a wrong payload projection, a wrong comparison arm, a wrong input vector and numeric 1 substituted for Boolean true.

## Trust boundary

The proof assumes the stated scalar meanings, an append-only arena, sufficient comparison fuel and successful entry to the projected integer path. The test harness checks specific compiled instructions and their operands in the pinned VM, including `vm_mk_i64`, `vm_push_slot`, `val_i64`, `val_kind`, the equality case of `vm_try_fast_inst`, both `val_bool` branches, and the branch and return instructions. It passes the stored payload operands and branch indexes to Lean. The mapping from the guest inspector's instructions to the model remains manually reviewed. The kernel reasons about a list of integer kind/payload pairs. Other slot fields and VM state are outside the model. The Lean decoder treats postconditions as separately delimited metadata here. It does not prove the production loader, general arena, full instruction loop, contract evaluator, effects or machine-code execution. Observed VM calls are tests. Full VM and native refinement stay open. This experiment grants no deployment authority.

A changed compiler output, VM or development model needs review. Preserve the previous witness and rerun the controls before updating any pins.

See [interpreter proofs by edition](VM.md) for the additional checks, assumptions and controls beyond this first experiment.
