# Checked tuple-field update

## Observation

Extending the preprocessor state to six fields required every state transition to reconstruct the whole tuple positionally. This made independent changes to output, macros, dependencies, and flags verbose and allowed stale arity hashes and extra compile cycles. The existing static projections already know the tuple shape, but replacing one field still requires copying every other field explicitly.

## Proposal

Add a statically checked tuple-update operator, for example `(tup_set state 2 deps)`, that returns the original tuple with only the selected field replaced. The field index must be a literal and in range, and the replacement must have exactly the declared field type. Lower it to the existing structural tuple operations without changing mutability or evaluation order. This is deliberately narrower than named records and does not hide tuple representation.

## Acceptance test

A guide program replaces each field of a six-field tuple and verifies that all other fields remain unchanged. The guest compiler rejects an out-of-range literal index and a replacement of the wrong type. Nested and generic tuples retain their structural types, and existing tuple construction, projection, equality, and `make guide` results remain unchanged.

Status: proposal unsigned and unimplemented; signed population unchanged.
