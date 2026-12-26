# Dripstone's request language against SQL

Do agents get more tasks right, for fewer tokens, with [Dripstone](../../dripstone/README.md) or with SQL on SQLite 3.51.0? This was run on 2026-12-23. The [rules](RULES.md), [prompts](prompts/), [tasks](tasks.json) and [answer key](key.json) were fixed before any agent ran. Speed was not measured.

Harder questions, with joins and recursion in one statement, were tested later: [relationship questions](joins/README.md). This page is about single requests. The first sections are about the first version; [three later runs](#four-runs) repeat it with later versions, and [20 new tasks](#tasks-nobody-had-seen) follow.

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

## Four runs

The same 40 tasks were run four times with the same models, prompts, data and grader. Between the runs Dripstone and its manual changed. The manual is in every prompt.

| Dripstone, 3 sets of 5 sessions of 30 tasks | First, 23 December | Second, 25 December | Third, 26 December | Fourth, 26 December |
|---|---:|---:|---:|---:|
| Manual, `o200k_base` tokens | 634 | 2,243 | 608, and 1,735 on request | 630, and 1,735 on request |
| claude-haiku-5-5, tasks right | 427 of 450 | 379 of 450 | 400 of 450 | **407 of 450** |
| claude-sonnet-5-6, tasks right | 443 of 450 | 438 of 450 | 450 of 450 | **449 of 450** |
| Wrong writes that damaged data | 9 | 19 | 3 | 3 |
| claude-haiku-5-5, provider tokens per session | 6,676 | 9,481 | 7,220 | 6,446 |
| claude-sonnet-5-6, provider tokens per session | 5,155 | 7,893 | 5,125 | 5,137 |
| Relational tasks right, both models | 40 of 40 | 38 of 40 | 40 of 40 | **39 of 40** |
| claude-haiku-5-5, provider tokens per 10 relational tasks | 82,657 | 171,413 | 158,752 | 109,050 |
| claude-sonnet-5-6, provider tokens per 10 relational tasks | 69,355 | 163,369 | 130,574 | 120,982 |

SQL had 883 of 900 in the first run and 887 of 900 in the second, with 40 of 40 relational tasks and no damaging write in both. Its prompt did not change, so it was not run on these tasks again.

**The third and the fourth run each missed targets.** The targets were fixed before the third run and kept for the fourth: at least the first run's scores (427, 443 and 40 of 40), for fewer provider tokens than the second. The third run missed Haiku's. The fourth missed Haiku's and, by one task, the relational one. Each run counts as it came out.

### Haiku without thinking

Nearly all of the gap is in sessions where the provider reports no thinking tokens. Why some sessions skip thinking is unknown.

| claude-haiku-5-5, Dripstone | First | Second | Third | Fourth |
|---|---:|---:|---:|---:|
| Sessions that thought, tasks right | 387 of 390 | 272 of 300 | 378 of 390 | 386 of 390 |
| Sessions that did not, right of 30 each | 22, 18 | 25, 24, 24, 19, 15 | 22, 0 | 20, 1 |

On these tasks 1 of 30 Haiku sessions with SQL did not think, and 11 of 60 with Dripstone. In the third and the fourth run one of them ended its turn after the first of its 30 tasks. The raw replies are kept: the model stopped by itself, after 16 and 114 tokens. All damaging writes of the fourth run, and of the third and first, come from sessions without thinking.

### The third run: what the short manual did

What the second run had found, and what the next two show:

| Misses with Dripstone, both models | Second | Third | Fourth | Repair |
|---|---:|---:|---:|---|
| B06, an earlier version | 15 | 1 | 2 | the manual says what `at 7` does |
| A16, options behind the words of `find` | 12 | 1 | 2 | refused, with the right form |
| A02, a name where the data has a bare ID | 12 | 2 | 2 | names in fields are explained only in `help relations` |
| A19, a link looked for as a field | 11 | 2 | 2 | the reply names the `walk` that finds it |
| A13, `sort -count` and `n=count()` in the wrong place | 7 | 3 | 2 | refused, with the right form |
| B03, arithmetic in `set` | 5 | 2 | 4 | refused, with the right form |

One miss in each row of the third and the fourth run is the session that stopped after one task. None of the four B03 misses in the fourth run is arithmetic any more.

Haiku's 50 misses in the third run: 30 in the session that stopped, 13 from the new manual, 7 others in a session without thinking. The manual said to send `help relations` before a question that "computes", so Haiku sent it before a plain `count by status`, and the reply held the manual as well.

### The fourth run: one sentence corrected

Only that sentence changed. It now says that counts, sums, averages, groups and chains of links need nothing more, and that `help relations` is for questions that follow names from document to document, rank within groups or recurse. [Its rules](RULES-4.md) were fixed before it ran.

- **The fault is gone.** No one-request answer asks for `help relations` (16 did before). In the relational tasks 11 of 40 sessions asked for it, not 19, and tokens fell by 31% for Haiku and 7% for Sonnet.
- **Haiku's 43 misses:** 29 in the session that stopped, 10 in the other session without thinking, with all 3 damaging writes, and 4 others.
- **3 of those 4 put a first line where none belongs:** `at 1` for "only if still at version 1", twice, and `on BRANCH`, copied from the manual. Each was refused and wrote nothing. The first and the second run have one such miss each. The line "First lines may be: on BRANCH, at 7 ..." invites this and is not repaired.
- **Sonnet's 2 misses:** in A03 it also showed the credit records, and in C05 it had the right data in the reply and answered with an empty list.

## Tasks nobody had seen

20 more one-request tasks on the same data (U01 to U20 in [tasks.json](tasks.json)), run once with both databases, 5 sessions per model. An agent wrote them and their key that knew the data and the texts of the 40 tasks, but not the manual or any result. They were read only after the program and its manual were frozen. They are not part of any number above.

| 5 sessions of 20 tasks each | Tasks right | Of the 18 both can do | Damaging writes | Request tokens per session | Provider tokens per session | List price per session |
|---|---:|---:|---:|---:|---:|---:|
| claude-haiku-5-5, Dripstone | 90 of 100 | 90 of 90 | 0 | 352 | 8,577 | $0.0031 |
| claude-haiku-5-5, SQL | 96 of 100 | 86 of 90 | 2 | 894 | 12,893 | $0.0054 |
| claude-sonnet-5-6, Dripstone | 85 of 100 | 85 of 90 | 0 | 380 | 5,729 | $0.0336 |
| claude-sonnet-5-6, SQL | 100 of 100 | 90 of 90 | 0 | 790 | 6,675 | $0.0446 |

**SQL got more right, 196 of 200 against 175.** All of Dripstone's 25 misses are three tasks, missed in every session of a model:

- **U08, which tickets block ticket 10, with their titles (10).** `walk` gives names and no fields, so one request cannot do it.
- **U19, two earlier versions, the older first (10).** `hist` lists the newest first, and only so.
- **U07, articles that contain both words (5, all Sonnet).** `find` returns documents with any of the words, and the manual does not say so. Two sessions used `scan` with `~` in four statements and got the right article twice.

On the other 17 tasks all 170 answers were right. U03 and U05 ask for two figures, and one statement can give both (`count avg priority`). The manual does not say that either: 14 of 20 answers sent two statements. Those are counted as right, as fixed before the run. Without them Dripstone has 161.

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

This needs `make rebuild` to have run once, and an `sqlite3` with FTS5 (`SQLITE=/path/to/sqlite3` picks one; only 3.51.0 on macOS was tried). No model is called. [grade.bfc](grade.bfc), written in BAIFAI, runs every saved request again on a fresh copy of the starting data and compares the reply and the data with the [answer key](key.json). It fails when a verdict disagrees with the record. It takes about a minute. It does this for all four runs.

- It first grades [261 requests with a known verdict](known.json), 134 of them wrong on purpose. Each has to match in full.
- On the Dripstone build the agents used, it gives the recorded verdict for all 1,880 answers, damage included. The recorded verdicts come from a separate grader, written in Python before the agents ran.
- On the current build every answer is still right or wrong as recorded. The five misplaced guards are now refused, so they are listed as wrong without damage.
- 17 bugs were planted in the grader. The known answers caught 12 at first. Cases were added, and all 17 are caught now.
- The [second](results-2.json), [third](results-3.json) and [fourth](results-4.json) run hold 1,880, 940 and 1,340 answers, the unseen tasks included. The grader gives the recorded verdict for all of them. Some wrong requests of the second run are refused now, so they no longer damage data.
- Token counts and prices are not computed again.

## Files

- [results.json](results.json) holds all 140 sessions: every request as written, its verdict, the token counts and the list price. A missed task also has the reason and the start of the reply. Failed and skipped tasks are included. No session failed to run. The total is 1,057,386 provider tokens and $1.61 at list price, without 4 short wiring checks.
- [results-2.json](results-2.json), [results-3.json](results-3.json) and [results-4.json](results-4.json) hold the later runs in the same form: 140 sessions, 1,481,982 provider tokens and $1.72; 70 sessions with Dripstone only, 763,826 tokens and $0.80; and again 70, 633,804 tokens and $0.75, with 20 sessions of the unseen tasks, 169,369 tokens and $0.43. No session failed to run.
- [RULES-4.md](RULES-4.md) holds the rules of the fourth run.
- [key.json](key.json) holds the starting data, two later updates, the change another writer made first in the guarded tasks, and the expected rows and changes for each task. In `changes`, null means the record is gone.
- [schema.sql](schema.sql) is the SQLite schema with its triggers. The prompt shows the tables without the triggers.
- [feedback.json](feedback.json) holds the change to BAIFAI that writing the grader suggests.
- The Dripstone binary the agents' requests ran on had SHA-256 `3fc2ca24e2d7ad12e023c882f681dc0173261b0b661e46d4f3a1e3207675cc61`, in the third run `b4f23118d1fcc41ab8b512b98456bd55dc43bf6a4bc9ab823b3de7ebd30c7616`, in the fourth `5db15f5aba3b80cf321d0471c43c062412e30d32aae63cb922fc9c05b7aa5852`.
- The provider records are kept outside this repository. `evidence_sha256` is the digest of each session's record. After the freeze the first grader gained one extra count, `right_rows_among_others`. As it was before, it gives the same verdict for all 1,798 one-request answers.
