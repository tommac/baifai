# Composite refinement types

## Observation

The builtin macro table stores `PMacro` as a structural tuple containing a name, replacement text, parameter list, and function-like flag. Adding the widest-integer constant macros required both object-like and function-like entries. The tuple type admits impossible states, such as an object-like macro with a nonempty parameter list, and every consumer must trust that construction preserved the intended relationship. A scalar-only nonzero refinement would not solve this cross-field invariant.

## Proposal

Generalize refinement declarations to arbitrary underlying types with a pure, total predicate. For example:

```text
refine PMacro = (* S S [S] B) where @valid_macro
```

Construction from the underlying type must be checked and return a result; pattern matching or an explicit projection can recover the underlying value. Once constructed, the refined value can flow through lists and function boundaries without repeating the same validation. The checker must treat refinement failure as an ordinary explicit error and never assume the predicate for an unrefined input.

## Acceptance test

A valid zero-parameter function-like macro and an object-like macro without parameters construct successfully. An object-like macro with parameters is rejected at its checked construction site, and an unrefined tuple cannot be passed where `PMacro` is required. Invalid values cannot reach macro expansion without a diagnostic. Host and guest builds agree, `make guide` covers construction, projection, rejection, and proof use, and existing structural tuples remain unchanged.

Status: proposal unsigned and unimplemented; signed population unchanged.
