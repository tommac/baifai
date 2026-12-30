# Assertion source spans

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

The include-level regression test contains direct expansion, conditional expansion, marker-transition, and complete-source assertions. One failed, but the diagnostic identified only the test name, a block/register coordinate, and optimized frame locals. It did not identify the source assertion. Manual labels would help only after an author predicts where diagnostics are needed; table-driven tests address independently generated cases but not several assertions in one hand-written test.

## Proposal

Preserve the source span of every `assert` expression through host and guest compilation and include its file, line, column, and original expression digest in `E_TEST_ASSERT` diagnostics. This is automatic and independent of the proposed optional assertion label. A `baifai run` result should be able to point directly to the failing source form without requiring source changes or `trace`. Optimizations and test deduplication may share instructions, but must retain a deterministic source-span mapping for each named test.

## Acceptance test

A guide module has two assertions with different source expressions and the second fails. Host and guest JSON diagnostics identify the second assertion's exact source span and digest, while manual labels remain optional and both are reported when present. Optimized and unoptimized runs agree, identical deduplicated tests retain their own source mappings, and malformed or generated code without a physical span receives an explicit generated-location marker rather than an invented file position.

## Compiler implementation evidence

The `__INCLUDE_LEVEL__` slice defines the builtin once and computes its value from the existing absolute depth state. Real source entry starts at zero for a primary file and otherwise adds one to the parent's absolute level; marker entry and return update the same state, and include return restores it. Direct BAIFAI assertions cover primary, nested, and marker-active child-depth calculations plus direct, conditional, and GNU-marker expansion. C and C++ fixtures add nested, guarded/repeated, mixed real/presumed, and `#line` cases. The initial nested execution probe exposed and rejected a double-counted depth before this evidence was accepted.

Guest self-build with cross-checking passed; the compiler remains tested rather than formally proven (`total_proven:false`). Native compiler SHA-256: `240178129566fec366d92434789d53d384c7b02e14b85edf3b0a4de4c58b77a7`.

Validation passed 91 BAIFAI unit tests, 145 end-to-end cases, 104 differential programs, 37 differential rejections, 37 driver cases, and 72 exact dependency scenarios. The separate Lean gate passed 10 theorems with no `sorryAx` or nonstandard axioms. The unchanged strict comparison reported 64 of 64 agreements and zero faults (63 matches and one allowed refusal).
