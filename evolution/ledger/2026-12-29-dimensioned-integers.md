# Dimensioned integers

## Observation

Scalar layout predefined macros use signed integers for both byte sizes and bit widths. The width expressions multiply byte counts by eight, but the type system cannot distinguish the two units. A missed conversion or an accidental addition of bytes to bits remains well typed and can produce a plausible but wrong target macro. Plain checked newtypes could separate the values, but would not express the conversion rule.

## Proposal

Add compile-time dimensions for signed integer quantities, for example `I<byte>` and `I<bit>`, with multiplication by a declared exact conversion ratio:

```text
fn bits(I<byte>)->I<bit>:(scale 8 $0)
```

Addition, subtraction, and comparison require equal dimensions; multiplication and division propagate or cancel dimensions according to declared rules. Explicit conversion ratios must be nonzero and lossless for the requested result. Dimensions erase at runtime and do not change the underlying `I` representation, overflow behavior, or module ABI.

## Acceptance test

A guide program converts two bytes to sixteen bits and derives the target's eight-byte, 64-bit layout. Adding `I<byte>` to `I<bit>` is rejected, as is an undeclared or lossy conversion. Host and guest generated code matches explicit integer arithmetic, overflow behavior remains identical, and `make guide` covers arithmetic, comparisons, conversion, rejection, and ABI equivalence.

Status: proposal unsigned and unimplemented; signed population unchanged.
