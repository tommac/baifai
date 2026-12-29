# Indexed byte filtering

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

Logical C line splicing removes a two- or three-byte subsequence while retaining every other source byte. BAIFAI's `filter` accepts only the element, cannot inspect its source position, and turns `Bytes` into a list. The implementation therefore needs a `foldi` state containing an output `[I]` and a skip count, followed by `u8_list_to_bytes` and `bytes_to_str`, for what is semantically a position-dependent byte subsequence. The same pattern recurs for source normalization, escaped text, and binary-format filtering.

## Proposal

Add `(bytes_filteri input @predicate extra ...)` as a total byte-combinator. The predicate receives the zero-based byte position first, the byte second, and any extra arguments after those; it returns `B`. The result is `Bytes` containing exactly the input bytes for which the predicate returns true, in their original order. Unlike a stateful fold, the predicate can inspect the immutable input through an extra argument when membership depends on neighboring bytes. Empty input, an all-false predicate, invalid computed indexes inside the predicate, and UTF-8 boundaries retain the ordinary checked semantics; the combinator itself neither interprets UTF-8 nor mutates its input.

## Acceptance test

A guide module uses `bytes_filteri` to remove backslash-LF, backslash-CR, and backslash-CRLF sequences and proves equality with explicit expected byte strings, including adjacent splices, a lone backslash, an empty input, and non-ASCII UTF-8 bytes that must remain unchanged. Verify that predicate arguments are the original position and byte, not positions in the output. Compile and run identical tests with host and guest compilers; `make guide` covers the examples and rejection of a predicate with the wrong signature or effect set.
