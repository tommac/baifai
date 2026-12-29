# Add checked list slicing to BAIFAI

## Observation

Normalizing variadic macro arguments required separate fixed-prefix and joined-suffix helpers. The language guide already shows each agent copying generic `slice` and `insert` implementations. Repeating these small folds adds declarations and proof work without expressing any macro-specific requirement.

## Proposal

Add `(list_slice xs from to)` as a checked built-in returning `O<[T]>`. It returns the elements from `from` up to `to` when `0 <= from <= to <= list_len(xs)`, and `none` otherwise. Also add `(list_take xs count)` and `(list_drop xs count)` as the common checked prefix/suffix cases. Preserve immutable, structural list semantics.

## Acceptance test

For `(list I 10 20 30)`, `list_slice` over `1,3` returns `(some (list I 20 30))`, `list_take` with `2` returns `(some (list I 10 20))`, and `list_drop` with `1` returns `(some (list I 20 30))`. Reversed endpoints, negative positions, and counts beyond the list length return `none`. The guest compiler compiles and proves these cases, and `make guide` exercises them.
