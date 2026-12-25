# New programs in the short form: a trial with agents that never saw it

`bench/complex/short/trial.py` gives a fresh agent a specification that names no language, a shell and, for the short form, [docs/SHORT.md](../../docs/SHORT.md). It writes the module, checks it and says when it is done. Hidden calls then compare its answers with those that two models agreed on. Everything an agent spends is charged: learning, thinking, failed attempts and repairs. Runs are in `runs/s1` to `runs/s9-W5`; none was removed. Two early runs were stopped by hand and not stored: the compiler was missing from their sandbox.

The three development tasks (`library`, `tiles`, `ledger`) are used to find what the form lacks, so their numbers show progress, not proof. The proof needs the eight tasks held back in `trial.py`.

Arms: `python` is plain Python. `python-tip` is Python with the same advice that the guide of the short form gives: no comments, short names, print a few results.

| Trial | What changed before it | Model | Arm | Passed | Turns | Output tokens | Total tokens |
|---|---|---|---|---:|---:|---:|---:|
| s1 | first version of the guide | Sonnet | python | 3 of 3 | 2.0 | 1,738 | 20,813 |
| s1 | | Sonnet | short | 2 of 3 | 3.0 | 3,076 | 39,429 |
| s1 | | Opus | python | 3 of 3 | 2.0 | 2,395 | 14,624 |
| s1 | | Opus | short | 3 of 3 | 4.7 | 4,479 | 53,096 |
| s2 | types of values read before they are filled, `+= [x]`, brackets in loop headers, `show` | Sonnet | python-tip | 6 of 6 | 2.3 | 1,562 | 24,282 |
| s2 | | Sonnet | short | 6 of 6 | 3.8 | 3,165 | 51,264 |
| s2 | | Opus | python-tip | 6 of 6 | 2.0 | 1,988 | 14,681 |
| s2 | | Opus | short | 6 of 6 | 3.5 | 3,376 | 34,540 |
| s3 | `return`, slices by range, native text access, processor time instead of clock time | Sonnet | short | 4 of 6 | 2.3 | 2,341 | 29,476 |
| s3 | | Opus | short | 6 of 6 | 2.2 | 2,616 | 20,010 |

**The short form isn't cheaper yet for one new small program.** What an agent writes in its first command is about as long as with Python: 948 to 1,374 visible tokens against 891 to 1,298. The difference comes from three things:

1. **Repairs.** Seven of twelve runs of s2 worked on the first attempt. Each of the others met a gap in the compiler: a variable set on some paths only, `(a b) = x`, `return`, a slice `s[0..<k]`, functions without a test, or a time limit that counted other programs' work. All are closed.
2. **Thinking.** It isn't shown, but output minus visible text gives about 500 (Opus) to 1,000 (Sonnet) tokens more than for Python.
3. **The guide**, 1,200 visible tokens, read again on every turn.

