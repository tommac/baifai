# Variadic string concatenation

## Observation

The complete C++ feature-test inventory requires source and expected strings containing 56 macro names and values. Keeping each string on one physical line makes exact edits and mismatch review unnecessarily difficult. The existing `str_concat` operator accepts exactly two arguments, so splitting a long string requires a nested tree of binary operations rather than stating the sequence directly.

## Proposal

Permit `str_concat` to accept two or more operands and concatenate them from left to right:

```text
(str_concat "__cpp_constexpr __cpp_decltype "
            "__cpp_fold_expressions __cpp_lambdas "
            "__cpp_variadic_templates")
```

Two operands retain their current meaning and module representation. Three or more operands lower to the same left-to-right binary concatenations without adding effects or changing limits. This is the string counterpart to the existing variadic logical-connective proposal, not a general implicit string conversion.

## Acceptance test

Add guide coverage for two, three, and many operands, empty strings, embedded newlines, and UTF-8. Compare the resulting module and output with explicit nested binary `str_concat`, require identical host and guest behavior, and verify diagnostics for zero or one operand. Use a split 56-token predefined-macro source string as an end-to-end example.

Status: proposal unsigned and unimplemented; signed population unchanged.
