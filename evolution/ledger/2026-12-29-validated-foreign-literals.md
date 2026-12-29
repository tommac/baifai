# Validated foreign-language literals

## Observation

The predefined alias macros expose C type spellings such as `long unsigned int` as BAIFAI `S` values, while their limits and widths are derived separately from `Ty`. Nothing in the BAIFAI type system connects the spelling to that parsed type. A typo in the string or a changed target layout can therefore make the replacement text disagree with the compiler's own semantics until a differential fixture happens to catch it. Existing raw-text proposals reduce escaping but do not validate embedded languages.

## Proposal

Add validated foreign-language literals that run a named pure, total parser during compilation and produce its structured result. One possible form is:

```text
validated CType "long unsigned int" @parse_c_type
```

The parser returns a result type; an error is a compile-time diagnostic at the literal, and a successful value carries both the canonical source spelling and the parsed representation. The macro table can then obtain its replacement text and `Ty` from the same value rather than maintaining unrelated copies. The feature should be extensible to other checked embedded grammars, not hard-code C into the BAIFAI runtime.

## Acceptance test

A valid C spelling compiles to the expected structured type and reproduces Clang's canonical replacement text. An invalid declaration fails the host and guest builds with the literal's source location and parser diagnostic. A target-layout change cannot leave the alias spelling and limit derivation disconnected. `make guide` covers success, rejection, canonical output, and host/guest agreement without emitting runtime parser calls.

Status: proposal unsigned and unimplemented; signed population unchanged.
