# Writing new programs with tools: every trial, failures included

Development topics: stock, tmpl, elect. Trials n1 (first compiler), n2, n3, n4 (prompt and compiler changed after each).

## Held-out trial nh1, 2026-12-24, third freeze

8 unseen topics, 2 repetitions, 3 models, effort low. **Not evidence that BAIFAI is cheaper than Python.** The scoring of the timed-out run was corrected after the trial, against BAIFAI: it had counted as 0 tokens.

```
no usage recorded: sonnet brief sheet 0, counted as 51229 tokens

create haiku: means per task
  arm        runs passed  turns  total tokens  not cached  output  cost USD
  brief        16     15    2.3         47114       30625   14436    0.0106
  python       16     16    4.5         60980       27367   12712    0.0096
  python-tip   16     16    2.7         57590       33938   16085    0.0118
  brief against python, total tokens: -27.0%, 95% interval -48.8% to +6.0%, lower on 6 of 8
  brief against python, not cached: +11.3%, 95% interval -1.2% to +24.3%, lower on 3 of 8
  brief against python, output: +13.5%, 95% interval +0.2% to +27.7%, lower on 2 of 8
  brief against python-tip, total tokens: -20.7%, 95% interval -40.8% to +4.5%, lower on 6 of 8
  brief against python-tip, not cached: -10.1%, 95% interval -24.1% to +4.7%, lower on 5 of 8
  brief against python-tip, output: -10.5%, 95% interval -25.0% to +4.9%, lower on 5 of 8
  python-tip against python, total tokens: -8.0%, 95% interval -36.4% to +34.5%, lower on 5 of 8
  python-tip against python, not cached: +23.8%, 95% interval +6.9% to +41.7%, lower on 2 of 8
  python-tip against python, output: +26.9%, 95% interval +8.0% to +47.0%, lower on 2 of 8

create opus: means per task
  arm        runs passed  turns  total tokens  not cached  output  cost USD
  brief        16     16    4.5         70421       17440    6286    0.2255
  python       16     16    2.8         23238       11163    4803    0.1493
  python-tip   16     16    2.0         18143        9428    3828    0.1231
  brief against python, total tokens: +56.9%, 95% interval -15.3% to +226.8%, lower on 4 of 8
  brief against python, not cached: +26.4%, 95% interval -8.0% to +82.9%, lower on 3 of 8
  brief against python, output: +8.9%, 95% interval -19.3% to +52.8%, lower on 5 of 8
  brief against python-tip, total tokens: +99.7%, 95% interval +7.0% to +331.4%, lower on 1 of 8
  brief against python-tip, not cached: +50.2%, 95% interval +8.2% to +121.6%, lower on 1 of 8
  brief against python-tip, output: +38.5%, 95% interval +3.2% to +93.1%, lower on 1 of 8
  python-tip against python, total tokens: -21.5%, 95% interval -31.9% to -11.3%, lower on 8 of 8
  python-tip against python, not cached: -15.9%, 95% interval -20.2% to -12.0%, lower on 8 of 8
  python-tip against python, output: -21.4%, 95% interval -25.7% to -17.4%, lower on 8 of 8

create sonnet: means per task
  arm        runs passed  turns  total tokens  not cached  output  cost USD
  brief        16     15    2.1         28635        7856    3087    0.0474
  python       16     16    2.6         30255        8804    3631    0.0591
  python-tip   16     16    2.0         23118        6948    2633    0.0452
  brief against python, total tokens: -7.9%, 95% interval -22.0% to +10.2%, lower on 5 of 8
  brief against python, not cached: -10.7%, 95% interval -21.5% to +3.0%, lower on 6 of 8
  brief against python, output: -15.5%, 95% interval -24.5% to -2.8%, lower on 7 of 8
  brief against python-tip, total tokens: +19.9%, 95% interval +4.3% to +42.6%, lower on 1 of 8
  brief against python-tip, not cached: +12.8%, 95% interval -0.3% to +32.0%, lower on 2 of 8
  brief against python-tip, output: +16.8%, 95% interval +5.6% to +39.5%, lower on 0 of 8
  python-tip against python, total tokens: -23.2%, 95% interval -28.3% to -16.8%, lower on 8 of 8
  python-tip against python, not cached: -20.9%, 95% interval -24.8% to -17.1%, lower on 8 of 8
  python-tip against python, output: -27.6%, 95% interval -32.6% to -22.6%, lower on 8 of 8
```

