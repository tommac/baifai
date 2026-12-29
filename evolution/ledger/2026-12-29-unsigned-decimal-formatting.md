# Unsigned decimal formatting

## Observation

Target size macros can use `i64_to_str` because their values are small. The adjacent limit macros cannot: values such as `__SIZE_MAX__` and `__UINT64_MAX__` occupy the full unsigned 64-bit range, while `i64_to_str` interprets the same `I` bits as signed. Every compiler or generator needing an unsigned decimal replacement would otherwise grow another hand-written digit loop.

## Proposal

Add `u64_to_str(I)->S`, which interprets the argument as an unsigned 64-bit bit pattern and emits its canonical decimal representation without a suffix. It complements the existing unsigned arithmetic and comparison operations; signed `i64_to_str` remains unchanged. If a distinct unsigned machine type is adopted, make this a checked operation on that type with an explicit bit-pattern conversion from `I`.

## Acceptance test

The operation formats zero as `0`, the signed maximum as `9223372036854775807`, the sign-bit value as `9223372036854775808`, and all bits set as `18446744073709551615`. Leading zeroes are never emitted. Host and guest output agree, generated C replacements containing those results lex with the expected unsigned type and value, and `make guide` covers all four boundaries.

Status: proposal unsigned and unimplemented; signed population unchanged.
