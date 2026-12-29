# Declarative test-case matrices

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

The default-driver predefined-macro test repeats the same assertions for C and C++ built-in macro lists, changing only the input list. Other predefined-macro families use the same pattern. Duplicating the body allows the two language paths to drift apart and inflates edits without adding a distinct semantic case. A helper can hold the assertion expression, but a test still needs a separate call for each fixture and each result is reported only under the enclosing test.

## Proposal

Add declarative test-case matrices that run one test body for each explicitly listed fixture. A possible compact form is `test name for case in (list T a b): body`, where `case` is an immutable local binding and each element produces an independently named test result such as `name[0]` and `name[1]`. The fixture list must be finite and statically evaluable; duplicate explicit case labels, if supported, are diagnostics. Existing zero-argument tests retain their behavior. Each case must preserve the declared effects, resource limits, assertions, and proof obligations, and selecting one test must be able to select an individual case.

## Acceptance test

A guide module defines a two-case matrix over different lists and independently checks both results, including a failure that identifies only the failing case. Cover empty, singleton, and computed-but-static fixture lists; duplicate cases; effect permissions; proof failures; resource failures; and host/guest diagnostic equality. Convert the default-driver predefined-macro test to one matrix and require the same C and C++ assertions to execute independently without a handwritten wrapper test for either language. `make guide` and the Clang compatibility suite must pass, with existing tests unchanged in count and behavior.
