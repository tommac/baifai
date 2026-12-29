# Source-validated predefined macro names

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

The pragma predefined macro acquired a trailing `__` in both the implementation and its direct unit expectation, so those checks agreed with each other but not with pinned Clang. A lexical C-identifier validator would also accept the typo. The validated-foreign-literals proposal covers C type spellings, but does not tie a predefined name to the source-derived compatibility contract.

## Proposal

Extend validated foreign-language literals with a closed symbol-set validator for external names. A predefined-macro declaration would use a literal checked against the pinned manifest, conceptually `validated CMacroName "__PRAGMA_REDEFINE_EXTNAME" @validate_predefined_name`. Unknown names, aliases not licensed by the manifest, and language/target mismatches must be compile-time diagnostics. The manifest remains data reviewed against the pinned source; validation does not infer correctness merely from lexical syntax or from repeating the same string in a test.

## Acceptance test

The exact pragma spelling passes for C and C++ on AArch64 Darwin, while the trailing-underscore spelling is rejected by host and guest compilers at its literal. Tests also cover a valid conditional macro rejected in the wrong language or target, a duplicate with incompatible contracts, and a deliberately changed manifest entry. `make guide` covers the validator mechanics; the Clang compatibility suite must independently verify ordinary expansion and absence of the incorrect alias.
