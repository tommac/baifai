# Changing larger programs in the short form

`bench/complex/short/change.py` gives a fresh agent a program of about 300 lines, a request to change it and a shell. When it says that it is done, hidden calls compare its answers with those that two models agreed on. There are `14` requests for the `8` programs in `modules/`. Everything an agent spends is charged: the hint about the language, reading, thinking, failed attempts and repairs. Effort `low`, two models, every run kept in `runs/c1-A` and the following.

Each program is the same for all arms: the short one is the Python one with nothing changed but the spelling (`short/respell.py`), and both give the same answers to all `108` calls. It has `9.9%` fewer visible tokens (`18,455` against `20,473`), `8.1%` fewer than Python without blank lines and remarks.

Arms: `python` is the Python file with the usual tools. `python-tight` is the same file without blank lines and remarks. `short` is the file in the short form with the command `b` and three to five lines that explain both. `python-parts` is a control, not something BAIFAI offers: the Python file with a command that does for it what `b` does. It tells what comes from the language and what from working by parts.

All arms get the same advice: read what you need with one command, change and check in a second one, no comments, short names. In c1 it was "read the file with one command".

## What happened

| Trial | What changed before it | Model | Arm | Passed | Turns | Total tokens | Not cached | Output | Cost, USD |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
| c1-A | the spelling alone | Opus | python | 14 of 14 | 3.1 | 23,041 | 7,427 | 1,129 | 0.0761 |
| | | Opus | python-tight | 14 of 14 | 3.1 | 23,078 | 6,942 | 1,142 | 0.0724 |
| | | Opus | short | 14 of 14 | 3.1 | 23,026 | 7,586 | 1,112 | 0.0771 |
| | | Sonnet | python | 14 of 14 | 3.1 | 33,517 | 6,538 | 685 | 0.0329 |
| | | Sonnet | python-tight | 14 of 14 | 3.2 | 35,554 | 6,251 | 747 | 0.0324 |
| | | Sonnet | short | 14 of 14 | 3.0 | 32,341 | 6,378 | 698 | 0.0323 |
| c2-A | `b FILE NAME` shows a function, what it uses and who uses it; functions on stdin replace those of the same name | Opus | python | 28 of 28 | 3.0 | 21,726 | 6,582 | 1,114 | 0.0690 |
| | | Opus | python-parts | 28 of 28 | 3.0 | 16,778 | 3,922 | 840 | 0.0440 |
| | | Opus | short | 28 of 28 | 3.1 | 17,113 | 3,929 | 878 | 0.0446 |
| | | Sonnet | python | 28 of 28 | 3.1 | 33,437 | 6,187 | 718 | 0.0318 |
| | | Sonnet | python-parts | 28 of 28 | 3.2 | 29,533 | 3,552 | 720 | 0.0211 |
| | | Sonnet | short | 28 of 28 | 3.4 | 32,046 | 4,097 | 839 | 0.0242 |
| c3-A | `b` says what it replaced; clearer hint | Opus | python-parts | 28 of 28 | 3.0 | 16,846 | 3,973 | 851 | 0.0446 |
| | | Opus | short | 28 of 28 | 3.3 | 19,063 | 4,370 | 982 | 0.0497 |
| | | Sonnet | python-parts | 28 of 28 | 3.2 | 29,858 | 3,581 | 657 | 0.0209 |
| | | Sonnet | short | 28 of 28 | 3.2 | 29,400 | 3,634 | 665 | 0.0211 |
| c4-A | a wrong call costs only itself, statements may be calls, `__import__`; `replaced f (-1 +3)` | Opus | short | 28 of 28 | 3.1 | 17,809 | 3,733 | 910 | 0.0436 |
| | | Opus | short-dots | 28 of 28 | 3.5 | 20,651 | 4,734 | 1,044 | 0.0536 |
| | | Sonnet | short | 28 of 28 | 3.3 | 30,363 | 3,232 | 687 | 0.0197 |
| | | Sonnet | short-dots | 27 of 28 | 3.7 | 34,582 | 3,878 | 804 | 0.0234 |

`python` wasn't run again in c3 and c4; they are compared with that of c2, up to two hours earlier. Two runs, c0-test and c0-test2, only tried the harness.

In c1, four short programs were first counted as failures. The programs were right: the harness judged them with their types, a way the agents had not used, and there the compiler refused a list of pairs in order (`bisect`, `insort`, `heappush`). That gap is closed. Judged as the agents ran them, all pass.

## What it shows

