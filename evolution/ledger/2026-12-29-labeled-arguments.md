# Checked labeled arguments

## Observation

Language-specific predefined macros required adding a C/C++ Boolean through compilation, dependency generation, and sidecar APIs that already accept several positional strings, integers, and Booleans. Every call had to be updated positionally. A transposed `cxx`, system-header, or missing-header flag would still type-check, and long calls do not state which role each argument fills.

## Proposal

Permit declarations to assign mandatory argument labels and permit calls to supply labeled arguments by name. For example, a declaration could name `cpp`, `system`, and `missing_ok`, and a call could write those labels explicitly. Require every labeled argument exactly once, reject unknown and duplicate labels, and retain a declared evaluation order independent of presentation order. Unlabelled low-arity functions can keep the current positional form. This is checked statically and has no runtime representation cost.

## Acceptance test

A guide program declares a function with `cpp`, `system`, and `missing_ok` labels and calls it in two different label orders. Both calls produce identical machine code and results. Omitting a label, duplicating one, or using an unknown label fails with a declaration-specific diagnostic; a Boolean from the wrong labeled role cannot be substituted silently. Host and guest diagnostics and generated code agree, and existing positional programs pass `make guide` unchanged.

Status: proposal unsigned and unimplemented; signed population unchanged.