| s4 | the guide says: write the program at once, without a draft | Sonnet | python-now | 6 of 6 | 2.0 | 1,309 | 20,122 |
| s4 | | Sonnet | short | 6 of 6 | 2.2 | 1,806 | 26,356 |
| s4 | | Opus | python-now | 6 of 6 | 2.0 | 1,584 | 13,816 |
| s4 | | Opus | short | 6 of 6 | 2.2 | 2,044 | 19,013 |
| s4-brief-guide | 833 instead of 1,257 visible tokens of guide | Sonnet | short | 4 of 6 | 3.5 | 2,330 | 42,272 |
| s4-brief-guide | | Opus | short | 6 of 6 | 3.7 | 3,103 | 33,596 |
| s5 | a denser example, blocks as values, Python's names for everything they fit | Sonnet | short | 4 of 6 | 2.5 | 1,777 | 30,880 |
| s5 | | Opus | short | 6 of 6 | 2.3 | 2,083 | 20,778 |
| s6-E1 | slices with a step, `keep` on maps, `else if`, `fail`; the guide says: begin with the command that writes the file | Sonnet | short | 6 of 6 | 2.2 | 1,676 | 26,507 |
| s6-E1 | | Opus | short | 6 of 6 | 2.2 | 1,884 | 18,902 |
| s6-E2 | as E1, and the guide says that one short check for each main function is enough | Sonnet | python-one | 6 of 6 | 2.0 | 1,026 | 19,406 |
| s6-E2 | | Sonnet | short | 6 of 6 | 2.7 | 1,357 | 31,526 |
| s6-E2 | | Opus | python-one | 6 of 6 | 2.0 | 1,160 | 12,293 |
| s6-E2 | | Opus | short | 6 of 6 | 2.2 | 1,846 | 18,734 |
| s6-F2 | the guide's example only prints, and shows a chain of list functions; `range` and `enumerate` as in Python | Sonnet | short | 6 of 6 | 2.8 | 1,288 | 33,683 |
| s6-F2 | | Opus | short | 6 of 6 | 2.2 | 1,626 | 18,621 |
| s6-G1 | the same guide once more | Sonnet | short | 6 of 6 | 2.2 | 1,432 | 25,940 |
| s6-G1 | | Opus | short | 6 of 6 | 2.3 | 1,653 | 20,019 |
| s6-H2 | patterns, formats, `break`, 84 names of Python; a guide of 1,455 visible tokens that says "as in Python" | Sonnet | short | 6 of 6 | 3.2 | 1,405 | 37,752 |
| s6-H2 | | Opus | short | 6 of 6 | 3.2 | 1,733 | 27,075 |
| s6-H3 | comprehensions, `{x}`, `key=`, `True`; a guide of 1,160 visible tokens whose example ends in one `show` | Sonnet | short | 6 of 6 | 2.3 | 1,393 | 26,911 |
| s6-H3 | | Opus | short | 6 of 6 | 2.0 | 1,664 | 16,382 |
| s6-H4 | the same tools, a guide of 777 visible tokens | Sonnet | short | 6 of 6 | 4.2 | 1,816 | 46,664 |
| s6-H4 | stopped after three runs | Opus | short | 3 of 3 | 3.0 | 1,795 | 23,214 |
| s7-I1 | the command `b` makes up calls like those in `show` and prints what is new (a prototype in the test harness); the guide says that one tiny call of each main function is the whole check | Sonnet | short | 6 of 6 | 2.0 | 1,086 | 22,900 |
| s7-I1 | | Opus | short | 6 of 6 | 2.0 | 1,296 | 15,913 |
| s7-I2 | the same in BAIFAI, inside each program; `#` comments, `;` between statements, loops that see what is added to their list | Sonnet | short | 6 of 6 | 2.3 | 1,227 | 26,956 |
| s7-I2 | | Opus | short | 6 of 6 | 2.2 | 1,419 | 17,347 |
| s7-I3 | names behind the list in `for events (d a)`, `for i (e) in`; the guide's example has tiny calls and a search, 1,311 visible tokens | Sonnet | short | 6 of 6 | 2.0 | 1,074 | 23,129 |
| s7-I3 | | Opus | short | 6 of 6 | 2.2 | 1,374 | 17,615 |
| s7-I4 | a probe: types come from the use of values, and the guide mentions `show f(1)` for checks | Sonnet | short | 6 of 6 | 2.5 | 1,382 | 29,451 |
| s7-I4 | | Opus | short | 6 of 6 | 2.0 | 1,553 | 16,515 |
| s7-I5 | a probe: a file holds functions only; the test harness supplied the types and the first calls, which the compiler couldn't do yet | Sonnet | short | 4 of 6 | 2.0 | 966 | 22,604 |
| s7-I5 | | Opus | short | 6 of 6 | 3.0 | 1,416 | 25,872 |
| s7-I6 | the same guide, 1,223 visible tokens; the compiler finds the types and each program makes up its calls from nothing | Sonnet | short | 6 of 6 | 3.2 | 1,459 | 37,787 |
| s7-I6 | | Opus | short | 6 of 6 | 2.5 | 1,260 | 19,834 |
| s7-I7 | the same guide; calls that reach deeper, such as valid ledgers | Sonnet | short | 9 of 9 | 2.1 | 1,015 | 23,980 |
| s7-I7 | | Opus | short | 9 of 9 | 3.1 | 1,660 | 27,530 |
| s7-I8 | the same guide; calls that show several things at once, and functions without parameters run once | Sonnet | short | 9 of 9 | 2.1 | 1,040 | 24,116 |
| s7-I8 | | Opus | short | 9 of 9 | 2.1 | 1,185 | 16,620 |
| s7-I9 | the same guide; one more way to find calls: what a failure says without quoting the call | Sonnet | short | 9 of 9 | 2.0 | 887 | 22,558 |
| s7-I9 | | Opus | short | 9 of 9 | 2.6 | 1,250 | 20,424 |
| s7-I10 | the same guide; the search sees what is in a list that should be empty, keeps its richest result, and written patterns are worked out by the compiler | Sonnet | short | 9 of 9 | 2.0 | 954 | 22,672 |
| s7-I10 | | Opus | short | 9 of 9 | 2.1 | 1,014 | 16,213 |

