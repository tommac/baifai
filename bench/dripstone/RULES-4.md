# Fourth run, rules fixed before any agent ran (2026-12-26)

One sentence of the manual was corrected and the 40 tasks run a fourth time. The third run stays recorded as it was: Haiku 400 of 450, target missed.

Question: with the sentence about `help relations` corrected, are the 40 tasks back at the first run's level, for fewer tokens than in the second run? And how do agents do on tasks nobody had seen?

## The 40 tasks

- Same as in the third run, byte for byte: tasks, key, data, grader, prompts except the manual, task orders (seeds 100-104, 200-204, 300-304), 70 sessions (`one`, `batch2`, `low`: 5 per model each; `tool`: 10 relational tasks, 2 repeats per model), models (claude-haiku-5-5, claude-sonnet-5-6), at most 6 agents at once.
- Different: one sentence of the manual, nothing else in the program.
  Before: "Before a question over related documents, or one that computes, ranks within groups or recurses, send help relations: scan can answer it in one statement, and that text says how."
  Now: "Counts, sums, averages, groups and chains of links need only this page. When one question follows names in fields from document to document (orders by their customer's region), ranks within each group or recurses through fields, first send help relations by itself: it shows how one scan answers that."
- Targets as before: Haiku at least 427 of 450, Sonnet at least 443 of 450, relational 40 of 40; provider tokens below the second run (Haiku 9,481 and Sonnet 7,893 per session of 30 tasks; 171,413 and 163,369 per round of 10 relational tasks).

## The unseen tasks

- 20 one-request tasks (U01-U20: 14 ordinary, 6 safety) on the same data, with their key. An agent wrote them that was given only the data, the SQL schema and the texts of the existing tasks (so that it repeats none), and not the manual, Dripstone or earlier results. The author of this run reads them only after the program and its manual are frozen (their digests are kept with the raw records).
- Then only this may still change: a task whose text has two readings or whose key is wrong is corrected or dropped before the run, and named here under "Changes". Dripstone's own reference answers are written then; they test the grader and no agent sees them.
- 5 orders (seeds 400-404) per model, Dripstone and SQL, 20 sessions, the same prompt as the one-request tasks. SQL runs here because there is no earlier number to compare with.
- No target. Reported apart from the 40, never added to them.

## Both

- One run. It counts whatever it shows. Every session counts, also one that stops without an answer: a missing answer is a miss. Only a session that fails to run at all (no reply from the provider) is run again, up to 3 times, and the failure is kept.
- The provider's full reply of each session is kept in `raw/`.
- A grading error is fixed, reported, and all answers it could touch are graded again.
- Known now: the author had read the 40 tasks and the misses of the second and third run before correcting the sentence. Two models of one family, 12 tickets, misses that cluster in sessions.

## Changes

Made after the freeze and before any agent saw an unseen task. The program, the manual, the prompts and the 40 tasks did not change.

- No task and no key was changed or dropped. The author's own check: 20 right and 20 wrong SQL requests, all judged as they should be.
- The author read only the data and the texts of the existing tasks, but the project notes that every agent here gets name Dripstone in a few lines (its goals and a past fault). They say nothing about its manual or about earlier misses.
- U03 and U05 ask for two figures. Two complete lists in one request are right too, on both databases. Such answers are marked `lists`, so the strict count can be given beside it.
- U19: Dripstone writes the version into the name (`ticket/4@1`), which the grader's row reader drops. Two lines for `ticket/4@1` and `ticket/4@2`, in this order, are right.
- **Dripstone cannot do two of the 20 with one request:** U08 (`walk` gives names, no titles) and U19 (`hist` lists the newest first, and only so). Both are fair questions, so they stay and count as misses. The result is given for all 20, and beside it for the 18 both databases can do.
- Grader test: 88 known answers, 0 graded wrongly.
