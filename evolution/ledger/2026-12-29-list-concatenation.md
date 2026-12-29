# Checked list concatenation

## Observation

Predefined macro construction now has common, C-only, and C++-only groups. Adding more than one mode-specific entry requires nested `list_push` calls or another local fold. The driver already carries a separate `driver_files_append` fold for the same generic operation. Reimplementing list concatenation costs declarations, tokens, and proof obligations without expressing any compiler-specific rule.

## Proposal

Add `list_concat([T] [T])->[T]` with structural, immutable list semantics. It returns every element of the first list followed by every element of the second, preserving order and leaving both inputs reusable. Implement it as a checked standard operation available to host and guest programs, with allocation proportional to the result rather than repeated whole-list copying.

## Acceptance test

Concatenating empty, singleton, and multi-element lists produces the expected order, including `list_concat (list I 1 2) (list I 3 4) == (list I 1 2 3 4)`. Both input lists remain unchanged and can share structure. A 10,000-element case executes within the ordinary build limit, host and guest produce identical output, and `make guide` covers the operation and its type errors.

Status: proposal unsigned and unimplemented; signed population unchanged.