What cost BAIFAI tokens, read after the trial (so these 8 topics are development material from now on):

- query: `type(a) == type(b)` was refused (4 of 6 runs), sums over 64 bits stopped with an overflow (3 of 6).
- sheet: a stack overflow of the tool and a program that exceeded 2,000,000,000 steps (Sonnet, timed out), slow runs that Opus investigated for 8 and 15 turns.
- build: exceeded steps and random comparisons with Python by Opus (10 and 13 turns).
- conf: `1 is True` was true, a compiler fault with a wrong result. Fixed after the trial. The run counts as failed.

## Held-out trial nh2, 2026-12-24, fourth freeze

12 unseen topics, 2 repetitions, 3 models, effort low, 216 runs. **BAIFAI is not cheaper than Python for new programs.** No model shows a saving whose whole interval is below zero. Opus is dearer in BAIFAI, and that interval is wholly above zero.

Six runs recorded no usage, five of them BAIFAI. They were not stopped by the time limit. At 02:28:17 the agent of `opus-brief-regexp-1` ran `pkill -f 'baifai edit regexp.bfc' -n`. On macOS an option behind the pattern is a second pattern, so this ended every process of the user with `-n` in its command line: all other agents then running, and helper processes of other applications. The scoring fixed in advance counts such runs as failed and as costly as the dearest run of the model. That is too hard on BAIFAI here, so both ways of counting are given. The answer is the same. The six runs were not repeated. Three of them had already run for 765, 854 and 183 seconds and were not cheap ones.

As fixed in the protocol:

