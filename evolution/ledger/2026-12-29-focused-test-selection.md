# Focused test selection

## Observation

Each small predefined-macro slice adds a focused BAIFAI test, but the available build and run commands execute every test in the module. The compiler now has 72 unit tests alongside the separate end-to-end suites, so an agent investigating one exact-token failure must rerun unrelated cases after every edit.

## Proposal

Add exact-name test selection to the existing commands:

```text
baifai run FILE.bf --test preprocess_arm_feature_macros --json
baifai build-total FILE.bfc FILE.bf --test preprocess_arm_feature_macros --json
```

`run` executes only the selected test. `build-total` must still compile and prove the complete module, but executes only the selected test. An unknown name is an error, not a successful empty run. Without `--test`, behavior remains unchanged. The JSON reply must name selected tests explicitly so a filtered result cannot be mistaken for a full-suite pass.

## Acceptance test

Build a guide module with three tests, one deliberately failing. Verify exact selection of passing and failing tests, an unknown-name diagnostic, unchanged unfiltered behavior, and complete proof coverage under filtered `build-total`. Host and guest output must agree, and JSON output must distinguish one selected passing test from an all-tests pass.

Status: proposal unsigned and unimplemented; signed population unchanged.
