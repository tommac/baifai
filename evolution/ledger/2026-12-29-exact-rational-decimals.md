# Exact rational arithmetic and decimal rendering

## Observation

The half-precision predefined macros expose exact binary-format relationships: `__FLT16_DENORM_MIN__` is 2^-24, `__FLT16_EPSILON__` is 2^-10, and `__FLT16_MAX__` is 65504. The compiler must preserve their decimal token sequences, but BAIFAI has only signed integers and `BigInt`, so the table records trusted strings and tests cannot independently derive or check those values. Later floating constant folding will need the same exact arithmetic rather than host floating-point approximations.

## Proposal

Add exact rational values backed by normalized `BigInt` numerator and denominator values, with checked arithmetic, comparison, and explicitly rounded decimal scientific formatting. Construction rejects a zero denominator; operations normalize signs and reduce by the greatest common divisor. Formatting takes an explicit significant-digit count and rounding mode and never passes through a machine float. For example, a total operation should render `(rat_pow2 -24)` to `5.9604644775390625e-8` at 17 significant digits.

Keep source-token preservation separate from numeric rendering: predefined macro bodies can be generated or checked from exact values, while validated foreign-language literals remain responsible for parsing source tokens.

## Acceptance test

A guide program derives 2^-24, 2^-14, 2^-10, and 65504 and renders the four corresponding `FLT16` significands and exponents exactly as Clang does. It also covers negative exponents, carry into a new exponent, zero, negative values, and rejection of a zero denominator. Host and guest results are byte-identical, extreme `BigInt` exponents have explicit resource diagnostics, and `make guide` demonstrates that no machine floating-point operation participates.

Status: proposal unsigned and unimplemented; signed population unchanged.
