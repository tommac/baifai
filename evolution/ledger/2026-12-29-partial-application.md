# Typed partial application

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

The predefined macro table repeatedly calls `pp_signed_limit_macro` with the same target type and suffix while changing only the macro name. The signed-minimum family could be extracted into a helper, but doing that for every fixed argument suffix adds one-name wrapper functions. BAIFAI can pass a module function to a combinator, but cannot bind some immutable arguments and pass the remaining function directly.

## Proposal

Add typed partial application with a `bind` form and positional placeholders. For example, `(bind @pp_signed_limit_macro ?0 (tup 1 0 "") "")` would be a function value accepting one `S` and returning `PMacro`; `(call bound "name")` would invoke it. Placeholders must cover every unbound argument exactly once and in a declared order. Captured values are immutable and evaluated once. The bound value retains the callee's effects, precondition, measure obligations, and result postcondition; the checker must reject partially bound calls whose supplied arguments violate the original precondition. No variadic or dynamically typed application is implied.

## Acceptance test

A guide module binds the last two arguments of a three-argument pure function, calls the result through `call`, and passes it to `map`; results and generated code agree with direct calls and capture evaluation occurs once. Add effectful and precondition-bearing cases, plus rejection of duplicate, missing, ill-typed, and reordered placeholders. Host and guest compilers must accept identical modules and produce identical diagnostics. Existing `@name` combinator references and `call @name` behavior must remain unchanged, with `make guide` covering both forms.
