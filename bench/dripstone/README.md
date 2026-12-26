# Dripstone's request language against SQL

Do agents get more tasks right, for fewer tokens, with [Dripstone](../../dripstone/README.md) or with SQL on SQLite 3.51.0? This was run on 2026-12-23. The [rules](RULES.md), [prompts](prompts/), [tasks](tasks.json) and [answer key](key.json) were fixed before any agent ran. Speed was not measured.

Harder questions, with joins and recursion in one statement, were tested later: [relationship questions](joins/README.md). This page is about single requests. The first sections are about the first version; [two later runs](#three-manuals) repeat the comparison.

## Result

SQL was slightly more accurate. Dripstone needed far fewer tokens for single requests. On relational tasks both got everything right.

| First attempts, 5 sessions of 30 tasks each | Tasks right | Request tokens per session | Provider tokens per session, in + out | List price per session |
|---|---:|---:|---:|---:|
| claude-haiku-5-5, Dripstone | 142 of 150 | 407 | 6,485 | $0.0022 |
| claude-haiku-5-5, SQL | 149 of 150 | 947 | 12,301 | $0.0051 |
| claude-sonnet-5-6, Dripstone | 148 of 150 | 395 | 5,123 | $0.0304 |
| claude-sonnet-5-6, SQL | 147 of 150 | 972 | 6,985 | $0.0482 |

Request tokens are `o200k_base` counts of the requests as written. Provider tokens include the prompt and thinking.

| By group, both models | Dripstone | SQL |
|---|---:|---:|
| A, ordinary reads and writes | 196 of 200 | 196 of 200 |
| B, safety: version guards, retries, history | 94 of 100 | 100 of 100 |
| C, relational, with a tool and any number of calls | 40 of 40 | 40 of 40 |

| Relational tasks, 2 repeats of 10 | Calls per repeat | Request tokens | Provider tokens |
|---|---:|---:|---:|
| claude-haiku-5-5, Dripstone | 23.5 | 258 | 82,657 |
| claude-haiku-5-5, SQL | 18.5 | 759 | 76,888 |
| claude-sonnet-5-6, Dripstone | 18.0 | 377 | 69,355 |
| claude-sonnet-5-6, SQL | 14.0 | 706 | 65,100 |

## Runs added after seeing the results

Two more sets of 5 sessions per model and database used new task orders and the same tasks, prompts and rules. `repeat` was meant to switch thinking off, but the models ignored the setting, so it is an ordinary repeat. `low effort` asked for low effort.

| All three runs, 900 tasks per database | Dripstone | SQL |
|---|---:|---:|
| Tasks right | 870 (96.7%) | 883 (98.1%) |
| Without A03, whose wording was ambiguous | 843 of 870 (96.9%) | 866 of 870 (99.5%) |
| The same, only sessions where the model thought | 805 of 812 (99.1%) | 866 of 870 (99.5%) |
| Wrong writes that damaged data | 9 | 0 |

## Why tasks were missed

- **Two sessions without thinking.** In 2 of 15 Haiku sessions with Dripstone the provider reports no thinking tokens. They scored 22 and 18 of 30. They hold 20 of Dripstone's 30 misses and all 9 damaging writes. No SQL session skipped thinking, so this does not show how SQL would do without it.
- **A guard in the wrong place, 5 of the 9 damaging writes.** `set ticket/5 status=waiting@1` stores the text `waiting@1` and drops the guard, with no error. Dripstone refuses this since 23 December 2026; these results are from before that.
- **`show` after `find`, 1 miss.** `find webhook in article/ limit 5 show title` treats `show title` as search words, ignores the limit and returns ten matches.
- **A text block inside a field, 2 misses.** `body=<<END` is refused. Nothing was written.
- **Version 1 of a record, 5 Sonnet misses.** `hist ticket/4` was sent where `at 1` was asked for. The right version was in the reply among others.
- **A03, 13 SQL and 3 Dripstone misses.** "Show everything stored about customers acme and zen" also fits their credit and tickets, which the key counts as wrong. That is a fault in the task, and it costs SQL more.
- **SQL's other 4 misses.** Two skipped tasks, one wrong alias in a full-text query and one search limited to the body.

In all 16 relational sessions where Dripstone agents had to read and then write (C06, C07, C08, C10), they guarded the write with the version, unasked.

## Three manuals

The same 40 tasks were run three times with the same models, prompts, data and grader. Between the runs Dripstone and its manual changed. The manual is in every prompt.

| Dripstone, 3 sets of 5 sessions of 30 tasks | First, 23 December | Second, 25 December | Third, 26 December |
|---|---:|---:|---:|
| Manual, `o200k_base` tokens | 634 | 2,243 | 608, and 1,735 on request |
| claude-haiku-5-5, tasks right | 427 of 450 | 379 of 450 | **400 of 450** |
| claude-sonnet-5-6, tasks right | 443 of 450 | 438 of 450 | **450 of 450** |
| Wrong writes that damaged data | 9 | 19 | 3 |
| claude-haiku-5-5, provider tokens per session | 6,676 | 9,481 | 7,220 |
| claude-sonnet-5-6, provider tokens per session | 5,155 | 7,893 | 5,125 |
| Relational tasks right, both models | 40 of 40 | 38 of 40 | 40 of 40 |
| claude-haiku-5-5, provider tokens per 10 relational tasks | 82,657 | 171,413 | 158,752 |
| claude-sonnet-5-6, provider tokens per 10 relational tasks | 69,355 | 163,369 | 130,574 |

SQL had 883 of 900 in the first run and 887 of 900 in the second, with 40 of 40 relational tasks and no damaging write in both. Its prompt did not change, so it was not run a third time.

**The third run missed one of its targets.** They were fixed before it ran: at least the first run's scores, for fewer provider tokens than the second. Sonnet, the relational tasks and all token counts met them. Haiku needed 427 and got 400. The rules allowed one run and no change to the manual afterwards, so the miss stands.

Haiku's 50 misses are in 4 of its 15 sessions; the other 11 got everything right:

- **30 in one session without an answer.** It wrote `### A20`, `scan ticket/ ...` and stopped after 16 tokens, without thinking. The cause is unknown.
- **12 in two sessions, from the new manual.** It says to send `help relations` before a question that "computes". They sent it before a plain `count by status`, so the reply held the manual as well. All 12 are right without that line. This is a fault in the manual, and it is still there.
- **8 in one session without thinking,** with all 3 damaging writes: `customer/nova` where the data has `nova`, a `put` without the guard asked for, and `balance=...` stored as text. One of the 8 is again only the `help relations` line.

What the second run had found, and what the third shows:

| Misses with Dripstone, both models | Second run | Third run | Repair |
|---|---:|---:|---|
| B06, an earlier version | 15 | 1 | the manual says what `at 7` does |
| A16, options behind the words of `find` | 12 | 1 | refused, with the right form |
| A02, a name where the data has a bare ID | 12 | 2 | names in fields are explained only in `help relations` |
| A19, a link looked for as a field | 11 | 2 | the reply names the `walk` that finds it |
| A13, `sort -count` and `n=count()` in the wrong place | 7 | 3 | refused, with the right form |
| B03, arithmetic in `set` | 5 | 2 | refused, with the right form |

The session without an answer has one miss in each row of the third run. The other two in A13 are the `help relations` line.

- The relational rounds still take about twice the tokens of the first run. In 19 of 40 the agent asked for `help relations`, and each further call sends that text again.
- Sonnet's list price for 10 relational tasks rose from $0.115 to $0.155 although it used fewer tokens, because fewer of them came from the provider's cache.
- The author of the repairs had read the tasks and the misses of the second run. The third run shows whether the repairs work, not how agents do on tasks nobody has seen.

## Limits

- Two models from one family, one set of 30 + 10 tasks and 12 tickets of data. Misses cluster in sessions, so the task counts are not independent. The gap of 2 points in the planned run is too small to rank the two on accuracy.
- The tasks were easy for SQL. It got everything in the planned run apart from A03. Harder tasks could separate the two more.
- With 12 tickets, reading everything costs little. On relational tasks with real amounts of data Dripstone would have to send much more to the agent. This was not tested.
- The SQLite schema came with version columns, history triggers, a full-text index and a retry-key table already built. Dripstone has these built in. That work was not charged to SQLite.
- The database part of the prompt was 634 `o200k_base` tokens for Dripstone and 433 for SQL. The provider counted both full prompts about the same.
- Branches, vectors, waiting and authors were not tested.

## Grade it again

```sh
make dripstone-grade
```

This needs `make rebuild` to have run once, and an `sqlite3` with FTS5 (`SQLITE=/path/to/sqlite3` picks one; only 3.51.0 on macOS was tried). No model is called. [grade.bfc](grade.bfc), written in BAIFAI, runs every saved request again on a fresh copy of the starting data and compares the reply and the data with the [answer key](key.json). It fails when a verdict disagrees with the record. It takes about a minute. It does this for all three runs.

- It first grades [173 requests with a known verdict](known.json), 88 of them wrong on purpose. Each has to match in full.
- On the Dripstone build the agents used, it gives the recorded verdict for all 1,880 answers, damage included. The recorded verdicts come from a separate grader, written in Python before the agents ran.
- On the current build every answer is still right or wrong as recorded. The five misplaced guards are now refused, so they are listed as wrong without damage.
- 17 bugs were planted in the grader. The known answers caught 12 at first. Cases were added, and all 17 are caught now.
- The [second](results-2.json) and [third](results-3.json) run hold 1,880 and 940 answers. The grader gives the recorded verdict for all of them. Some wrong requests of the second run are refused now, so they no longer damage data.
- Token counts and prices are not computed again.

## Files

- [results.json](results.json) holds all 140 sessions: every request as written, its verdict, the token counts and the list price. A missed task also has the reason and the start of the reply. Failed and skipped tasks are included. No session failed to run. The total is 1,057,386 provider tokens and $1.61 at list price, without 4 short wiring checks.
- [results-2.json](results-2.json) and [results-3.json](results-3.json) hold the later runs in the same form: 140 sessions, 1,481,982 provider tokens and $1.72, and 70 sessions with Dripstone only, 763,826 tokens and $0.80.
- [key.json](key.json) holds the starting data, two later updates, the change another writer made first in the guarded tasks, and the expected rows and changes for each task. In `changes`, null means the record is gone.
- [schema.sql](schema.sql) is the SQLite schema with its triggers. The prompt shows the tables without the triggers.
- [feedback.json](feedback.json) holds the change to BAIFAI that writing the grader suggests.
- The Dripstone binary the agents' requests ran on had SHA-256 `3fc2ca24e2d7ad12e023c882f681dc0173261b0b661e46d4f3a1e3207675cc61`, in the third run `b4f23118d1fcc41ab8b512b98456bd55dc43bf6a4bc9ab823b3de7ebd30c7616`.
- The provider records are kept outside this repository. `evidence_sha256` is the digest of each session's record. After the freeze the first grader gained one extra count, `right_rows_among_others`. As it was before, it gives the same verdict for all 1,798 one-request answers.
