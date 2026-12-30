# Successful early return for dispatch guards

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

Adding a null-directive guard required wrapping the existing forty-line directive dispatcher in another `if` and changing its closing-parenthesis run. The new case returns a successful result immediately, while every existing case belongs to the fallthrough. `?` already expresses that control flow for errors, but not for successful results.

## Proposal

Add a checked `(return_if condition value)` form usable as a non-final `do` expression. If the condition is true, it returns `value` from the enclosing function; otherwise evaluation continues. Require the value to match the function result type and reject uses outside `do` or in loops whose termination proof would be bypassed without an updated measure.

## Acceptance test

Implement the null-directive guard with `return_if` and require byte-identical preprocessed output for empty directives, comments, skipped conditionals, and every existing directive. Test both condition outcomes in host and guest execution, verify termination proofs for callers, reject a mismatched result type, and update `docs/GUIDE.md` with the control-flow and proof rules.

## Compiler implementation evidence

Null directives now return through an ordinary nested branch; `return_if` is only a proposal. Coverage includes source before and after bare `#`, block and line comments, a null directive in a skipped conditional branch, and physical `__LINE__` accounting.

Guest self-build with cross-checking passed; the module remains tested rather than formally proven (`total_proven:false`). Native compiler SHA-256: `38b4cad892ed72a28dd2389d1d83fa9cdc6b86751574ee0b600ebfd6a1cb970f`. Validation passed 90 BAIFAI unit tests, 97 differential programs, 36 differential rejections, and 37 driver cases. The unchanged reviewed comparison reported 64 of 64 agreements and zero faults.
