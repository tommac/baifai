# Tuple destructuring in let bindings

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

The macOS deployment rule stores a parsed version as `DVersion`, a three-element tuple, then reads `.0` and `.1` to express the 10.5 stack-protector boundary. Related encoding and test code also projects the same fields positionally. Repeating numeric projections makes a transposed major/minor test easy to write and gives no declaration-site names for the three values. A helper or record conversion would add more machinery than this local binding needs.

## Proposal

Permit a flat tuple pattern as the binder in a `let` binding. For example, `(let (((major minor micro) version)) body)` evaluates `version` exactly once and binds its three components as immutable names. The pattern arity must equal the tuple arity; non-tuple values, nested patterns, duplicate names, and unused bindings follow the ordinary type and diagnostic rules. Existing name binders retain their meaning, evaluation order remains left to right, and later bindings may use earlier destructured names. The form is only local destructuring, not a new equality or assignment operator.

## Acceptance test

A guide module destructures a three-element version tuple and computes both the legacy and modern deployment encodings and the 10.5 boundary without positional projections. Cover evaluation exactly once, use in a later binding, wrong arity, non-tuple input, duplicate names, generic tuples, and interaction with effects. Host and guest compilers must produce identical modules and diagnostics, and `make guide` must pass. Existing `let` syntax and match patterns must remain unchanged.