`python-now` is `python-tip` with the same new sentence. `python-one` is Python with the advice of s6-E2. The F2 row has no Python runs of its own; it is compared with those of s6-E2, because the advice is the same.

## Reading

`bench/complex/short/reading.py` shows an agent a program and asks for the results of calls, without running anything. Runs are in `runs/r1`. Every answer was right in both languages, with both models.

| What is on the sheet | Model | Python: input + output | Short form: input + output | All tokens |
|---|---|---:|---:|---:|
| one program | Opus | 2,127 + 87 | 3,660 + 162 | +72.9% |
| nine programs | Opus | 11,789 + 434 | 11,689 + 511 | -0.2% |
| nine programs | Sonnet | 11,791 + 603 | 11,692 + 822 | +0.9% |

The sheet for the short form includes the whole guide. So reading breaks even at about nine programs, 7,000 visible tokens of Python; a longer project should be cheaper, which isn't measured yet. The form needs more thinking: 398 tokens against 321 with Opus, 714 against 501 with Sonnet.

## The trial on the tasks held back: rules fixed before it ran

- **Tasks:** `parking`, `shift`, `brackets`, `votes`, `robot`, `recipes`, `bus` and `cards`, made by `trial.py make held`. Nobody read them, and nothing was tuned on them.
- **Arms:** the short form with `docs/SHORT.md`, and `python-one`, Python's best arm so far. New runs of both, side by side, two of each task with each model: 64 runs.
- **Measure:** output tokens per task, short form against Python, as the mean of the logarithms over the eight tasks with a 95% interval. The claim holds for a model if the whole interval is below zero. Tokens not read from the cache, cost, program size and total tokens are reported beside it, whatever they say.
- **One trial.** The compiler, its library, the command and the guide are frozen copies of the commit that adds this section. A failed or stopped run counts, at its cost. If the claim fails, it is recorded as failed, and these eight tasks can't confirm a later version.
- **Known in advance:** the compiler was improved with 28 sample programs, written without the tasks but with their eight topics known. Three may be close to one: a lexer with reverse Polish notation to `brackets`, a way through a maze to `robot`, and joined spans of time to `shift`. The result is also given without these three tasks.

### Result: the claim failed

Trial s7-K1, 64 runs, one trial, tools and guide frozen at `d4bf9b2`. **On tasks that nothing was tuned on, the short form needs more tokens than Python with both models.** What I10 showed on the three development tasks doesn't carry over.

| Model | Arm | Passed | Turns | Output | Not cached | Total tokens | Program | Cost USD |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Opus | python-one | 16 of 16 | 2.0 | 1,478 | 4,325 | 12,887 | 659 | 0.0540 |
| Opus | short | 16 of 16 | 3.9 | 2,544 | 8,576 | 37,740 | 638 | 0.1049 |
| Sonnet | python-one | 16 of 16 | 2.1 | 1,279 | 3,900 | 20,553 | 653 | 0.0249 |
| Sonnet | short | 15 of 16 | 3.4 | 1,651 | 6,328 | 40,773 | 731 | 0.0386 |

| Short form against Python, mean of eight tasks (95% interval) | Opus | Sonnet |
|---|---:|---:|
| Output | +64.1% (+34.6% to +92.5%), lower on 1 of 8 | +30.0% (+8.1% to +58.2%), lower on 2 of 8 |
| Not cached | +91.9% (+66.1% to +117.8%) | +62.5% (+42.8% to +86.1%) |
| Cost | +86.4% (+58.5% to +114.6%) | +55.0% (+33.4% to +81.6%) |
| Total tokens | +153.6% (+86.8% to +256.8%) | +87.5% (+48.7% to +135.8%) |
| Program | -3.9% (-10.4% to +3.9%) | +11.8% (+4.1% to +21.1%) |
| Output without `brackets`, `robot` and `shift` | +59.8% (+22.0% to +86.5%) | +31.4% (+3.8% to +66.3%) |

