# Effectful indexed search with early exit

Status: proposal unsigned and unimplemented; signed population unchanged.

## Observation

`#include_next` needs the first readable header candidate at or after a saved ordered-search index, and the result must include the candidate's origin metadata. `dep_find_from` therefore remains a hand-written effectful recursion with an explicit decreasing measure, bounds precondition, default candidate, and recursive error-prone index arithmetic. Ordinary `fold` cannot stop at the first readable file, and a pure `find` cannot perform `fs.read`. The same pattern occurs wherever ordered external candidates are probed.

## Proposal

Add an effect-capable indexed search combinator with the conceptual contract:

```text
find_map_from xs start @step extra...
```

Require `0 <= start <= list_len(xs)`. For each position from `start` upward, call `step(index, element, extra...)`; its result is `O<T>`. Return the first `some value` immediately without evaluating later elements, and return `none` after the end. Permit the step's declared effects and include them in the caller's effect check. The combinator itself needs no user-written recursion measure because its remaining work is `list_len(xs) - position`. Existing `fold`, `map`, and pure search behavior remain unchanged.

## Acceptance test

Search a list of header candidates whose step performs mocked `fs.read` and returns path, system classification, and resume index for readable entries. Prove and test a hit at the start, a hit after missing entries, an empty suffix, and an empty input. Record later step invocations and prove that none occur after the first hit. Cover the lower and upper start bounds, invalid positions, effect discharge with mocks, host/guest agreement, and `build-total` termination of the combinator and its callers without a hand-written measure.
