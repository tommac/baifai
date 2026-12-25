# Say what a value is, not how to work it out

2026-12-24. [Shorter notation alone](RESULTS-own-language.md) leaves BAIFAI a third longer than Python, because the programs still work the way people write them: loops, helper functions and whole states passed from step to step. This test drops that way of working. The same answers come from statements that only say what each value is and which other values it comes from. The machine decides the order, keeps what it has worked out and follows relationships in both directions.

[Dripstone](../../dripstone/README.md) already runs such statements, so nothing here is estimated. **BAIFAI's own source can't do this yet.**

| Program | Python | Statements, shared part once | Statements, shared part repeated |
|---|---:|---:|---:|
| warehouse_inventory | 719 | 140 (-81%) | 156 (-78%) |
| transit_router | 829 | 302 (-64%) | 518 (-38%) |
| round_robin | 876 | 199 (-77%) | 199 (-77%) |
| together | 2,424 | 641 (-74%) | 873 (-64%) |

Visible `o200k_base` tokens of the Python functions that are replaced, without comments and docstrings, against the statements that replace them. "Once" counts a definition that several statements use one time, as a program would. Dripstone repeats it today.

- All 18 answers equal the ones Python returns. So do 110 further inputs: the shortest journey and the one with the fewest rides between all pairs of stops, on a network with loops, and four orders of other sizes.
- The league table takes 118 tokens against 553. The shortest journey takes 89 against 224, without a queue, a visited set or an index.

## What this doesn't show

- **The programs were picked because they are about related data.** The other seven in [pairs/](pairs/) weren't tried. Text, grids and ciphers may gain nothing.
- Parts were left out on both sides: `schedule` (a statement can't make rows from nothing), `receive_stock` (it changes stored data), the reports as formatted text, and `stops`, `validate_teams`, `all_pairings` and `result_key_map`.
- The four checks list what is wrong. Python stops with an error instead.
- Stops, teams and limits stand in the statements as constants. A reusable definition would name them as arguments, for a few more tokens.
- One author wrote the statements and knew the answers. Two of them were wrong at first and were corrected. Learning the statements isn't counted: Dripstone's manual is 2,243 tokens. This isn't a trial with fresh agents.
- Nothing is proven, and speed wasn't measured. The journeys are worked out in rounds, which is more work than Python's queue.

## Run it again

```
make dripstone
target/bench-env/bin/python -B bench/complex/derived.py
```