- **18 of the 32 first programs were refused** (9 with each model). Repairs took the turns: all but one of the 32 Python runs needed two, the short form 3.9 and 3.4.
- **One name caused 7 of the 18.** A function called `show` is read as the statement `show`, and the message, "this line belongs to nothing", doesn't say so. The other eleven had ten different reasons, among them a pair taken apart in a loop over `enumerate`, `translate`, an escape in a pattern, and lists or tuples whose type wasn't found.
- **Opus wrote checks of its own in 8 of 16 runs**, on `brackets`, `bus`, `cards` and `robot`. The made-up calls didn't convince it there. Those runs cost 3,490 tokens of output, the other eight 1,598. Sonnet wrote none.
- **Runs without a refusal and without own checks are near Python's level:** 1,432 for three of Opus and 1,211 for seven of Sonnet. This is a choice made afterwards, of easier runs on other tasks, so it shows where to work and proves nothing.
- **One run failed.** In `shift`, Sonnet's program answered one of the twelve hidden calls wrongly. It handles a start before an end at the same minute, so two shifts that only touch gave an overlap of length zero. That is the program's own mistake, not the compiler's.
- **The computer was busy** (load 27 to 39 on 14 cores), which gives the search for calls less time. It is no excuse: refusals don't depend on it.
- **Three development tasks were too few.** Every refusal on them was closed, and the next eight tasks met others. These eight now belong to development. A new claim needs new tasks.

## After K1: first programs on forty topics, and what writing alone costs

`trial.py first` gives a fresh agent one line about a topic and the guide, and only asks whether its first program compiles. `trial.py once` gives a whole specification and counts one reply. Neither is a trial of the claim: they show where the tokens go. The eight tasks of K1 are development tasks now.

| First programs that compile (s8-F1), of 20 with Opus and 20 with Sonnet | Topics A | Topics B | Both |
|---|---:|---:|---:|
| compiler of K1 | 13 + 8 | 7 + 12 | 40 of 80 |
| compiler of the moment, before anybody looked at these programs | 15 + 9 | 15 + 15 | 54 of 80 |
| this version, after the reasons in A and B were closed | 19 + 18 | 20 + 19 | 76 of 80 |

The four that are left are refused with reason: a parameter used in place of a field, a line of prose in the source, and two lines without a meaning. The honest measure is the middle row: 24 of 40 on the first topics and 30 of 40 on the next, each before it was looked at. 76 of 80 is not, as these programs were used to find the gaps.

| Writing alone (s8-O1), eight tasks, 16 programs each | Output | Thinking | Program, visible tokens | Right |
|---|---:|---:|---:|---:|
| Opus, Python | 1,213 | 355 | 637 | 16 |
| Opus, short form | 2,030 | 1,135 | 661 | 16 |
| Sonnet, Python | 1,021 | 55 | 717 | 15 |
| Sonnet, short form | 1,611 | 735 | 654 | 13 |

- **Nearly the whole difference is thinking.** With Python 22 of 32 replies had none at all, with the short form 4 of 32.
- **The programs aren't shorter with Opus.** Python's own programs, with nothing changed but the spelling (no commas, `def`, `return` of the last value, imports), are 564 visible tokens instead of 637, and 648 instead of 717 with Sonnet. Agents who read the guide write other programs than that, not the same ones shorter.
- **Of the 32 Python programs in that spelling one compiles.** The reasons are few: a tuple without brackets, a function inside a function, a local `lambda`, `{x!r}`, `defaultdict`, `yield`. This is the next work.
- **A map in ascending order gave a wrong answer without a word** in three programs whose guide didn't mention it: Python's maps keep the order in which their keys came.

## Dense Python as the short form (g5)

`core.same_meaning` lets a program be Python with less spelling. A guide of about 100 words says only that. Eight tasks of K1, one reply each, three wordings of the advice not to think first, the same in both arms. The compiler was the one before this change, so the column "right" shows what it refused, not what the programs are worth.

