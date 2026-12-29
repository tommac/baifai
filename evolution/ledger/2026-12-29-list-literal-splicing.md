# List-literal splicing

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

The exact-width predefined macro family adds 32 entries in eight related groups. Extracting each group into a pure helper would return a list, but a surrounding `list` expression cannot splice that result between other entries. The available choices are a flat block of duplicated constructor calls or an explicit fold with an accumulator. The list-concatenation proposal covers a standalone append operator, not ordered interpolation inside a literal.

## Proposal

Add `(splice xs)` as an element form in `list` and related literal constructors. For example, `(list PMacro first (splice (@exact_signed8 target)) last)` would produce one flat `[PMacro]` in the stated order. Each spliced expression must have the literal's list element type, is evaluated once, and may appear zero or more times among ordinary elements. The form should be equivalent to the corresponding concatenation, with no mutation or implicit flattening of nested lists. Empty and multiple splices are valid; non-list and wrong-element-type inputs are compile-time errors.

## Acceptance test

A guide module builds a list with leading, middle, trailing, empty, and repeated splices and proves equality with the fully enumerated list and with nested concatenation. Include generic element types, effect reporting for an effectful spliced expression, and rejection of a nested list where its elements have the wrong type. Host and guest compilers must produce identical modules and diagnostics. `make guide` covers these cases, while existing list literals retain their current representation and behavior.
