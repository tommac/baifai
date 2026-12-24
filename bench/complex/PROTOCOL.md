# Protocol of the held-out trials

Written before any held-out program was made or shown to a model. Tuning used only the development programs (`library`, `robots`, and the tasks `bank`, `calc`, `sched`).

**Question.** Does the same work cost fewer provider tokens in BAIFAI than in Python?

| Part | Programs | Arms | Primary figure |
|---|---|---|---|
| Understanding (`large.py`, `read`) | 6 modules of about 250 lines, 4 questions each | `python`: the whole file. `brief`: `baifai view FILE NAME` | total tokens per question |
| Changing, one reply (`large.py`, `change`) | same modules, up to 2 requests each | same; the reply is only the changed functions in both arms | total tokens per request, repairs included |
| Changing, agent with tools (`agent.py`) | same requests | both agents choose what to read and how to check | total tokens per request, cached ones included |
| Writing from nothing (`run.py write --now`) | 8 tasks | `python`, `python-terse`, `brief` | total tokens per task, repairs included; `brief` counts as better only if it beats `python-terse` |

- Models: Sonnet 5.6, Haiku 5.5, Opus 5.6, effort low. Two repetitions. Every attempt is kept and counted, failures included.
- The modules are written by a model that sees only a topic from `modules.py`. It is not told about BAIFAI, views or tokens. A change request counts only if two independent solutions agree on at least four calls.
- Comparison: mean of log ratios, paired by task, with a bootstrap interval over tasks. A result counts as evidence if the whole 95% interval is below zero and at least as many answers are right.
- First-time acceptance of the modules by the frozen compiler is reported. If a module is rejected, the compiler is repaired, that is said, and the trial runs afterwards.
- `brief` source here is ordinary Python text. What `view` saves comes from the tool: the same slicer run on Python text would print the same lines. Layout alone is measured by `python-dense` in `large.py sizes`.

## Addition: writing new programs with tools

Written after the first held-out trials and before any program below existed. The first trial of writing from nothing (`runs/hw1`) went against BAIFAI: +22% Sonnet, +29% Opus, +8% Haiku. Its 8 tasks are now development material, because the compiler was changed after reading those answers.

**Question.** Does an agent that writes a new program and checks it spend fewer provider tokens in BAIFAI than in Python?

- `create.py`: a model writes a specification from a topic alone. Two models solve it separately in Python. Only calls on which both agree become hidden tests, at least 6 per task. The authors are not told about BAIFAI or tokens.
- Arms: `python` (shell, Read, Edit, Write); `python-tip` (the same, and told that one shell command can write the file and check it); `brief` (told about `baifai edit`, and charged for that text).
- `brief` against `python` answers the question. `brief` against `python-tip` says how much of it is the advice alone. Both are reported.
- First trial (`runs/nh1`): 3 development topics, 8 held-out topics, 2 repetitions, three models, effort low. Evidence is judged as above. No held-out specification is read before the compiler and prompts are frozen.

### Second held-out trial of new programs

Written after `runs/nh1` was scored and before any specification below existed. `nh1` gave no conclusive saving (total tokens: Haiku -27%, Sonnet -8%, Opus +57%, every interval includes zero). Its 8 topics and all 144 programs are development material from here on.

- Changed since: loops over strings, `pop`, slices and joins no longer cost the square of the length; deep recursion is an error, not a crash; `is`, iterators, keyword arguments and exceptions with fields behave as in Python; small classes are accepted. The prompt no longer forbids classes. The arms `python` and `python-tip` are unchanged.
- 12 new topics (`held2` in `create.py`), 2 repetitions, three models, effort low, results in `runs/nh2`.
- Answers the question: `brief` against `python`, total tokens, each model on its own. Evidence as above: the whole 95% interval below zero and at least as many programs right. Also reported: `brief` against `python-tip`, tokens that were not cached, and output.
- A run stopped after 900 seconds has no usage. It counts as failed and as costly as the dearest run of its model.
- One trial. Whatever it shows is reported, and the compiler is not changed while it runs.

### Learning trial

Written after `runs/nh2` was scored, and before any practice session or any specification below existed. `nh2` gave no saving for new programs (total tokens: Haiku -21%, Sonnet +16%, Opus +107%). Its 12 topics and 216 programs are development material from here on.

**Questions.** 1. Do agents that get notes from practice spend fewer tokens on a new program in BAIFAI than in Python, when Python had the same practice? 2. Does practice help, in each language?