| Model, advice | Python: output (thinking, program) | right | Short form: output (thinking, program) | right |
|---|---:|---:|---:|---:|
| Opus, "respond directly" | 1,206 (324, 657) | 8 | 1,597 (869, 542) | 1 |
| Opus, "do not think before you write" | 1,093 (244, 629) | 8 | 1,017 (255, 563) | 3 |
| Opus, "thinking adds latency" | 1,135 (290, 630) | 8 | 1,718 (992, 543) | 3 |
| Sonnet, "respond directly" | 1,151 (276, 652) | 8 | 1,954 (1,187, 561) | 1 |
| Sonnet, "do not think before you write" | 1,065 (152, 676) | 8 | 1,307 (538, 563) | 1 |
| Sonnet, "thinking adds latency" | 984 (50, 700) | 8 | 1,268 (480, 571) | 2 |

- **The programs are 10% to 18% shorter than Python's in all six rows.** Before, with the long guide, they were not shorter with Opus.
- **The output is lower in one row of six**, and thinking is the reason in the other five. One reply per task is too little to rank the wordings.
- **Programs that don't compile are no saving.** Of the 32 Python programs in this spelling 29 are now right, which was the goal; it was 1 before `core.same_meaning`. The three others are refused, none answers wrongly.

## A guide of 287 tokens (s9-I1 to s9-I9, s9-W5)

The guide was 1,326 visible tokens. Now it is one screen: Python without what says nothing, one example, `need`, and how to work. Everything else a program may use stands in [docs/SHORT_REFERENCE.md](../../docs/SHORT_REFERENCE.md), which the guide doesn't mention, because agents who saw a link went to read it. Programs whose types can't be found run without them (`toolchain/short_free.bfc`), so plain Python runs too. Both arms got the same advice: begin with the command that writes the file, one check for each main function.

These are the eight tasks of K1. They have been development tasks since then, so this shows progress, not proof. All runs are kept, also those of wordings that lost.

| Trial | What changed before it | Opus: output (thinking), turns | right | Sonnet: output (thinking), turns | right |
|---|---|---:|---:|---:|---:|
| s7-K1, for comparison | guide of 1,326 tokens | 2,544 (1,076), 3.9 | 16 of 16 | 1,651 (437), 3.4 | 15 of 16 |
| s9-I1 | first short guide, with a link to the reference | 1,867 (691), 2.0 | 8 of 8 | 1,377 (220), 2.5 | 8 of 8 |
| s9-I2 | "write no calls": Opus then runs checks of its own | 2,461 (839), 3.8 | 8 of 8 | 1,242 (261), 2.4 | 8 of 8 |
| s9-I3 | one `show` line for each main function | 1,916 (656), 2.5 | 16 of 16 | 1,280 (195), 2.1 | 16 of 16 |
| s9-I4 | a failed `need` is caught by `except Exception` | 1,858 (619), 2.2 | 16 of 16 | 1,284 (214), 2.3 | 16 of 16 |
| s9-I5 | "do not think before you write", in both arms | 1,632 (389), 2.3 | 16 of 16 | 1,252 (156), 2.2 | 16 of 16 |
| s9-I6 | `b` answers in 0.1 s instead of 4 s of computing | 1,474 (280), 2.1 | 16 of 16 | 1,204 (157), 2.1 | 16 of 16 |
| s9-I7 | "the command runs it as Python would" instead of "a compiler takes it" | see below | | 1,136 (143), 2.1 | 13 of 16 |
| s9-I8 | "commas (but not in `(x,)`)" | 1,252 (211), 2.0 | 16 of 16 | 1,212 (172), 2.2 | 16 of 16 |
| s9-I9 | nothing: I8 again, with Python beside it | 1,314 (216), 2.3 | 16 of 16 | 1,259 (207), 2.3 | 15 of 16 |
| s9-W5 | 215 tokens, another example | 1,365 (280), 2.0 | 16 of 16 | 1,269 (192), 2.4 | 16 of 16 |
| s9-L1 | 179 tokens, no example | 1,604, 2.3 | 16 of 16 | 1,190, 2.2 | 16 of 16 |
| s9-L2 | 278 tokens | 1,401, 2.2 | 16 of 16 | 1,192, 2.1 | 16 of 16 |
| **Python, s9-L1** | only the advice, in the same words | 1,306, 2.0 | 16 of 16 | 1,272, 2.2 | 16 of 16 |
| **Python, s9-I5 and s9-I9** | the same advice | 1,304 (147), 2.0 | 32 of 32 | 1,328 (144), 2.2 | 32 of 32 |

