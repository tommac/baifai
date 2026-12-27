# Relationship questions: Dripstone against SQL

Can an agent answer questions that join, rank and recurse over related data in one statement, and does [Dripstone](../../../dripstone/README.md) need less text for it than SQL? Run on 2026-12-24 against SQLite 3.55.0.

Every question, its answer and every first attempt is here, wrong ones included: [questions.json](questions.json), [attempts.json](attempts.json). The data is a small company of 15 tables: [data.txt](data.txt) loads it into Dripstone and [data.sql](data.sql) into SQLite.

## Method

A fresh agent got the Dripstone manual or the SQL schema and a batch of questions in plain English, and wrote one statement for each. It had no tools, saw no replies and had one attempt. A statement is right when its rows equal the answer, in order where the question asks for an order, with numbers within 0.011. The answers of the exams from `hard-odd` on were worked out by two separate programs that had to agree. Three models took part, each with every question twice per database.

The language grew between exams, and misses in one exam were used to improve it. So each exam below was written new, or held back, and the database frozen before any agent saw it. `unseen-3` and `unseen-4` were made much harder on purpose: least-cost plans over nested assemblies, best chains, transfers that depend on earlier ones.

## Result

Right on the first attempt, of 24:

| Exam | Opus 5.6: SQL, Dripstone | Sonnet 5.6: SQL, Dripstone | Haiku 5.5: SQL, Dripstone | All: SQL, Dripstone |
|---|---:|---:|---:|---:|
| hard-even | 24, 21 | 24, 22 | 24, 13 | 72, 56 |
| unseen-1 | 24, 24 | 24, 22 | 23, 17 | 71, 63 |
| unseen-2 | 24, 24 | 24, 24 | 24, 11 | 72, 59 |
| unseen-3 | 24, 23 | 23, 24 | 15, 1 | 62, 48 |
| unseen-4 | 24, 24 | 24, 23 | 20, 1 | 68, 48 |

**SQL was right more often in every exam.** The gap comes from the smallest model. Over the last three exams Opus and Sonnet got 142 of 144 right with Dripstone and 143 of 144 with SQL. Haiku got 13 of 72 with Dripstone and 59 of 72 with SQL. In `unseen-4` it mostly answered that the question could not be written as one statement, which the other two models showed to be wrong.

What the statements cost, for the two larger models:

| Exam | Model | Statement characters: SQL, Dripstone | Output tokens with thinking | List price |
|---|---|---:|---:|---:|
| unseen-2 | Opus 5.6 | 27,656, 10,429 | 33,256, 36,384 | $0.73, $0.83 |
| unseen-2 | Sonnet 5.6 | 22,940, 10,672 | 24,500, 39,392 | $0.28, $0.43 |
| unseen-3 | Opus 5.6 | 40,266, 16,258 | 75,348, 70,956 | $1.56, $1.48 |
| unseen-3 | Sonnet 5.6 | 39,080, 16,050 | 64,446, 64,977 | $0.67, $0.68 |
| unseen-4 | Opus 5.6 | 39,767, 13,155 | 69,323, 60,998 | $1.44, $1.33 |
| unseen-4 | Sonnet 5.6 | 35,813, 13,809 | 53,152, 56,826 | $0.56, $0.62 |

- **The statements are 33% to 47% as long as SQL's.** That is a clear and steady saving in what has to be written, read and checked.
- **The whole bill is not clearly smaller.** The manual was 2,243 tokens in every prompt (since 26 December it is split, and these exams were not run again with agents) and the models think longer in a language they have not seen before. On the easier exams Dripstone cost more. On the two hardest it cost Opus 6% and 8% less, and Sonnet 1% and 11% more.

## Exams that are not fair tests

- `easy`: 20 questions, 3 repeats, two models. SQL 120 of 120, Dripstone 97 of 120.
- `hard-odd`: 12 questions on an early version. SQL 60 of 60, Dripstone 21 of 60. Most of what the language gained came from these misses.
- `deep`: 10 questions of a kind Dripstone is good at (critical paths, solvable requirements, who can win), about other data, written and worked on by the author of the language. Dripstone 57 of 60, SQL 49 of 60, with 10,300 characters against 46,529 and 90,059 output tokens against 158,864. It shows what is possible, not what to expect. Its data is not included.

## Limits

- Models of one family, 12 questions an exam, two repeats. The counts are not independent and small differences mean nothing.
- The models have read enormous amounts of SQL and no Dripstone. That is a real advantage of SQL, not a flaw of the test.
- The `hard-even` and `unseen` misses were looked at afterwards and some faults fixed. Statements that are right with today's build but were wrong then still count as wrong here. One that counts as right, the second of Opus 5.6 for question 12 of `unseen-3`, gave `none` with every published version until 26 December 2026; since then all 392 right ones, without `deep`, give their recorded answers again.
