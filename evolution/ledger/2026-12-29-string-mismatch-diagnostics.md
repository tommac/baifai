# String mismatch diagnostics

## Observation

The ARM target test compares two 33-token expansion strings in both languages. When one token differs, ordinary equality operands force the agent to scan two long, nearly identical strings manually. Assertion labels can identify the case but do not locate the differing token.

## Proposal

When an assertion fails on string equality, report the first differing byte offset and short expected / actual slices around it in addition to the existing complete operands:

```text
first string difference: byte 417
expected: "... __ARM_NEON_FP 0xE ..."
actual:   "... __ARM_NEON_FP 0xe ..."
```

Offsets must count bytes consistently with `str_len` and `str_slice`. Diagnostics must handle empty strings, a prefix of another string, embedded newlines, and UTF-8 without silently treating character positions as byte offsets. This is a diagnostic refinement, not a change to equality semantics.

## Acceptance test

Add guide tests for equal strings, differing first and last bytes, empty versus nonempty strings, prefix length differences, newlines, and multibyte UTF-8. Host and guest output must identify the same byte and slices, preserve existing assertion behavior, and impose no new effects. A 33-token macro expansion differing only in its final token must point directly to that token.

Status: proposal unsigned and unimplemented; signed population unchanged.