I7 with Opus: 16 runs, 16 right, output 1,684, thinking 313, 2.5 turns; without the one long run 1,332.

I8 and I9 use the same guide and nearly the same tools, so they count together, 32 runs a side for each model, against the Python runs of I5 and I9:

| Short form against Python | Opus | Sonnet |
|---|---:|---:|
| output | -1.9% (-6.2% to +2.7%) | -4.0% (-12.0% to +3.1%) |
| program, visible tokens | -7.9% (-11.0% to -4.5%) | -2.3% (-7.7% to +3.1%) |
| tokens that aren't read from the cache | +2.6% (-2.4% to +9.7%) | -2.7% (-8.5% to +2.5%) |
| cost | +1.5% (-3.1% to +7.3%) | -2.6% (-8.8% to +2.9%) |
| all tokens | +11.3% (+3.2% to +24.8%) | +3.1% (-1.0% to +7.4%) |

- **This is a tie, not a win.** K1 gave +64% with Opus and +30% with Sonnet on the same tasks. Output is level now, but no interval is wholly below zero except that of the program's length with Opus.
- **The brackets of a tuple of one, `(x,)`, cost right answers:** two of the three failures of I7 are `(x)` meant as such a tuple, so the guide names it since I8. The third, and the one of I9, are rules that the agents got wrong; they count all the same.
- **What is left is a few long runs.** In I7 an Opus run took 9 turns and 6,975 tokens because `b` needed 2.7 s for a formula of 1,600 parts, and one in I9 took 5 turns because 100,000 brackets brought no answer within 120 s. Python answers both at once. Texts and lists of that length have to be fast.
- **All tokens are still more than Python's**, since the guide is read again on every turn.

L1 and L2 tried still shorter guides, with modules like `json` and `datetime` in the language. Output against Python: `+19.9%` and `+6.1%` with Opus, `-4.1%` and `-4.3%` with Sonnet. No better than the guide of 287 tokens, which stays.

## Programs three times as long (j1-A)

The guide costs the same for a long program, so a longer one should bring out what the shorter text saves. Six tasks, each of three of the specifications above in one module, about 1,900 visible tokens of Python; two runs a side, the guide of 287 tokens. All 48 runs passed.

| Short form against Python | Opus | Sonnet |
|---|---:|---:|
| output | +7.3% (-3.2% to +19.2%) | -7.9% (-17.2% to +1.8%) |
| program, visible tokens | -6.9% (-11.2% to -1.9%) | -1.5% (-5.2% to +2.3%) |
| cost | +6.4% (-4.1% to +17.7%) | -7.7% (-16.2% to +1.2%) |
| all tokens | +8.4% (-7.6% to +26.6%) | -15.4% (-28.0% to -2.2%) |

**Still a tie.** The program is only 2% to 7% shorter, and Opus's extra comes from thinking in a few runs: up to 2,608 tokens in one, against 125 to 1,790 with Python. Writing gets cheaper only if programs get much shorter without more thought, or if less has to be written.

## First programs on twenty more topics (f-D)

As in the rounds A to C: the guide, a topic, no tools and no second try. Group D was chosen with the others and not used before. `14` of `20` first programs ran with each model; the aim was `19`.

- **Opus: six gaps of the language.** Closed since: a function of the program's own called `match`, and `ROUND_HALF_UP` and `date` without an import. Then `16` of the same `20` run. Open: `bytearray`, `unicodedata` and `email` don't exist. One program was wrong itself: `"a" .replace("b" "")` with a space means `it.replace`.
- **Sonnet: five of the six weren't programs.** The guide speaks of the command `b`, and Sonnet answered with a made-up call of a shell, though it had none and was asked for the source only. In trials with a shell this can't happen. The sixth calls its own function `show` with a text where it wants a game.

## What I9 and I10 showed

