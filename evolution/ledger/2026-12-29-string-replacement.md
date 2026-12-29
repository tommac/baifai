# Checked string replacement

## Observation

On the supported target, each `INT_FAST` and `UINT_FAST` definition has the same replacement as its corresponding least-width definition; only `FAST` versus `LEAST` changes in the macro name. Deriving that family would require searching and replacing text, but BAIFAI exposes concatenation and slicing without a replacement operation. The implementation therefore duplicates 44 definitions, and a future target correction must update two large tables without a machine-checked relationship.

## Proposal

Add a total string operation for left-to-right, non-overlapping literal replacement:

```text
str_replace(text pattern replacement)->R<S,S>
```

Return an error for an empty pattern, leave text unchanged when there is no match, and never split UTF-8 characters. For example, replacing `LEAST` with `FAST` in `__INT_LEAST64_MAX__` produces `__INT_FAST64_MAX__`. The result must be independent of host string or byte-address representation.

## Acceptance test

Cover no match, one match, several matches, adjacent matches, non-overlapping occurrences, UTF-8 around matches, and the empty-pattern error. Verify the least-to-fast macro-name transformation for every supported width and signedness, and require host and guest results and diagnostics to agree. `make guide` includes all boundaries and proves that an empty pattern cannot loop.

Status: proposal unsigned and unimplemented; signed population unchanged.
