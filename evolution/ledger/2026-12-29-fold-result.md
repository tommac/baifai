# Short-circuiting result folds

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

Applying ordered command-line macro definitions and undefinitions requires a recursive loop whose only control flow is: stop with the first error, otherwise pass the state to the next step. Ordinary `fold` cannot stop early, and carrying a result through its accumulator still invokes the step after failure unless every step adds an explicit guard. This produces repetitive error-propagation boilerplate for a common ordered-state pattern.

## Proposal

Add a short-circuiting combinator with the conceptual contract:

```text
fold_result xs init @step extra...
```

For each element from left to right, call `step(accumulator, element, extra...)`. Its result is `R<E,A>`. Return the first `Err` unchanged without evaluating later steps; return the last `Ok` state, or `Ok init` for an empty list. The step may have only effects declared by the caller, and the compiler must include those effects in its effect check. Unlike a hand-written recursive loop, no explicit measure or nested error match is required.

## Acceptance test

Use a log-backed step whose even elements succeed and whose chosen element fails. Prove and test that an empty input returns the initial state, successful inputs preserve left-to-right state updates, and a failure returns its exact error without evaluating or mutating later elements. Cover a failure at the first and last positions, an empty replacement after earlier successful operations, and effect checking for a fallible I/O step. Host and guest compilers must agree, and `build-total` must prove the combinator and its callers without a hand-written termination measure.
