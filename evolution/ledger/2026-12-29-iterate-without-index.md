# Indexed-free iteration

## Observation

Deriving a signed integer maximum needs to apply `x -> 2*x + 1` once per value bit. Expressing this as `fold (range ...)` requires a two-argument step whose second argument is the unused range element. The guest build now reports `pp_signed_max_step.$1` as unread. Adding a fake use would obscure the actual computation, while a recursive helper would add an unnecessary divergence effect.

## Proposal

Add a checked `iterate count initial step` operation that applies a one-argument pure step exactly `count` times and returns the accumulated value. Unlike `fold` over `range`, it has no synthetic element parameter. Require a nonnegative count with an ordinary checked precondition, preserve the existing proof/measure rules, and lower it to the same bounded loop representation as an equivalent fold.

## Acceptance test

With step `x -> 2*x + 1`, iterating zero times returns zero, seven times returns `127`, and sixty-three times returns `9223372036854775807`. The step has no unread index and no divergence effect. A negative or unproven count receives the same host/guest precondition diagnostic, generated code matches the equivalent fold, and `make guide` covers zero, boundary, and rejected cases.

Status: proposal unsigned and unimplemented; signed population unchanged.
