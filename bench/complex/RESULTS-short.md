# A short form of BAIFAI that takes fewer tokens than Python

2026-12-24. Nine programs in a new short form take **19% fewer tokens than Python that is written just as tightly**. All nine compile, and they give Python's answer on all 133 calls. The target in the ledger is 20%, so it is narrowly missed. Whether another agent can learn, read and write the form at a lower cost than Python has not been tested yet.

| Program | Tight Python | Short form | | Calls with Python's answer |
|---|---:|---:|---:|---:|
| warehouse_inventory | 860 | 621 | -28% | 11 of 11 |
| life_grid | 715 | 558 | -22% | 13 of 13 |
| round_robin | 815 | 648 | -20% | 13 of 13 |
| transit_router | 879 | 703 | -20% | 15 of 15 |
| knight_tour | 765 | 622 | -19% | 15 of 15 |
| classical_ciphers | 647 | 538 | -17% | 15 of 15 |
| boolean_logic | 894 | 750 | -16% | 19 of 19 |
| deterministic_maze | 783 | 668 | -15% | 11 of 11 |
| music_theory | 995 | 864 | -13% | 21 of 21 |
| together | 7,353 | 5,972 | **-19%** | 133 of 133 |

Visible `o200k_base` tokens without comments and blank lines. The tight Python uses the same algorithm and the same shortcuts as the program in [short/](short/), and passes the same 133 calls as the longer Python in [pairs/](pairs/). It is kept outside this repository, which holds no other language except test harnesses. Where Python raises an error, the short program has to return a failure. The first two programs shaped the design. The other seven came later and gain less: 5,778 against 4,793 tokens, -17%.

## How it works

[toolchain/short.bfc](../../toolchain/short.bfc) turns the short form into `!bf2` source, which the guest compiler builds. Compiler and library are BAIFAI only.

- **No types are written.** Each function is made once for each list of argument types that a call gives it. A function that no test reaches is an error.
- **Failures can't be overlooked.** Every function returns a result or a failure: an unmet `need`, a missing key or place, the smallest of nothing, a division by zero, a recursion that is too deep, a loop without an end. The failure names the line and the key. Callers pass it on without a word in the source.
- **The current element's fields are names**, and list functions take an expression: `sum(done shipped)`, `keep(items on_hand < 5)`, `sort(items -price name)`.
- **Trees** are declared with `one Tree = Leaf | Node a b` and taken apart with `match`, which must cover every case.
- The strict gate proves the [library](../../toolchain/short_lib.bfc), 183 functions, free of traps. The programs themselves are tested, not proven.

## What was tried

| Round | Against the Python in pairs/ | Against tight Python |
|---|---:|---:|
| 1. Named arguments with types, records, loops, list expressions, values inside text | -18% on three programs | -5% and -6% |
| 2. Also no types in signatures, the fields of the current element in scope, list functions that take an expression, `emit` and `say` | | -28% and -22% on two programs |
| 3. Also `while`, trees with `match`, default arguments, `pop`, set arithmetic, `tokens`, `product`, slices with a step | -42% on nine programs | **-19%** on nine programs |

Round 1 wasn't worth building. Compared only with the Python in pairs/, it would have looked like a success.

## What this doesn't show

- Nobody but the author has read or written the form, and learning it isn't counted yet.
- The seven later programs led to additions to the form, so they are not a test on unseen tasks.
- Tests aren't counted on either side. The short form needs them to know its types.
- [Statements about related data](RESULTS-derived.md) take 64% to 74% less than Python. They should become part of this form.
- Speed wasn't measured.

```
make short-check
target/bench-env/bin/python -B bench/complex/short/count.py
```
