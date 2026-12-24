# A short form of BAIFAI that takes fewer tokens than Python

2026-12-24. Two programs in a new short form take 25% fewer tokens than Python that is written just as tightly. They compile, and they give Python's answer on all 24 calls. **Two programs are too few to claim it for the language**: both shaped the design, and seven more are still to be written.

| Program | Tight Python | Short form | | Calls with Python's answer |
|---|---:|---:|---:|---:|
| life_grid | 715 | 558 | -22% | 13 of 13 |
| warehouse_inventory | 860 | 621 | -28% | 11 of 11 |
| together | 1,575 | 1,179 | **-25%** | 24 of 24 |

Visible `o200k_base` tokens without comments and blank lines. The Python next to each program in [short/](short/) makes the same simplifications. In 6 of the 24 calls Python raises an error, and there the short program has to return a failure.

## How it works

[toolchain/short.bfc](../../toolchain/short.bfc) turns the short form into `!bf2` source, which the guest compiler builds. Compiler and library are BAIFAI only.

- **No types are written.** Each function is made once for each list of argument types that a call gives it. A function that no test reaches is an error.
- **Failures can't be overlooked.** Every function returns a result or a failure: an unmet `need`, a missing key or place, the smallest of nothing, a division by zero, a recursion that is too deep. Callers pass it on without a word in the source.
- **The current element's fields are names**, and list functions take an expression: `sum(done shipped)`, `keep(items on_hand < 5)`, `sort(items -price name)`.
- The strict gate proves the [library](../../toolchain/short_lib.bfc), 152 functions, free of traps. The programs themselves are tested, not proven.

## What was tried

| Round | Against the Python in pairs/ | Against tight Python |
|---|---:|---:|
| 1. Named arguments with types, records, loops, list expressions, values inside text | -18% on three programs | -5% and -6% |
| 2. Also no types in signatures, the fields of the current element in scope, list functions that take an expression, `emit` and `say` | | -28% and -22% |

Round 1 wasn't worth building. Compared only with the Python in pairs/, it would have looked like a success.

## What this doesn't show

- Nobody but the author has read or written the form, and learning it isn't counted yet.
- Tests aren't counted on either side. The short form needs them to know its types.
- [Statements about related data](RESULTS-derived.md) take 64% to 74% less than Python. They should become part of this form.
- Speed wasn't measured.

```
make short-check
target/bench-env/bin/python -B bench/complex/short/count.py
```
