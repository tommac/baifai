# Version-pinned differential test declarations

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

The initial flag-4 design assumed that `C_ExternCSystem` changed ordinary C++ function linkage. A pinned-source search and explicit Clang probes disproved that assumption: overloads remain legal and names retain C++ mangling, including in real headers. Those probes initially lived outside the test sources, while the implementation carried an unsupported error based on the incorrect assumption. The behavioral question was not visible beside the BAIFAI code that needed it.

## Proposal

Add test-only `oracle` declarations to BAIFAI for externally checked compatibility claims. Each declaration would name the pinned tool/version, embedded source, language and target options, and exact observations such as status, output, and emitted symbols. A dedicated `baifai oracle` command would execute them only with an explicit oracle path and record version mismatches as inconclusive rather than passing. Oracle declarations would not enter delivered modules or grant the compiler access to another implementation. Ordinary `test` declarations would remain deterministic and self-contained.

## Acceptance test

Define a flag-4 C++ probe that requires both overload acceptance and the two ordinary mangled symbols, plus primary-file and real-header variants. Run it against the pinned Clang and against a different local version, proving that only the pinned invocation is authoritative. Cover failing observations, missing oracles, timeouts, and reproducible result records. Verify that `assemble`, `run`, and module IDs are unchanged by oracle declarations, and document the feature in `docs/GUIDE.md`.

## Compiler implementation evidence

The completed C++ correction removes the unsupported refusal and the now-unneeded private language marker. It adds execution and differential coverage for overloaded primary-file functions and an included flag-4 region, plus exact C++ `-M` and `-MM` comparisons. Guest self-build with cross-checking passed; the module remains tested rather than formally proven (`total_proven:false`). Native compiler SHA-256: `caa95682cd189a5cb6b5470bdf19d91e32b14d1980513f7163df11f2695607a3`.

Validation passed 90 BAIFAI unit tests, 143 end-to-end cases, 102 differential programs, 37 differential rejections, 37 driver cases, and 72 exact dependency scenarios. The unchanged strict comparison reported 64 of 64 agreements and zero faults. The separate Lean gate passed 10 theorems with no `sorryAx` or nonstandard axioms.