```
no usage recorded: opus brief jason 0, counted as 298421 tokens
no usage recorded: opus brief jason 1, counted as 298421 tokens
no usage recorded: opus brief perm 1, counted as 298421 tokens
no usage recorded: opus brief train 1, counted as 298421 tokens
no usage recorded: opus python-tip perm 1, counted as 298421 tokens
no usage recorded: sonnet brief jason 0, counted as 105112 tokens

create haiku: means per task
  arm        runs passed  turns  total tokens  not cached  output  cost USD
  brief        24     23    2.5         56636       38150   18082    0.0132
  python       24     24    4.9         75036       29845   13914    0.0106
  python-tip   24     24    2.3         47078       32687   15431    0.0113
  brief against python, total tokens: -21.5%, 95% interval -38.5% to +4.3%, lower on 10 of 12
  brief against python, not cached: +25.3%, 95% interval +15.6% to +34.9%, lower on 1 of 12
  brief against python, output: +27.0%, 95% interval +16.5% to +37.1%, lower on 1 of 12
  brief against python-tip, total tokens: +20.0%, 95% interval -5.5% to +50.5%, lower on 3 of 12
  brief against python-tip, not cached: +19.2%, 95% interval +6.2% to +33.3%, lower on 3 of 12
  brief against python-tip, output: +20.0%, 95% interval +6.7% to +34.6%, lower on 3 of 12
  python-tip against python, total tokens: -34.6%, 95% interval -48.9% to -17.4%, lower on 9 of 12
  python-tip against python, not cached: +5.1%, 95% interval -6.0% to +16.5%, lower on 4 of 12
  python-tip against python, output: +5.8%, 95% interval -5.9% to +18.3%, lower on 5 of 12

create opus: means per task
  arm        runs passed  turns  total tokens  not cached  output  cost USD
  brief        24     20    3.1         96687       22773    7506    0.1747
  python       24     24    2.9         26350       11855    5060    0.1584
  python-tip   24     23    2.1         32888       12633    4824    0.1349
  brief against python, total tokens: +107.3%, 95% interval +28.1% to +250.2%, lower on 3 of 12
  brief against python, not cached: +55.2%, 95% interval +19.9% to +107.2%, lower on 2 of 12
  brief against python, output: +28.9%, 95% interval +5.6% to +59.0%, lower on 3 of 12
  brief against python-tip, total tokens: +107.5%, 95% interval +27.1% to +260.2%, lower on 1 of 12
  brief against python-tip, not cached: +53.6%, 95% interval +20.8% to +103.9%, lower on 1 of 12
  brief against python-tip, output: +40.3%, 95% interval +17.8% to +69.8%, lower on 1 of 12
  python-tip against python, total tokens: -0.1%, 95% interval -23.8% to +54.5%, lower on 9 of 12
  python-tip against python, not cached: +1.0%, 95% interval -12.4% to +27.6%, lower on 9 of 12
  python-tip against python, output: -8.1%, 95% interval -18.9% to +10.6%, lower on 10 of 12

create sonnet: means per task
  arm        runs passed  turns  total tokens  not cached  output  cost USD
  brief        24     23    2.7         37750        9625    3844    0.0584
  python       24     24    2.5         29664        8486    3490    0.0570
  python-tip   24     24    2.1         25126        7346    2772    0.0478
  brief against python, total tokens: +16.2%, 95% interval -6.0% to +44.7%, lower on 6 of 12
  brief against python, not cached: +8.1%, 95% interval -6.5% to +25.4%, lower on 6 of 12
  brief against python, output: +4.1%, 95% interval -11.1% to +22.8%, lower on 6 of 12
  brief against python-tip, total tokens: +37.3%, 95% interval +13.1% to +70.3%, lower on 2 of 12
  brief against python-tip, not cached: +25.9%, 95% interval +9.4% to +45.9%, lower on 3 of 12
  brief against python-tip, output: +33.0%, 95% interval +14.2% to +55.8%, lower on 1 of 12
  python-tip against python, total tokens: -15.4%, 95% interval -22.4% to -8.4%, lower on 11 of 12
  python-tip against python, not cached: -14.1%, 95% interval -18.6% to -9.5%, lower on 11 of 12
  python-tip against python, output: -21.7%, 95% interval -26.7% to -16.5%, lower on 12 of 12
```

Finished runs only (chosen after the trial):