- **I10 is the first trial in which both models write less than in Python, on each of the three tasks:** output -12.6% with Opus (95% interval -14.0% to -11.8%) and -7.1% with Sonnet (-13.3% to -2.3%). All 18 runs passed. The cost is -14.8% and -10.9%, and tokens that aren't read from the cache -19.8% and -16.7%, all lower on each task.
- **It isn't proof yet.** These three tasks were used to improve the form, the Python runs are the six of s6-E2, and I10 is the latest of ten trials. The interval covers the choice of tasks, not that of the trial. The eight tasks held back, with new Python runs, have to confirm it.
- **Total tokens are still 32% (Opus) and 17% (Sonnet) above Python's.** The guide is read on every turn, mostly from the cache.
- **Better calls made the difference between I9 and I10; the guide is the same.** I9 gave -13.6% with Sonnet, but +7.6% with Opus, because three of its nine runs took 3 or 4 turns. One saw only ledgers without a level below the first, one only loans that were refused, and one wrote `seen.clear()`, which the form refused. In I10 one run of 18 took a third turn: the agent made its own search faster.
- **Programs are 8% shorter than in Python with Opus and level with Sonnet** (+1.3%, -2.7% to +4.8%).

## What I4 to I8 showed

An agent now writes functions only: no types, no tests, no calls. `b` finds the types from the use of values and makes up the calls.

- **In I8 the output is level with Python's**: +2.0% with Opus (95% interval -4.8% to +6.3%) and +0.3% with Sonnet (-9.8% to +20.1%), against +16.7% and +4.6% in I3. Nine runs a side against the six Python runs of s6-E2, three tasks. All 18 runs passed. This is a tie, not a win.
- **It isn't steady yet.** I7, with the same guide and a weaker search for calls, gave +37.7% with Opus and -1.2% with Sonnet. I6 gave +7.8% and +37.4%. I8 is the best of three trials on tasks that were used to improve the form, so it may flatter it. The eight tasks held back have to confirm it, with new Python runs beside them.
- **Tokens that aren't read from the cache are fewer than Python's:** -10.5% (Opus) and -12.0% (Sonnet), lower on all three tasks with both models. The cost is -4.1% and -5.1%, with intervals that include zero.
- **Total tokens are still 35% (Opus) and 24% (Sonnet) above Python's**, because the guide is read on every turn.
- **Long runs make the difference, and weak calls make the long runs.** In I7 three of Opus's nine runs took 3, 5 and 8 turns: one agent wanted one rich story in a library, one saw only weak calls of a ledger, and one compared hard boards with a search of its own in Python. In I8 two runs took a third turn, for the same reason: only refused ledgers, and slides that moved nothing.
- **Any word about testing in the guide makes agents test.** I4 mentioned `show f(1)`, and output rose to +33% and +29%.
- **The two failures of I5 were the compiler's fault.** A set with an even number of elements behind `in`, as in `side in {"D" "C"}`, was read as a map of keys and values. Both programs pass their hidden calls since the repair. They stay counted as failed.
- **A search over 181,440 boards takes 1.31 s, the same steps in Python 0.26 s.** The guide of the trials said that the form is about as fast as Python. That is false for such searches, so the sentence now says only that the form is compiled.

## What I1 to I3 showed

- **Output is now 5% (Sonnet) and 17% (Opus) above Python's**, 36% and 43% before. This compares I3 with the Python runs of s6-E2, six runs a side on three tasks. The intervals are -1% to +9% and +4% to +37%, so for Sonnet the difference may be nothing. For Opus it is real.
- **The three trials scatter:** +10%, +20% and +17% for Opus, +6%, +18% and +5% for Sonnet. I2, the first with the call-maker written in BAIFAI, was the worst. Three of its twelve runs repaired a program, two of them for a spelling in a loop header that is accepted since.
- **Checks were the part that a tool could take over.** An agent wrote 268 (Opus) visible tokens of checks in H3 and 164 in I3; Sonnet wrote 34. Its Python runs write 96 to 138. The command answers with about a dozen calls, among them failures, that the agent didn't write.
- **Programs are now 11% shorter than in Python with Opus** (515 against 580 visible tokens) and 4% longer with Sonnet (567 against 543, interval -9% to +23%).
- **What is left for Opus is thinking about one task.** Over I1 to I3 its mean output on `ledger` is 1,051 tokens, Python's 1,052. On `library` it is 1,356 against 1,176. On `tiles` it is 1,682 against 1,253, of which about 835 against 308 are hidden thinking: without them the form needs less than Python there. The provider reports only the number of these tokens, not their text, so what the agents doubt has to be found by changing the guide.
- **Total tokens are 42% (Opus) and 19% (Sonnet) above Python's.** The guide is read on every turn, and a single small program can't earn that back.
- The Python arm has no such command. An agent could be given one for Python too; the form can have it because every type is known.

