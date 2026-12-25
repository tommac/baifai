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

## Results

Scored once, on 2026-12-25, after all 192 runs. No run was stopped or repeated.

**No difference in attempts is shown.** Agents had 4.76 refusals per accepted file with the new replies and 6.01 with the old ones. That is 20.8% fewer, but the interval reaches from 41.7% fewer to 4.4% more. 96 of the 120 refusals saved come from one task, `brackets.evaluate`. Ten tasks had fewer with the new replies and six had more.

| Per accepted file | old | new | difference | 95% interval |
|---|---|---|---|---|
| **Refusals** | 6.01 | 4.76 | −20.8% | −41.7% to +4.4% |
| Refusals for want of a proof | 1.14 | 0.46 | −59.6% | −84.7% to +8.1% |
| Total tokens | 903,499 | 560,599 | −38.0% | −58.0% to −10.3% |
| Output tokens | 24,085 | 21,288 | −11.6% | −24.6% to +0.9% |
| Cost in USD | 0.272 | 0.247 | −9.3% | −18.3% to −0.9% |
| Bytes of replies | 37,941 | 14,624 | −61.5% | −82.0% to −37.3% |

Agents spend fewer tokens with the new replies. That comes from Haiku, whose runs are the longest. The rule above is about all models together, so the rows for one model are only a hint:

| Model | Refusals, old and new | difference | Total tokens, old and new | difference |
|---|---|---|---|---|
| Haiku 5.5 | 11.53, 7.34 | −36.3% (−59.2% to −2.1%) | 2,203,278, 1,171,487 | −46.8% (−67.1% to −14.6%) |
| Sonnet 5.6 | 4.44, 4.53 | +2.1% (−24.5% to +36.1%) | 306,108, 288,242 | −5.8% (−24.0% to +17.7%) |
| Opus 5.6 | 2.06, 2.41 | +16.7% (−17.9% to +61.2%) | 201,111, 222,068 | +10.4% (−6.5% to +30.1%) |

The gate accepted all 192 files in the end. All hidden calls were right in 96 of 96 files with the old replies and in 95 of 96 with the new ones. In the other, Haiku's `parking.log` gave a wrong answer to one of three calls.

**What is left.** Looked at after the score: the first error of a refused version was `E_COMPACT_SYNTAX` in 405 of 577 cases with the old replies and in 380 of 457 with the new ones. The new command says the same as the old one there. 613 of the 733 different syntax errors in the transcripts are one closing bracket too many. Better reasons for missing proofs can't change that, and Opus never lacked a proof here.

**Limits.** Three models of one maker, effort low, and one kind of task: a single function of a small module. The new command was the one of commit 6276f3e. Later commits gave it a memory limit and a second assembler; the answers in [tests/replies.txt](../../tests/replies.txt) that it had then are unchanged.
