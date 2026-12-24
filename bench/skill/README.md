# How should an agent get the language guide?

BAIFAI is new, so an agent in another project has to read the [guide](../../docs/GUIDE.md) before it can write a line. This trial compares ways to send it there. [trial.py](trial.py) runs it.

| Arm | What the project contains |
|---|---|
| `link` | `AGENTS.md` with the address `https://baifai.dev/docs/guide.txt` |
| `command` | the same `AGENTS.md`, naming `baifai guide` instead |
| `skill` | no `AGENTS.md`; the [skill](../../plugins/baifai/skills/baifai/SKILL.md) in `.claude/skills` |
| `skill-web` | the same skill, but `baifai` has no `guide`, so the agent falls back to the web address |

`baifai guide` is [toolchain/guide.bfc](../../toolchain/guide.bfc). The `baifai` on `main` is still the Rust program, which doesn't have it, and no Rust is added any more. In the trial a script in front of `baifai` sends `guide` to the compiled module. `skill-web` is what a user of the skill gets until the command written in BAIFAI replaces the Rust one.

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
