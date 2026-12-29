# Distinct token-index and source-position types

## Observation

The `__VA_OPT__` definition validator receives a token index and a byte-position limit, both represented as `I`. A nested-validation call accidentally used the closing token's index as its byte-position limit. The program type-checked, but the inner scan ended immediately and initially accepted nested `__VA_OPT__`. A direct result-level rejection test exposed the error.

## Proposal

Add checked newtype declarations for scalar domains, with explicit constructors and projections but identical runtime representation. For example, `newtype TokenIndex = I` and `newtype BytePos = I` would make token indexing and source-limit calls reject mixed domains. Provide explicit, checked conversions only at operations that genuinely relate the domains, such as projecting a token's position. Do not infer a conversion from shared representation.

## Acceptance test

Compile a guide program that passes `TokenIndex` to token lookup and `BytePos` to source slicing. The guest compiler rejects either value passed to the other domain, while explicit conversion round-trips and generated machine code match the underlying `I` operations. Existing integer APIs and `make guide` remain unchanged.

Status: proposal unsigned and unimplemented; signed population unchanged.
