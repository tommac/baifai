# A short form of BAIFAI, counted on paper

2026-12-24. **Nothing here compiles yet.** Two of the programs in [pairs/](pairs/) were written in a possible short form to see whether a compiler for it is worth building. The limit was set first: at least 20% fewer tokens than Python that is written just as tightly.

| Program | Tight Python | Short form | |
|---|---:|---:|---:|
| life_grid | 715 | 558 | -22% |
| warehouse_inventory | 860 | 623 | -28% |
| together | 1,575 | 1,181 | **-25%** |

Visible `o200k_base` tokens without comments and blank lines. The Python next to each program in [short/](short/) makes the same simplifications and gives the same results as before on 13 calls.

## What was tried

| Round | Against the Python in pairs/ | Against tight Python |
|---|---:|---:|
| 1. Named arguments with types, records, loops, list expressions, values inside text | -18% on three programs | -5% and -6% |
| 2. Also no types in signatures, the fields of the current element in scope, list functions that take an expression, `emit` | | -22% and -28% |

Round 1 wasn't worth building. Compared only with the Python in pairs/, it would have looked like a success.

## What this doesn't show

- Both programs shaped the design. The other seven have to show that it holds.
- Nobody but the author has read or written the form, and learning it isn't counted.
- Nothing runs, so mistakes in the two programs may be hidden, and correcting them may cost tokens.
- [Statements about related data](RESULTS-derived.md) take 64% to 74% less than Python. The two results belong in one form.

```
target/bench-env/bin/python -B bench/complex/short/count.py
```
