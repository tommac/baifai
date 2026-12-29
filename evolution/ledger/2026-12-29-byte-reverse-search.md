# Reverse byte search

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

Matching Clang's command-line macro rules requires finding the last non-whitespace byte of a bounded replacement body and testing whether it is a backslash. BAIFAI has forward recursion and combinators, but no reverse search over `Bytes`; this makes a small suffix query require a recursive helper with an explicit lower bound and measure. Similar suffix checks occur in output-extension selection, path processing, and source normalization.

## Proposal

Add `(bytes_rfind_from input start end @predicate extra ...)` returning `O<I>`. It searches the half-open byte interval `[start,end)` from `end - 1` down to `start`, returning the greatest position whose byte satisfies the predicate, or `none`. The predicate receives the byte first and any extra arguments afterward. Require `0 <= start <= end <= bytes_len(input)` as a checked precondition; an empty interval returns `none`. Add `(bytes_rfind input @predicate extra ...)` for the whole input. Neither operation interprets UTF-8 or mutates the input.

## Acceptance test

Guide tests cover empty and singleton inputs, no match, matches at either boundary, duplicate matches choosing the greatest position, restricted subranges, and predicates using an extra argument. Use the combinator to locate the last non-whitespace byte and verify space, tab, vertical-tab, form-feed, CR, and LF cases. Invalid ranges trap with the ordinary checked-index diagnostic, and effectful predicates are rejected. Host and guest compilers must produce identical modules, proofs, and test results; `make guide` includes the examples.