```
create haiku: means per task
  arm        runs passed  turns  total tokens  not cached  output  cost USD
  brief        24     23    2.5         56636       38150   18082    0.0132
  python       24     24    4.9         75036       29845   13914    0.0106
  python-tip   24     24    2.3         47078       32687   15431    0.0113
  brief against python, total tokens: -21.5%, 95% interval -38.5% to +4.3%, lower on 10 of 12
  brief against python, not cached: +25.3%, 95% interval +15.6% to +34.9%, lower on 1 of 12
  brief against python, output: +27.0%, 95% interval +16.5% to +37.1%, lower on 1 of 12
  brief against python-tip, total tokens: +20.0%, 95% interval -5.5% to +50.5%, lower on 3 of 12
  brief against python-tip, not cached: +19.2%, 95% interval +6.2% to +33.3%, lower on 3 of 12
  brief against python-tip, output: +20.0%, 95% interval +6.7% to +34.6%, lower on 3 of 12
  python-tip against python, total tokens: -34.6%, 95% interval -48.9% to -17.4%, lower on 9 of 12
  python-tip against python, not cached: +5.1%, 95% interval -6.0% to +16.5%, lower on 4 of 12
  python-tip against python, output: +5.8%, 95% interval -5.9% to +18.3%, lower on 5 of 12

create opus: means per task
  arm        runs passed  turns  total tokens  not cached  output  cost USD
  brief        20     20    3.8         56341       16265    5965    0.2097
  python       24     24    2.9         26350       11855    5060    0.1584
  python-tip   23     23    2.2         21343       10778    4373    0.1408
  brief against python, total tokens: +51.6%, 95% interval +3.3% to +143.0%, lower on 4 of 11
  brief against python, not cached: +31.6%, 95% interval +7.1% to +73.4%, lower on 3 of 11
  brief against python, output: +15.1%, 95% interval -3.5% to +41.9%, lower on 4 of 11
  brief against python-tip, total tokens: +81.2%, 95% interval +17.4% to +212.7%, lower on 1 of 11
  brief against python-tip, not cached: +43.8%, 95% interval +16.1% to +91.1%, lower on 1 of 11
  brief against python-tip, output: +37.2%, 95% interval +15.8% to +67.1%, lower on 1 of 11
  python-tip against python, total tokens: -16.7%, 95% interval -24.9% to -8.1%, lower on 10 of 12
  python-tip against python, not cached: -8.3%, 95% interval -13.0% to -3.8%, lower on 10 of 12
  python-tip against python, output: -15.1%, 95% interval -20.1% to -9.6%, lower on 11 of 12

create sonnet: means per task
  arm        runs passed  turns  total tokens  not cached  output  cost USD
  brief        23     23    2.8         34821        9132    3644    0.0610
  python       24     24    2.5         29664        8486    3490    0.0570
  python-tip   24     24    2.1         25126        7346    2772    0.0478
  brief against python, total tokens: +12.9%, 95% interval -7.1% to +38.9%, lower on 6 of 12
  brief against python, not cached: +6.0%, 95% interval -7.4% to +22.1%, lower on 6 of 12
  brief against python, output: +2.3%, 95% interval -12.0% to +20.0%, lower on 6 of 12
  brief against python-tip, total tokens: +33.4%, 95% interval +11.5% to +65.4%, lower on 2 of 12
  brief against python-tip, not cached: +23.4%, 95% interval +7.9% to +43.3%, lower on 3 of 12
  brief against python-tip, output: +30.7%, 95% interval +12.7% to +53.7%, lower on 1 of 12
  python-tip against python, total tokens: -15.4%, 95% interval -22.4% to -8.4%, lower on 11 of 12
  python-tip against python, not cached: -14.1%, 95% interval -18.6% to -9.5%, lower on 11 of 12
  python-tip against python, output: -21.7%, 95% interval -26.7% to -16.5%, lower on 12 of 12
```

All 67 finished BAIFAI runs but one gave right programs. The one failure is the model's own: the same source is wrong in Python too.

What cost BAIFAI tokens:

- **Integers of 64 bits**: 9 of 72 runs met an overflow, all on `jason` and `asm`, where big numbers are part of the task.
- **Slow checks**: 4 runs exceeded 2,000,000,000 steps. `regexp` and `train` cost Opus about 200,000 to 300,000 tokens a run, because it investigated the speed. One Python run of `regexp` met a slow check too.
- **Missing modules**: `datetime`, `calendar`, `json` and `decimal`. All 12 Python runs of `hotel` used `datetime`, and all 12 of `recur` used `datetime` and `calendar`. In BAIFAI the agents wrote that arithmetic themselves.
- **Checking BAIFAI against Python**: 12 of 72 runs also ran their program, or a copy, in Python.
- **Haiku** needs half as many turns with BAIFAI and so fewer tokens in total, but writes 27% more output. The same advice in Python (`python-tip`) gives the larger saving.

These 12 topics are development material from now on.

## Learning trial nl1, 2026-12-24, fifth freeze

12 unseen topics, 2 repetitions, 3 models, effort low, 288 runs. Before it, two agents per model and language practised on 8 other modules and wrote at most 300 words of notes. The `-notes` arms got those notes. **Not evidence that BAIFAI is cheaper than Python.**

