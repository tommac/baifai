# Tuple patterns in `let`

## Observation

Carrying lexer position, accumulated tokens, and per-token flags through macro substitution required nested tuples such as `(* I [PSToken])` and `(* S B B)`. Positional projections and repeated parentheses caused an extra edit/compile cycle. A destructuring binding would let the checker carry the same types with fewer positional references and delimiters, reducing agent editing errors without changing evaluation order.

## Proposal

Extend `let` with exact-arity tuple patterns. For example, `(let (((before pieces) state) ((text marker leading) token)) body)` binds `before` to `.0` of `state`, `pieces` to `.1`, and the three token fields likewise. Keep ordinary bindings unchanged. Reject arity mismatches, duplicate names, non-tuple values, and patterns nested more than one tuple level until their semantics are separately specified.

## Acceptance test

Compile and run a guide program that binds `(tup 7 "x")` with `((n text) pair)` and returns `n`; a second test destructures a three-field token tuple. The guest compiler rejects a two-name pattern for a three-field tuple and a duplicate binding. Existing `let` programs and `make guide` remain unchanged.
