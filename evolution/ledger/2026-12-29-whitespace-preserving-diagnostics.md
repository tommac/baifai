# Whitespace-preserving diagnostics

## Observation

The pinned `__clang_version__` replacement is a quoted string with a trailing space. Exact-token tests can preserve it, but a mismatch diagnostic that prints ordinary text makes trailing spaces, tabs, and other whitespace differences unnecessarily easy to overlook.

## Proposal

Render string operands in assertion and test-failure diagnostics with an escaped, quoted representation that makes leading and trailing whitespace explicit:

```text
expected: "23.1.8\u0020"
actual:   "23.1.8"
```

At minimum, escape every trailing space and tab, all control characters, quotes, and backslashes. Interior ordinary spaces may remain literal. The representation must be unambiguous for UTF-8 and must not change the stored string, equality semantics, or successful-test output.

## Acceptance test

Add guide cases for trailing spaces, trailing tabs, leading whitespace, embedded newlines, quotes, backslashes, empty strings, and multibyte UTF-8. Host and guest diagnostics must be byte-for-byte identical and distinguish `"23.1.8 "` from `"23.1.8"`. Existing non-string diagnostics remain unchanged.

Status: proposal unsigned and unimplemented; signed population unchanged.
