# Error context at early-return boundaries

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

The same source-operand parser now handles `#line` and GNU numeric line markers. Its malformed-number and missing-number diagnostics still say `#line`, and `?` propagates those strings unchanged. Adding the enclosing directive's name currently requires another explicit match at the call boundary, even when every error should receive the same context.

## Proposal

Add a standard `result_context` operation for `R<S,T>` that takes an error prefix and returns successful values unchanged while prefixing errors. It should compose with `?`, so a caller can attach `#line` or `GNU line marker directive` once without unwrapping and rebuilding the result.

## Acceptance test

Cover successful values, missing numbers, malformed numbers, invalid filenames, and an already contextualized nested result in both host and guest execution. Confirm that successful values and error payloads remain otherwise unchanged, document the operation in `docs/GUIDE.md`, and use it to give `#line` and numeric markers distinct diagnostics.

## Compiler implementation evidence

Basic GNU `# NUMBER` and `# NUMBER "FILE"` markers share source remapping with `#line`; numeric flags remain explicitly pending. Guest self-build with cross-checking passed, and the module remains tested rather than formally proven (`total_proven:false`). Native compiler SHA-256: `78df93e12a0d989784ab7243a52e2c6ac54009fd27cda1c67567a5533ea2775e`.

Validation passed 90 BAIFAI unit tests, 96 differential programs, 36 differential rejections, and 37 driver cases. The unchanged reviewed comparison reported 64 of 64 agreements and zero faults.
