# Raw multiline strings in compact source

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

The direct `__BASE_FILE__` test embeds C source containing newlines, backslashes, and quoted filenames in an ordinary compact `S` literal. Every physical line and quote needs escaping, making the behavioral input difficult to compare with the standalone C fixture and increasing the chance that a test exercises different text than intended. Prefix `.bfp` already has raw multiline triple-quoted strings, but compact `.bfc` does not.

## Proposal

Accept raw multiline `"""..."""` string literals in compact source with the same contents and type as the existing prefix form. Newlines, backslashes, and single double-quote characters stand for themselves; the closing triple quote is the only terminator. The representation, UTF-8 validation, module identity, and runtime value must match the equivalent escaped compact literal. This is source syntax only and does not add implicit escape processing or interpolation.

## Acceptance test

Add one `.bfc` guide program and one `.bfp` program whose raw multiline literals contain physical newlines, backslashes, quotes, and non-ASCII text. Compile equivalent escaped and raw forms with host and guest compilers and require identical values and module IDs. Cover empty raw strings, a trailing backslash, an unterminated literal, and a closing-delimiter sequence. `make guide` must compile the new programs, and `docs/GUIDE.md` must describe compact and prefix support together.

## Compiler implementation evidence

The `__BASE_FILE__` slice adds a dynamic builtin backed by primary presumed-file state. Primary entry records the driver-supplied spelling; directives update it only at physical depth zero and marker depth zero. Real-header directives preserve it, primary `#line` at depth zero updates it, marker entry and nesting preserve it, and marker return to zero adopts the returned filename. Builtin dispatch now uses a string `case`, with direct, indirect, C, and C++ execution coverage.

Guest self-build with cross-checking passed; the compiler remains tested rather than formally proven (`total_proven:false`). Native compiler SHA-256: `9b51a58dc60994d44f402dc46140451fe882d2a54f4d8df287986a57941154ff`.

Validation passed 92 BAIFAI unit tests, 147 end-to-end cases, 106 differential programs, 37 differential rejections, 37 driver cases, and 72 exact dependency scenarios. The separate Lean gate passed 10 theorems with no `sorryAx` or nonstandard axioms. The unchanged strict comparison reported 64 of 64 agreements and zero faults (63 matches and one allowed refusal).
