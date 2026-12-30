# Checked ASCII character construction

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

Generating a fixed-width C octal escape requires turning each numeric digit value into its ASCII character. Using `i64_to_str` for that step produced the decimal spelling `51` instead of the character `3`; the `#line` regression test caught the error. The working alternative, converting a one-element byte list to a string, is indirect and only meaningful for ASCII-valued bytes.

## Proposal

Add a checked `ascii_char(I)->O<S>` operator that returns the one-character UTF-8 string for inputs from 0 through 127 and `none` otherwise. This states the intended conversion directly and removes a recurring manual byte-list/string conversion from generators and checkers.

## Acceptance test

Exhaustively compare all inputs from 0 through 127 with conversion of the corresponding one-byte sequence, including NUL, and require `none` for negative and greater inputs. Verify identical host and guest behavior, add the operator to `docs/GUIDE.md`, and use it in fixed-width octal generation so `\303\251`, `\000`, and `\007` are emitted exactly.

## Compiler implementation evidence

The `#line` filename slice supports simple, octal, hexadecimal, and universal-character escapes, with Clang-compatible digit limits and Unicode-scalar checks. Generated `__FILE__` literals preserve control and UTF-8 bytes through fixed-width octal escapes. The implementation uses the existing indirect byte conversion; the proposed operator is not implemented.

Guest self-build with cross-checking passed; the module remains tested rather than formally proven (`total_proven:false`). Native compiler SHA-256: `53b658a5ac08d22d0c4dfcbaabeae13fa93f26eca1d852ce5132676de3d7f44b`. Validation passed 90 BAIFAI unit tests, 95 differential programs, 35 differential rejections, and 37 driver cases. The unchanged reviewed comparison reported 64 of 64 agreements and zero faults.
