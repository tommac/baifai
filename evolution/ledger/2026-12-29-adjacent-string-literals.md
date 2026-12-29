# Adjacent string literals

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

The exact atomic-scope expansion tests need source and expected strings containing eleven macro names and values. Keeping each sequence on one physical line makes review and targeted edits harder. Explicit `str_concat` calls would add expression nesting and runtime operations to what is already one static textual value; the existing variadic-concatenation proposal does not remove that expression overhead.

## Proposal

Permit adjacent string literals in compact source to denote one literal, concatenating their bytes during lexing or parsing before type checking and code generation. Require whitespace or a line break between adjacent tokens, preserve each literal's existing escapes and UTF-8 rules, and retain a source span covering the complete sequence for diagnostics. Do not concatenate adjacent non-string tokens implicitly.

## Acceptance test

A guide program splits a macro-name sequence and its expected expansion over several lines and compares both with the corresponding single-literal forms. Empty segments, embedded newlines, escapes, and UTF-8 must produce identical bytes and module code. Adjacent strings must remain one expression inside calls and lists; a missing operator between a string and another token type must still be rejected. Host and guest compilers must produce identical modules and diagnostics, and `make guide` must cover the new forms without changing existing string literals.
