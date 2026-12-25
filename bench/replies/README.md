# Do agents need fewer attempts with the replies of the new command?

The `baifai` command written in BAIFAI gives other replies than the Rust one when it refuses a program. It says why a proof is missing and what to change, in at most 4,096 bytes. The verdicts are the same. [trial.py](trial.py) lets agents write programs with one or the other.

| Arm | The agent's `baifai` |
|---|---|
| `old` | `target/release/baifai`, in Rust |
| `new` | `target/cli/baifai`, in BAIFAI |

## Protocol

Written on 2026-12-25, before any held-out task had run.

- **Task.** Write one function of a module in BAIFAI, with tests, so that the strict gate accepts the file. The modules are those of [bench/complex/short/tasks](../complex/short/tasks), with their specifications unchanged. The answers of the hidden calls are those on which programs of two models, written in Python, agreed.
- **Held out** are 16 functions: the second and third of each of the eight modules that were held out there. Three functions of the other modules were for practice: 18 runs, in `runs/practice`. They showed that a refused build and the `run` behind it had counted twice, which the definition below corrects. The new replies were tuned on programs that agents wrote for the tasks of [bench/complex](../complex/) and [bench/skill](../skill/). None of these modules was among them. Trials of the short form have used them, but there the agents saw none of these replies.
- **Agents.** Claude Code without the user's settings, instructions, plugins or servers, in an empty project whose `AGENTS.md` names `baifai guide` and `baifai build-total`. Both arms have the same guide, compiler and tools. The agents can't read this repository, the code library or GitHub. Haiku 5.5, Sonnet 5.6 and Opus 5.6, effort low.
- **Size.** 16 tasks, 2 arms, 3 models, two runs each: 192 runs. Both arms of a task start together, so that they meet the same load. Nobody looks at the score before all runs are done, and no runs are added after that.
- **Refusal.** A version of the file that a check refuses (`build-total`, `assemble`, `check`, `verify`, `run`) before `build-total` first accepts the task's file. Several checks of one version count once, because agents chain `build-total` with `run`, and the second fails for want of a file. A script in front of `baifai` keeps every call; the transcript isn't used.
- **Measure.** Refusals per accepted file: all refusals of an arm, divided by the files that the gate accepts at the end. A run that never succeeds adds its refusals and no file.
- **Rule.** The new replies save attempts if the 95% interval of the difference lies below zero, and cost attempts if it lies above. Otherwise no difference is shown. The interval comes from 10,000 draws of tasks, with all models and both arms of a task together.
- Reported beside it, by the same method: refusals for want of a proof, tokens, cost and bytes of replies per accepted file. Also how many files are accepted and how many answer all hidden calls.
- A run that is stopped after 40 minutes has no usage. It counts as costly as the dearest run of its model. A run that the service ends with an error is kept as `.error-N` and started again.
- Every run is kept in `runs/`, with each file that was checked, as the change from the one before.
