# Table-driven tests

## Observation

The floating-limit predefined macros add fifteen exact token-sequence cases and six absence cases. Their BAIFAI unit test repeats long macro-name and replacement-text lists, while the C and C++ fixtures encode the same matrix separately. A single monolithic test also makes one failure stop later rows, so an agent must edit and rerun the whole declaration to expose independent faults.

## Proposal

Add table-driven test declarations that expand a closed, pure, total list of cases into independently named tests:

```text
test_each floating_limit(@floating_limit_cases) name row:
  (assert (== (@expand (.0 row)) (ok R<S,S> (.1 row))))
```

Each row receives a stable name derived from the declaration and its literal `name` field, runs with the ordinary test limits and capability rules, and reports that case name on failure. Case generation must happen during compilation without emitting a runtime test-discovery mechanism. Duplicate case names, open or effectful tables, and non-total generators are compile-time errors. This complements module constants, which share values, and compile-time assertions, which reject a failed invariant during every build.

## Acceptance test

A guide module supplies three named rows, including an empty replacement and an exact foreign token sequence. Host and guest builds enumerate three independent tests, and changing one expected result reports only that named case while the other two still run. Duplicate names and effectful or non-total case tables are rejected. `make guide` covers generation, execution, diagnostics, and host/guest agreement; existing `test` declarations retain their current behavior.

Status: proposal unsigned and unimplemented; signed population unchanged.
