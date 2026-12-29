# Checked integer range types

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

The stack-protector selection is stored as an unrestricted `I`: `-1` means no explicit option and 0 through 3 select off, normal, strong, and all. The parser produces only those values, but function types do not express that invariant; a future caller can store or pass any integer. The macro helper currently treats out-of-range values as off, which can hide a caller defect. Using an ADT for four modes plus an option for the unspecified case would avoid sentinels but adds repetitive constructors and matches to every propagation layer.

## Proposal

Add checked integer range aliases, for example `type SSPMode = range I 0 3`, with `O<SSPMode>` representing an unspecified selection. Range bounds must be integer literals in order. In-range literals are accepted directly; out-of-range literals are compile-time errors. Computed unrestricted integers require an explicit checked conversion returning an option, while operations on ranged values must either prove the result remains in range or require another checked conversion. A range alias is not a unit or dimension and does not change runtime representation.

## Acceptance test

A guide module models the four protector modes and an optional explicit selection without sentinel integers. Cover lower and upper bounds, invalid literals, checked conversion of 0/3/4/-1, overflow at range boundaries, generic containers, serialization, and host/guest diagnostic equality. Convert driver option parsing and macro selection so an invalid mode cannot reach `driver_ssp_macros` without an explicit checked conversion. `make guide` and the complete Clang compatibility gate must pass, with existing valid driver behavior unchanged.