## What H2 to H4 showed

- **Saying "as in Python" has to be true.** H2 said it first, and 10 of 12 runs needed a repair: `True`, `seen = {board}`, `[c for c in b if ..]`, `for (k v) in titles`. All of these are Python, and all were refused. The form takes them now, with Python's meaning. Of 84 stored first attempts 12 no longer compiled or never had for such reasons; 4 of these are left.
- **H3 needed one repair in Sonnet's six runs and one more turn in another, and none in Opus's.** Every Opus program was right at once, for the first time.
- **Total tokens are 33% (Opus) and 39% (Sonnet) above Python's**, against 51% to 63% and 34% to 74% before, because the guide is a fifth shorter and is read fewer times. Compared with the Python runs of s6-E2.
- **Output did not fall:** 1,664 and 1,393 against 1,160 and 1,026, or +43% and +36%. Opus writes 268 visible tokens of checks where its Python runs write about 130, although the example has a single `show`.
- **777 tokens of guide are too few again**, as in s4-brief-guide: Sonnet needed 4.2 turns.

## What s5 and s6 showed

- **The gap in output is about +41% (Opus) and +33% (Sonnet), and it isn't closed.** That is the mean of F2 and G1, two trials of one guide: 1,640 and 1,360 against 1,160 and 1,026. F2 alone gave +40% and +25%, which was a lucky number for Sonnet. With guide E2 it was +58% and +32%. Compared with s4 the picture is mixed: Opus was at +28% there, because Python gained more from the new advice (1,584 to 1,160) than the short form did (2,044 to 1,626).
- **For the first time a model writes shorter programs in the short form than in Python:** 566 visible tokens against 580 with Opus. Sonnet still writes 646 against 543.
- **Agents copy the example, not the advice.** With an example that ends in six `?` tests Opus wrote 390 to 565 tokens of tests, although the guide asked for one short check. With an example that only prints it wrote 173 to 400. Python's checks take 96 to 138.
- **What is left:** with Opus about 270 tokens of thinking and 150 visible tokens of checks, which together are the whole gap. With Sonnet programs that are 100 visible tokens longer, 85 tokens of thinking, and three small repairs in six runs: `due+1..n` without blanks, `f(s) =` above its body. The compiler takes both now.
- **Both failed runs of s5 were the compiler's fault.** `keep(m k v: v > 0)` gave a list of pairs where the agent expected a map, and `path[::-1]` gave the whole list in its old order. Both have Python's meaning now; `tests/slices.b` compares 1,400 slices with Python's.
- **Total tokens stay 50% to 70% above Python's**, because of the guide of about 1,500 visible tokens that is read on every turn.

## What s4 showed

- **One sentence saved more than any change of the language so far.** "Write the program at once, without a draft or a check in your head" cut the output of the short form by 22% (Opus) and 23% (Sonnet). It also cut Python's, by 20% and 16%.
- **The short form still needs 28% (Opus) and 38% (Sonnet) more output than Python with the same advice.**
- **A guide can be too short.** With a third less text agents wrote longer programs, needed more turns and failed twice, both times because `index(xs x)` built a map where Python's gives a place. `index` now means the place, and `dict` builds the map.
- **A guide can't pay for itself in one small program.** It takes about 1,700 provider tokens and is read on every turn, while the whole Python program costs about 900. Learning has to be spread over more work, or over code that is long enough to save more than that when it is read.

## What s3 showed

Compared with `python-tip` of s2, the short form still needs 33% more output tokens with Opus and 50% more with Sonnet. In s2 it was 58% and 101%. Eleven of twelve runs of s3 compiled their first program or needed one small repair, so repairs hardly count any more. Thinking and the guide remain.

**Both failed runs were the compiler's fault.** `pop(xs i)` took the first element for every `i`, without a word. The agents had written correct programs, and their own checks happened to cancel the first in line. A wrong answer without a failure is the worst defect a language can have. `tests/take_out.b` now covers taking out of lists, maps, sets and nested values. The two runs stay counted as failed.

Claude's own tokenizer favours the form more than `o200k_base` does: 1.31 to 1.44 provider tokens per visible token, against 1.40 to 1.58 for Python.
