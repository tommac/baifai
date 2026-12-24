# New programs in the short form: a trial with agents that never saw it

`bench/complex/short/trial.py` gives a fresh agent a specification that names no language, a shell and, for the short form, [docs/SHORT.md](../../docs/SHORT.md). It writes the module, checks it and says when it is done. Hidden calls then compare its answers with those that two models agreed on. Everything an agent spends is charged: learning, thinking, failed attempts and repairs. Runs are in `runs/s1` to `runs/s3`; none was removed. Two early runs were stopped by hand and not stored: the compiler was missing from their sandbox.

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
| s4-brief-guide | stopped being useful after two runs | Opus | short | 2 of 2 | 3.5 | 2,649 | 30,414 |

`python-now` is `python-tip` with the same new sentence.

## What s4 showed

- **One sentence saved more than any change of the language so far.** "Write the program at once, without a draft or a check in your head" cut the output of the short form by 22% (Opus) and 23% (Sonnet). It also cut Python's, by 20% and 16%.
- **The short form still needs 28% (Opus) and 38% (Sonnet) more output than Python with the same advice.**
- **A guide can be too short.** With a third less text agents wrote longer programs, needed more turns and failed twice, both times because `index(xs x)` built a map where Python's gives a place. `index` now means the place, and `dict` builds the map.
- **A guide can't pay for itself in one small program.** It takes about 1,700 provider tokens and is read on every turn, while the whole Python program costs about 900. Learning has to be spread over more work, or over code that is long enough to save more than that when it is read.

## What s3 showed

Compared with `python-tip` of s2, the short form still needs 33% more output tokens with Opus and 50% more with Sonnet. In s2 it was 58% and 101%. Eleven of twelve runs of s3 compiled their first program or needed one small repair, so repairs hardly count any more. Thinking and the guide remain.

**Both failed runs were the compiler's fault.** `pop(xs i)` took the first element for every `i`, without a word. The agents had written correct programs, and their own checks happened to cancel the first in line. A wrong answer without a failure is the worst defect a language can have. `tests/take_out.b` now covers taking out of lists, maps, sets and nested values. The two runs stay counted as failed.

Claude's own tokenizer favours the form more than `o200k_base` does: 1.31 to 1.44 provider tokens per visible token, against 1.40 to 1.58 for Python.
