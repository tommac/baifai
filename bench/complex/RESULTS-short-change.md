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
