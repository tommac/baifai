# Bitflag enums

## Observation

The `FPCLASS` predefined macros assign individual bit values to floating-point classes. BAIFAI can store each replacement as text and can model masks with `band` and `bor`, but a named closed set of flags still requires separate declarations and hand-written numeric mappings. Explicit-discriminant enums would model one exclusive value, not a checked combination of independent flags.

## Proposal

Add bitflag declarations whose named members have explicit, unique, single-bit discriminants:

```text
bitflags FPClass = SNan(0x0001) | QNan(0x0002) | NegInf(0x0004)
```

Provide checked union, intersection, membership, subtraction, and conversion to and from the declared integer representation. Conversion from an integer rejects unknown bits. An empty set is representable, and operations preserve a canonical representation rather than source spelling or operand order. Explicitly named masks composed entirely of declared flags may be included without being single-bit members.

## Acceptance test

A guide module constructs positive and negative class masks, tests membership, removes a flag, and round-trips every declared value. Unknown bits and duplicate or non-single-bit member definitions are rejected. Empty sets and named composite masks work identically in host and guest builds, generated code uses ordinary integer bit operations, and `make guide` covers canonical equality and all rejection cases.

Status: proposal unsigned and unimplemented; signed population unchanged.
