# Variadic logical connectives

## Observation

Recognizing a canonical include guard requires checking token kinds, directive positions, line boundaries, the final `#endif`, alternate branches, and macro state in one predicate. Binary `&` and `|` forced a deeply nested expression; two structurally balanced edits still placed a success branch inside an error call or left a `let` without a body. These failures cost complete build cycles even though every individual condition was simple.

## Proposal

Allow `&` and `|` to accept one or more operands, lowering them to the existing binary operations while preserving left-to-right short-circuit evaluation. For example, `(& a b c d)` means `(& a (& b (& c d)))`. Keep zero operands rejected unless identity values are separately specified. Apply the same rule to both operators without changing precedence, operand types, or evaluation of individual operands.

## Acceptance test

A guide program evaluates a ten-condition guard predicate through variadic `&`, verifies left-to-right short-circuiting with instrumented operands, and matches the nested binary result for every Boolean input combination selected by the test. Variadic `|` likewise stops at the first true operand. Existing binary programs and `make guide` retain their results, and the include-guard predicate can be written as a flat conjunction.

Status: proposal unsigned and unimplemented; signed population unchanged.