1. **The spelling alone saves almost nothing here.** In c1 the program was `9.5%` shorter and the commands `19` to `25%`, but the hint about the language and more thinking used that up: total tokens `-0.1%` and `-3.0%`.
2. **Reading by parts is what counts.** A function with all that it uses, directly or not, has `611` visible tokens on average, the whole program `2,307`. Against ordinary Python, c2 saved Opus `21.4%` of all tokens (`95%` interval `15.7` to `25.9`), `20.5%` of the output and `36.0%` of the cost. Sonnet saved `25.1%` of the cost, but wrote `14.8%` more.
3. **What a tool doesn't say costs a turn.** In c2 `b` replaced functions without a word, and Sonnet often printed the function again to be sure, or was wary of the input. In c3 `b` says `replaced f, added g`, and the hint is clearer. Sonnet's output fell from `839` to `665` tokens: `7.0%` below ordinary Python (`95%` interval `15.2%` below to `3.1%` above), with `12.7%` fewer tokens in all and `35.1%` less cost. Opus got worse, by chance or not: `14.2%` fewer tokens in all than ordinary Python, `13.6%` less output, `30.1%` less cost.
4. **It is the way of working, not the notation.** Python with the same command for its parts is as cheap as the short form or cheaper: the short form took `1.6%` (c2) and `10.7%` (c3) more tokens with Opus, `9.9%` more and `1.1%` fewer with Sonnet. BAIFAI has the command; Python has none, and an agent reads the whole file.
5. **Every gap costs a whole turn.** In c3 six of Opus's `28` runs needed more turns for such reasons: a check that calls `__import__` spoiled all other calls of the same command (`3` runs), statements given as a call were refused, a value for the check stayed in the program and had to be taken out, and one agent first asked for a function that isn't there.
6. **Repeating unchanged lines is cheaper than leaving them out.** `short-dots` adds one sentence: "In a function that you give back, `...` alone on a line stands for all lines between the old line above it and the old line below it." It took `11%` to `13%` more tokens and `15%` to `17%` more cost than the same tool without it. Agents used it in `44` of `56` runs, and in `19` of them it was refused at least once, as a changed line stood next to it and its place wasn't clear. Such a function repeats only `60` to `90` tokens of old lines. The feature is gone again.
7. **A tool must not take a mistake for something else.** The one failed run gave a new function as if it were a call. `b` ran it, showed the right values and stored nothing. Such a function goes into the program now.

With the last version (c4-A, `short`) against ordinary Python (c2-A):

| | Opus | Sonnet |
|---|---:|---:|
| all tokens | -18.8% (-25.1% to -11.3%) | -9.8% (-16.6% to -1.5%) |
| tokens that aren't read from the cache | -44.7% (-50.9% to -37.9%) | -49.4% (-55.3% to -42.9%) |
| output | -18.3% (-29.3% to -7.5%) | -4.8% (-16.1% to +6.8%) |
| cost | -38.2% (-44.0% to -31.6%) | -39.1% (-44.8% to -32.8%) |

The requests name the function to change. A request that doesn't would need a search first, for all arms.

## Reading alone (r2)

`change.py read` shows a program and asks what one call gives; nothing can be run. The `8` programs of `modules/`, two questions each, three sheets: the Python program, the short program, and only that part of the short program which the function needs, as `b FILE NAME` prints it. The short sheets begin with one sentence that explains the form.

| Against Python | Model | Right | All tokens | Output | Input + 5 x output |
|---|---|---:|---:|---:|---:|
| the whole program | Opus | 16 of 16 | -4.3% (-5.1% to -3.3%) | +8.6% (+4.2% to +13.9%) | -0.6% (-2.7% to +1.7%) |
| | Sonnet | 16 of 16 | -3.6% (-4.7% to -2.3%) | +14.4% (+9.6% to +19.7%) | +1.7% (-0.7% to +4.4%) |
| the part that is needed | Opus | 16 of 16 | -36.3% (-43.7% to -27.6%) | +14.0% (+6.0% to +27.3%) | -25.4% (-34.1% to -15.6%) |
| | Sonnet | 16 of 16 | -35.3% (-42.6% to -26.9%) | +10.8% (+5.2% to +16.4%) | -22.5% (-29.9% to -14.3%) |

Python: `16` of `16` right with both models. Reading the shorter spelling takes `9%` to `14%` more thought, which uses up what the shorter text saves. Reading only the part that matters is what pays.

In a first round (r2-dev0) the part was one answer of `b`, which ends with a list of names when much is needed. There `12` of `16` answers were right with each model, all `8` wrong ones where names were left unexplained. An agent with a shell asks for them; here the sheet now holds them.

## The last trial, on programs and tasks that nothing was tuned on: rules fixed before any of them existed

- **Tools.** The compiler, its library, `b`, `p`, the guide `docs/SHORT.md` and all wordings are those of the commit that adds this section. They stay as they are until the trial has ended.
- **Changing.** `8` new programs, made by `change.py make fresh`: four of plain functions (`invoices`, `railway`, `records`, `farm`) and four with classes (`sheet`, `store`, `tricks`, `matcher`), which no trial had so far. Up to two requests each; `modules.py` keeps a request if two solutions agree. Arms `python`, `python-parts` and `short`, side by side, two runs of each. A program whose short spelling answers differently is given as plain Python, which `b` runs too, and is counted.
- **Reading.** The same programs, two questions each, as in the section above.
- **Writing.** The `8` tasks `held2` of `trial.py`, whose topics were chosen after K1: `auction`, `garden`, `warehouse`, `payroll`, `crossword`, `hotel`, `family`, `formula`. Arms `python-write`, Python's best so far, and `short`, two runs of each.
- **Claim.** "Fewer tokens than ordinary Python" holds for a kind of work and a model if the whole `95%` interval of all tokens lies below zero and at most one run fewer is right. Output, tokens that aren't read from the cache and cost stand beside it, whatever they say. For writing, the claim also needs output not to be higher.
- **Once.** Nobody reads the programs or tasks before the trial has ended. A failed or stopped run counts, at its cost. If a claim fails, it is recorded as failed, and these programs and tasks can't confirm a later version.
- **Expected,** so that a surprise can be seen: changing about `10%` to `20%` fewer, reading by parts about `35%` fewer, writing level.
