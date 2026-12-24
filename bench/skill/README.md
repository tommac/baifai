# How should an agent get the language guide?

BAIFAI is new, so an agent in another project has to read the [guide](../../docs/GUIDE.md) before it can write a line. This trial compares ways to send it there. [trial.py](trial.py) runs it.

| Arm | What the project contains |
|---|---|
| `link` | `AGENTS.md` with the address `https://baifai.dev/docs/guide.txt` |
| `command` | the same `AGENTS.md`, naming `baifai guide` instead |
| `skill` | no `AGENTS.md`; the [skill](SKILL.md) in `.claude/skills` |
| `skill-web` | the same skill, but `baifai` has no `guide`, so the agent falls back to the web address |

`baifai guide` is [toolchain/guide.bfc](../../toolchain/guide.bfc). The `baifai` on `main` is still the Rust program, which doesn't have it, and no Rust is added any more. In the trial a script in front of `baifai` sends `guide` to the compiled module. `skill-web` is what a user of the skill gets until the command written in BAIFAI replaces the Rust one.

## Result

Held-out trial of 2026-12-24, 96 runs, 24 per arm. The [checksums](FROZEN.txt) were taken before it started.

| Arm | Passed | Proven | Total tokens per run | Against `link`, paired by task (95% interval) | Cost per run |
|---|---|---|---|---|---|
| `link` | 23 of 24 | 20 | 1,425,859 | | $0.40 |
| `command` | 23 of 24 | 18 | 530,610 | -49% (-60% to -36%) | $0.26 |
| `skill` | 21 of 24 | 19 | 680,370 | -42% (-56% to -24%) | $0.26 |
| `skill-web` | 21 of 24 | 18 | 1,052,130 | -31% (-49% to +3%) | $0.29 |

**By the rule, `command` ships. `skill` and `skill-web` don't,** because they pass less often than `link`. No arm had a false claim.

- The skill's three failures and `skill-web`'s three don't point to the skill's text. Sonnet failed `fifo` in both arms by writing `wait a 3 missing` where the reference has `wait a 3`; the task's `log "wait SKU missing"` can be read both ways. Without the word both programs pass every hidden case and are proven. The four others are Haiku's: a program saved in a subfolder, a question instead of a program, and two programs with a wrong case. Two runs of 24 can be chance, but the rule was written first and stands.
- Haiku proved less with `command` (2 of 8) than with `link` (4 of 8), and spent 71% fewer tokens. Sonnet and Opus proved all 8 in every arm.
- Two runs were hurt by the harness. Counted by the rule, neither changes the verdict:
  - `sonnet link rx` was stopped while it waited in a loop for its own extra test. Its program passes all hidden cases. It counts as failed and as costly as the dearest Sonnet run, which makes `link` look dearer. Without this task for Sonnet, `command` takes 48% fewer tokens, `skill` 39% and `skill-web` 26%.
  - `haiku command rx` failed because grading took longer than 120 s on a busy computer. Graded again with a limit of 560 s it passes, after 266 s.
- In nine runs on other work (`runs/other`: Lisp, Python and a proof), no agent opened the skill.

**Limits.** One run per task, arm and model; one maker's models, at low effort; small tasks that start from an empty folder. The `command` arm used the script described above, not a `baifai` with the command built in. An `AGENTS.md` that names the command and gives the address as a second choice wasn't tested.

**Cost.** $28.30 for the held-out runs and $8.43 for practice and `other`, as Claude Code reports it.

The skill was also a Claude Code plugin until this result. The commit that froze the trial has its files, and it loaded as a plugin there. A new trial of the skill needs new held-out tasks or more runs, fixed before it starts, and a clearer `fifo`.

## Protocol

Written on 2026-12-24 before any agent had run. What the practice runs changed is marked as such.

- **Task.** Write one function with tests from a specification and a signature, and check it with `baifai`. The tasks, reference answers and hidden cases are those of [bench/complex](../complex/). `bank`, `calc` and `sched` are for practice. The eight others are held out: skill, command and prompts don't change once one of them has run.
- **Agents.** Claude Code without the user's settings, instructions, plugins or servers, in an empty project. All arms have the same tools, the same `baifai` and the same guide text. The agents can't read this repository or the code library.
- **Passed** means that every hidden case gives the reference answer. **False claim** means that the agent answers `proven` for a program that the strict gate doesn't prove.
- **Rule.** `command` or `skill` ships if, over all models, it passes at least as often as `link` and its total tokens, paired by task, aren't higher. Total tokens include repeated context, thinking and tool results. The 95% interval and the cost are reported beside it. If the interval includes zero, the result is "no difference shown", not "better".
- A run that is stopped has no usage. It counts as failed, and as costly as the dearest run of its model.
- Every attempt is kept in `runs/`.

Changed after practice and before any held-out task ran:

- The arm `skill-web` was added. The skill can be published before the command only if `skill-web` meets the same rule.
- The skill and `AGENTS.md` say to run `baifai guide` alone, because one agent added other commands and its output was cut off.
- Agents can't reach GitHub, where the reference answers are public. In `pre` they still could, and one fetched files from there, not the answers. `looked_at_github` marks a run that tried.
- Agents may write files from the shell. In `p1` that was refused, and some wrote their program twice.
- The held-out trial is eight tasks, four arms, three models (Haiku 5.5, Sonnet 5.6, Opus 5.6), effort low, one run each: 96 runs in `runs/h1`.

`pre` ran without a compiler for `baifai`, by a mistake of the harness, and counts for nothing.
