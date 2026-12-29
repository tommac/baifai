# Explicit enum discriminants

## Observation

Atomic predefined macros encode C memory orders as the contiguous values 0 through 5 and lock-free support as 0, 1, or 2. BAIFAI ADTs can represent the closed sets, but every conversion to the required integer token still needs a separate hand-written `match`. A raw `I` or `S` table instead permits unknown values and makes a transposed memory-order mapping well typed.

## Proposal

Add enums with explicit, unique signed discriminants and a declared integer representation:

```text
enum MemoryOrder: I = Relaxed(0) | Consume(1) | Acquire(2) | Release(3) | AcqRel(4) | SeqCst(5)
```

Provide a total `MemoryOrder.value` projection and a checked `MemoryOrder.from_i64` conversion returning an option. Variant construction and pattern matching retain ordinary ADT exhaustiveness. The declared representation fixes the value supplied to the projection; no host enum layout or unspecified discriminant is exposed. Duplicate or out-of-range discriminants are compile-time errors.

## Acceptance test

A guide module maps all six memory orders to their C values and converts every valid integer back to the expected variant. Unknown, duplicate, and out-of-range values are rejected or return `none` as appropriate. Pattern matching remains exhaustive when a variant is added, host and guest modules agree on every discriminant, and `make guide` covers round trips and invalid declarations without changing payload-bearing ADTs.

Status: proposal unsigned and unimplemented; signed population unchanged.