- Question 1, both with notes: Haiku -27.1% (-48.5 to +2.9), Sonnet +2.1% (-9.1 to +15.7), Opus +56.0% (+11.8 to +127.0). No model shows a saving that is certain, and Opus shows a certain extra cost.
- Question 2, do notes help: no certain effect for BAIFAI in any model. For Python they saved Sonnet 14.5% (-25.8 to -1.0). For Haiku they pointed the other way in both languages.
- Practice cost (total tokens, mean of two sessions): Haiku 1,137,355 in BAIFAI and 1,167,206 in Python, Sonnet 375,260 and 265,956, Opus 271,667 and 266,596. Where notes saved anything on average, 39 to 138 programs earn it back.
- Right programs: 143 of 144 in BAIFAI, 144 of 144 in Python. The missing one is an Opus run without recorded usage. The guest compiler built all 144 BAIFAI programs exactly as the host did.

Where the extra tokens went, looked at after the trial, so a lead and not a result. In 27 of 144 BAIFAI runs the agent met something `!brief` could not do, or left no usage. Means of total tokens:

| Model | Runs that met a gap | Their mean | Other BAIFAI runs | Their mean | All Python runs |
| --- | --- | --- | --- | --- | --- |
| Haiku | 11 | 164,340 | 37 | 73,635 | 100,279 |
| Sonnet | 5 | 88,488 | 43 | 25,528 | 28,917 |
| Opus | 11 | 97,796 | 37 | 27,022 | 22,799 |

The mean of the 11 Opus runs leaves out the one without usage. The groups hold different tasks, so the last two means are not a fair comparison. Gaps: the limit of 2,000,000,000 interpreted steps (`cron`, `units`, `huff`, `deps`, `chess`), the module `fractions` (`loan`, `units`), special methods such as `__mul__`, and methods or fields of the agent's own classes that the compiler did not find, such as `.sub()` and `.args` (`units`), and a 64-bit overflow in a built program (`huff`). The notes of the practice sessions could not warn of them, because no practice module met them.

