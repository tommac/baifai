# Typed macro parameter kinds

## Observation

The preprocessor stores every macro parameter as a string in `[S]`. GNU named variadic support therefore encodes a named pack by appending `...` to its source-level identifier, while a standard pack retains the special identifier `__VA_ARGS__`. Parsing, parameter lookup, argument normalization, and `__VA_OPT__` must all agree on this spelling convention. The type checker cannot distinguish a source identifier from this internal encoding, so omitting one decoding site still produces a well-typed compiler with incorrect macro expansion.

## Proposal

Introduce an explicit parameter ADT such as `adt MacroParam = Fixed(S) | Variadic(S)`, store `[MacroParam]` in `PMacro`, and use `Variadic("__VA_ARGS__")` for the standard form. Provide one projection for the source-level name used by substitution and stringizing, and one kind query used by argument normalization and `__VA_OPT__`. Keep the encoding private to parsing if migration must be incremental, but make construction and matching exhaustive rather than relying on suffixes at independent call sites.

## Acceptance test

A guide program constructs fixed, standard variadic, and GNU named variadic parameter lists. Exhaustive matching returns the correct source-level name for stringizing and the correct kind for pack normalization. Adding a new parameter kind without updating either consumer is a compile-time exhaustiveness error. The C preprocessor differential fixtures retain identical expansion for empty, omitted, forwarded, stringized, pasted, and `__VA_OPT__` packs, and `__VA_ARGS__` remains distinct from a differently named GNU pack.

Status: proposal unsigned and unimplemented; signed population unchanged.