- Changed in BAIFAI since `nh2`, from the causes of extra steps there: integers go on beyond 64 bits; `date`, `timedelta` in days, `monthrange`, `isleap` and `object()` exist; a float is a value that can be passed and printed but not computed with; `hex`, `bin` and `oct` keep the sign; a function that nothing calls compiles. The prompt is shorter, because it no longer has to mention 64 bits. So `brief` differs from `nh2` in two ways, and a comparison between the trials says nothing about practice.
- Practice (`learn.py`): for each model and language two sessions. One agent writes 8 modules of earlier trials, those on which agents of either language needed most steps, and may run their hidden tests (`check`). Then it writes notes of at most 300 words for others. Both languages get the same instructions, tasks and limit. The notes are used as written; what is beyond 300 words is cut off.
- Exam (`create.py`): 12 new topics (`held3`), specifications and hidden tests made as before. Arms: `python`, `python-notes`, `brief`, `brief-notes`. The notes of session 0 go into repetition 0 and those of session 1 into repetition 1, always from the same model. Three models, effort low, 288 runs, results in `runs/nl1`. The agents have no `check`.
- Answers question 1: `brief-notes` against `python-notes`, total tokens, each model on its own. Evidence as above: the whole 95% interval below zero and at least as many programs right. Also reported: `brief-notes` against `python`, both languages with against without notes (question 2), tokens that were not cached, output, and the finished runs alone.
- The notes are part of the prompt and are charged. What the practice sessions cost is reported beside the result, with the number of programs after which it is earned back, if there is a saving.
- A run without usage counts as failed and as costly as the dearest run of its model.
- Compiler, scripts, prompts and notes are frozen before the exam. No specification of the exam is read before it is over. One trial. Whatever it shows is reported.

**Between practice and exam**, written before any exam run. The practice sessions used an earlier build. What they tripped over was repaired before the freeze: `date.fromisoformat` as a value, `re.compile(...).match(...)` in one expression, `self.term` as a value, helpers that return the exception to raise, and `baifai edit` of a single method. The notes stay as they were written, so those of BAIFAI warn of three things that work by now. Both languages solved 8 of 8 modules in every session.

## What did not go as planned

- The compiler of the first freeze accepted 2 of the 6 held-out modules (`runs/first-acceptance.txt`). It was repaired for the other four and frozen again. The figures for reading and changing therefore describe programs the compiler had been fitted to, not first contact.
- `modules.py` took code out of a reply wrongly in some cases. That was fixed between the first two freezes, before any arm had run.
- In `runs/hw1` the compiler hung on two answers of Haiku to `rx`. The two answers are in `runs/hw1-hang`, the compiler was repaired and those attempts were run again.
- The single-reply trials stop a compile after 60 seconds and a test run after 120 seconds. Python has 30 seconds.
- The grader in `modules.py` changed before the third freeze. Stored answers were graded again.
- `runs/n1` to `runs/n5` are practice runs on the development topics. The prompt and the compiler changed between them. They are kept, and none of them is evidence.
- `runs/nh1`: one timed-out run without usage first counted as 0 tokens. The scoring was corrected after the trial, against BAIFAI.
- All trials use Claude models at low effort. Nothing here says how other providers behave.
- `runs/nh2`: an agent's `pkill` ended six other agents at the same moment, five of the `brief` arm and one of `python-tip`. They have no usage. The rule for them was written for runs that reach 900 seconds; it is applied as written, and the score of the finished runs is reported beside it. Agents now run in a box in which they can signal only their own programs (`BOX` in `run.py`). That changes `agent.py`, `create.py` and `run.py` after the fourth freeze, not the prompts.
- After the trials the work was moved onto a newer `main`. The checksums in `FROZEN.txt` describe the sources of each trial, not the current ones.
- Stored steps and replies had listed processes and paths of the computer. `private.py` replaced them. Usage, programs and results did not change.
- Learning trial: in a first dry run of the practice (development topics, not kept) the agents could read the repository, and one opened the hidden tests of its module after `check` had failed. Since then the box hides the repository from every agent, and `check` only passes a request to a program outside. No stored run of a held-out trial shows an agent reading the benchmark folder.
- Learning trial: `private.py` replaced three tool results of two practice sessions of Haiku by mistake. They are marked as lost. Programs, scores, notes and usage are whole.
- Learning trial: other work on the same computer kept it overloaded for part of `runs/nl1` (load 188 on 14 cores), and for some minutes checks of this project added to it. Tokens do not depend on speed, but the limit of 900 seconds does, and programs that BAIFAI interprets for minutes are nearer to it than the same programs in Python. `learn.py cost` got a second table after the freeze. It only reads results.