```
no usage recorded: opus brief cron 1, counted as 186940 tokens

create haiku: means per task
  arm          runs passed  turns  total tokens  not cached  output  cost USD
  brief          24     24    4.0        101824       37352   17471    0.0134
  brief-notes    24     24    3.7         87020       39029   17690    0.0136
  python         24     24    5.7         88830       30794   14340    0.0110
  python-notes   24     24    6.5        111728       36458   16233    0.0129
  brief against python, total tokens: -14.5%, 95% interval -44.3% to +35.9%, lower on 9 of 12
  brief against python, not cached: +16.3%, 95% interval +0.6% to +36.0%, lower on 3 of 12
  brief against python, output: +16.5%, 95% interval +0.9% to +36.1%, lower on 3 of 12
  brief-notes against python-notes, total tokens: -27.1%, 95% interval -48.5% to +2.9%, lower on 9 of 12
  brief-notes against python-notes, not cached: +3.7%, 95% interval -10.3% to +21.2%, lower on 6 of 12
  brief-notes against python-notes, output: +4.9%, 95% interval -10.2% to +24.5%, lower on 6 of 12
  brief-notes against python, total tokens: -4.4%, 95% interval -33.5% to +34.7%, lower on 6 of 12
  brief-notes against python, not cached: +23.1%, 95% interval +6.7% to +44.9%, lower on 3 of 12
  brief-notes against python, output: +18.8%, 95% interval +2.3% to +40.9%, lower on 3 of 12
  brief-notes against brief, total tokens: +11.8%, 95% interval -20.6% to +40.9%, lower on 2 of 12
  brief-notes against brief, not cached: +5.9%, 95% interval -3.5% to +15.8%, lower on 3 of 12
  brief-notes against brief, output: +2.0%, 95% interval -7.8% to +12.4%, lower on 4 of 12
  python-notes against python, total tokens: +31.1%, 95% interval -0.1% to +71.4%, lower on 4 of 12
  python-notes against python, not cached: +18.8%, 95% interval +5.8% to +32.2%, lower on 3 of 12
  python-notes against python, output: +13.3%, 95% interval +0.7% to +26.8%, lower on 4 of 12

create opus: means per task
  arm          runs passed  turns  total tokens  not cached  output  cost USD
  brief          24     23    3.5         50602       14602    5402    0.1705
  brief-notes    24     24    3.2         39594       14706    5085    0.1836
  python         24     24    3.0         23767       11193    4769    0.1493
  python-notes   24     24    2.2         21832       10983    4059    0.1387
  brief against python, total tokens: +49.0%, 95% interval -2.1% to +134.6%, lower on 6 of 12
  brief against python, not cached: +17.6%, 95% interval -4.5% to +49.4%, lower on 6 of 12
  brief against python, output: +5.9%, 95% interval -10.5% to +28.9%, lower on 6 of 12
  brief-notes against python-notes, total tokens: +56.0%, 95% interval +11.8% to +127.0%, lower on 3 of 12
  brief-notes against python-notes, not cached: +31.0%, 95% interval +12.8% to +55.6%, lower on 2 of 12
  brief-notes against python-notes, output: +23.0%, 95% interval +3.9% to +48.5%, lower on 3 of 12
  brief-notes against python, total tokens: +42.8%, 95% interval +14.8% to +86.1%, lower on 2 of 12
  brief-notes against python, not cached: +28.6%, 95% interval +15.5% to +47.0%, lower on 1 of 12
  brief-notes against python, output: +4.1%, 95% interval -7.2% to +19.9%, lower on 8 of 12
  brief-notes against brief, total tokens: -4.1%, 95% interval -35.6% to +39.3%, lower on 5 of 12
  brief-notes against brief, not cached: +9.3%, 95% interval -10.5% to +30.5%, lower on 3 of 12
  brief-notes against brief, output: -1.7%, 95% interval -16.8% to +13.8%, lower on 5 of 12
  python-notes against python, total tokens: -8.4%, 95% interval -22.1% to +8.7%, lower on 7 of 12
  python-notes against python, not cached: -1.9%, 95% interval -8.1% to +5.1%, lower on 6 of 12
  python-notes against python, output: -15.4%, 95% interval -21.3% to -8.7%, lower on 10 of 12

create sonnet: means per task
  arm          runs passed  turns  total tokens  not cached  output  cost USD
  brief          24     24    3.0         36946        8307    3075    0.0545
  brief-notes    24     24    2.2         27226        8886    2852    0.0545
  python         24     24    2.7         31515        8642    3515    0.0579
  python-notes   24     24    2.8         26320        8965    2731    0.0540
  brief against python, total tokens: +2.8%, 95% interval -21.1% to +42.3%, lower on 7 of 12
  brief against python, not cached: -9.2%, 95% interval -22.3% to +10.3%, lower on 9 of 12
  brief against python, output: -17.1%, 95% interval -29.6% to +1.2%, lower on 9 of 12
  brief-notes against python-notes, total tokens: +2.1%, 95% interval -9.1% to +15.7%, lower on 6 of 12
  brief-notes against python-notes, not cached: -0.3%, 95% interval -8.0% to +7.0%, lower on 7 of 12
  brief-notes against python-notes, output: +4.1%, 95% interval -2.3% to +11.2%, lower on 5 of 12
  brief-notes against python, total tokens: -12.7%, 95% interval -25.5% to +1.3%, lower on 6 of 12
  brief-notes against python, not cached: +3.0%, 95% interval -2.9% to +9.4%, lower on 5 of 12
  brief-notes against python, output: -18.8%, 95% interval -23.0% to -14.2%, lower on 11 of 12
  brief-notes against brief, total tokens: -15.1%, 95% interval -36.7% to +6.6%, lower on 5 of 12
  brief-notes against brief, not cached: +13.5%, 95% interval -6.6% to +31.7%, lower on 2 of 12
  brief-notes against brief, output: -2.1%, 95% interval -19.9% to +14.3%, lower on 5 of 12
  python-notes against python, total tokens: -14.5%, 95% interval -25.8% to -1.0%, lower on 8 of 12
  python-notes against python, not cached: +3.3%, 95% interval -5.5% to +12.1%, lower on 4 of 12
  python-notes against python, output: -22.0%, 95% interval -28.4% to -15.6%, lower on 11 of 12
```
