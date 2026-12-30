# Exact sequence patterns in case expressions

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

GNU line-marker flags form a small closed grammar over token sequences: `1 3 4`, `2 3 4`, and `3 4`, plus shorter prefixes. BAIFAI's `case` selects one integer or string at a time, so the parser must fetch four positional sentinel tokens, check their kinds separately, and nest conditionals for each sequence. The accepted grammar and the arity checks are therefore distributed across several branches even though both are fixed literal data.

## Proposal

Extend `case` with exact finite-sequence patterns for lists, with an explicit final `_` arm. For example, a token-spelling list could select `(seq "1" "3" "4")`, `(seq "2" "3" "4")`, or `(seq "3" "4")` directly. A sequence pattern matches only the same length and elements; it performs no slicing or prefix match. Element literals may be strings or integers, and duplicate or overlapping patterns are compile-time errors. Existing scalar `case` behavior remains unchanged.

## Acceptance test

Add guide programs covering empty, shorter, longer, equal, and differently ordered sequences, with both string and integer elements. Verify that only the selected result evaluates, duplicate patterns are rejected, and host and guest execution agree. Reimplement the GNU marker grammar using sequence patterns and run every accepted and rejected flag permutation, comparing behavior and diagnostics with the positional parser. Update `docs/GUIDE.md` with pattern syntax and exhaustiveness rules.

## Compiler implementation evidence

The C flag-4 slice uses the existing positional parser and separately tracks filename presence so filename-less markers preserve system state. C++ extern-C system markers fail explicitly until per-region linkage is implemented; the internal language-mode marker is installed after command-line macro processing. Guest self-build with cross-checking passed, and the compiler remains tested rather than formally proven (`total_proven:false`). Native compiler SHA-256: `04575e18e42285384b3844ce6789c5ee20f2f9fe9505d09070a565d8c63f1962`.

Validation passed 90 BAIFAI unit tests, 141 end-to-end cases, 100 differential programs, 37 differential rejections, and 37 driver cases. Exact dependency output passed 70 scenarios, including flag 4, filename-less preservation, and return to user state. The unchanged strict comparison reported 64 of 64 agreements and zero faults. The separate Lean gate passed 10 theorems with no `sorryAx` or nonstandard axioms.
