# Extend `get_or` to option values

## Observation

While adding byte-safe macro stringizing, two natural `(get_or (bytes_to_str bytes) "")` expressions were rejected because `get_or` accepts lists and maps but not `O<T>`. Each optional text extraction instead needs a two-arm `match`, adding noise to token-processing code and an extra failed compile cycle.

## Proposal

Permit `(get_or option default)` for `O<T>`, returning the contained value for `some` and the default for `none`. Keep the existing list and map forms unchanged, and require the default and contained types to match. This is distinct from the three-operand list form and should be inferred without annotations.

## Acceptance test

`(get_or (some O<I> 7) 0)` returns `7`, and `(get_or (none O<I>) 7)` returns `7`. The same holds for strings. A mismatched default is a type error. The guest compiler proves the function total, and guide examples compile and run under `make guide`.
