# Immutable module constants

## Observation

The predefined macro table has grown past one hundred entries, and separate unit tests reconstruct the same C or C++ table by calling `pp_builtin_macros`. BAIFAI can state pure functions and tests, but it has no module-level immutable value declaration for a closed, pure, total expression. This repeats construction in each caller and prevents the module from naming a single verified table value for reuse by tests, compile-time assertions, and runtime entry points.

## Proposal

Add immutable module constants with an explicit type and a closed, pure, total initializer:

```text
const c_builtin_macros: [PMacro] = @pp_builtin_macros false
```

The compiler should evaluate or materialize the value once per module rather than inline its construction at every reference. Constants must be immutable, cannot capture parameters, and cannot have effects. Initialization order must not require a mutable global initialization protocol; cycles between constants are compile-time errors. Compile-time assertions should be able to reference the same value without causing a distinct runtime copy.

## Acceptance test

A guide module defines a nonempty constant list and references it from two functions and one compile-time assertion. Host and guest results match direct construction, generated code materializes the list only once, and source inspection or module metadata confirms one shared value rather than duplicated constructors. Effectful, open, cyclic, and non-total initializers are rejected. `make guide` covers these cases and constant values remain identical across host and guest builds.

Status: proposal unsigned and unimplemented; signed population unchanged.
