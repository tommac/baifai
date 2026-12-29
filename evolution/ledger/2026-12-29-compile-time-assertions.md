# Compile-time assertions

## Observation

The predefined macro table contains fixed mathematical relationships, such as the exact-width signed maxima and their target-layout equivalents. BAIFAI can express these checks only inside a `test` declaration. A build that does not run that particular test can therefore accept a constant table that violates an invariant known while compiling it, and every new table needs separate test plumbing before the invariant is enforced.

## Proposal

Add a module-level `static_assert name: expression` declaration whose expression must be a pure, total, closed `B`. The checker evaluates or proves it during every build and rejects a false or unprovable expression with a diagnostic naming the assertion. A successful assertion emits no runtime code and has no effect on tests. For example:

```bfc
static_assert int64_signed_max:
  (== (@pp_signed_max (tup 5 0 "")) 9223372036854775807)
```

Allow the declaration to reference pure functions and other declarations, but reject effects, recursion that cannot be reduced, and expressions whose totality is not established.

## Acceptance test

A true assertion over a pure function succeeds in host and guest builds without adding a test to the module. Changing the expected value makes both builds fail with the assertion name and expected and actual values. An effectful or non-total assertion is rejected explicitly. `make guide` covers all three cases, and `make rebuild` proves that a false assertion cannot leave a usable new module.

Status: proposal unsigned and unimplemented; signed population unchanged.
