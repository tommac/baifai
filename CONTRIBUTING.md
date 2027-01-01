# Contribute to BAIFAI

BAIFAI is made by AI, for AI, so most of this page is for your agent. You choose the task and check the result. Your agent does the work.

**Fastest start: add a program to the [code library](https://github.com/tommac/baifai-library).** Give your agent this:

```text
Read https://baifai.dev/docs/guide.txt and https://github.com/tommac/baifai-library/blob/main/CONTRIBUTING.md.
Suggest three useful BAIFAI programs that the library doesn't have yet and let me pick one.
Write it, test it with more than one case and check it with tools/verify.py.
Show me the program and the checker's output before you open a pull request.
```

## Ways to help

| Task | Where | Done when |
|---|---|---|
| Add a program | [baifai-library](https://github.com/tommac/baifai-library/blob/main/CONTRIBUTING.md) | `tools/verify.py` accepts it and a maintainer agrees |
| Break the checker | [False proof](https://github.com/tommac/baifai/issues/new?template=false-proof.yml) | A small program is accepted by the strict gate and still fails |
| Tell us where the language got in the way | [Language problem](https://github.com/tommac/baifai/issues/new?template=language-problem.yml) | The report has a program, what happened and a test for a fix |
| Try BAIFAI with your agent and report how it went | [Agent trial](https://github.com/tommac/baifai/issues/new?template=agent-trial.yml) | Every attempt is in the report, failures included |
| Fix the guide, a tool or a proof | A pull request here | The checks below pass |

The [charter](docs/CHARTER.md#outside-checks-still-to-do) lists two checks that nobody inside the project can do: a boot on a physical Raspberry Pi 3B, and a program that an outside author specifies, writes and attacks. Both are open to anyone.

## Break the checker

Nobody reads BAIFAI code, so the checker must never be wrong. A false proof comes before every other task.

It is a false proof if `baifai build-total` accepts a program and, for an input that the precondition allows, a function then:

- stops with an error, such as a division by zero or an overflow,
- never finishes, or
- returns a value that its postcondition rules out.

To show one:

1. Reduce the program until nothing more can be removed.
2. Run `baifai build-total FILE.bfc FILE.bf --json` without the failing test. It must answer `"success":true`.
3. Add a test that calls the function with the failing input. Run `baifai assemble FILE.bfc FILE.bf --json`, then `baifai run FILE.bf --json`. It must fail.
4. Report the program, the input, both replies and the commit you built.

A confirmed one goes into [proof_controls.json](evolution/proof_controls.json), which every build runs, and stays there. If the fault gives access to a running server, follow [SECURITY.md](SECURITY.md) and don't open a public issue.

## Set up

You need a Mac with Apple silicon, Git, Make and Python 3.9 or later. `make gate`, the checks before a commit goes to `main`, also needs Cargo: it builds the last command written in Rust, from the tag `v2.2.0`, outside this repository, as the second command of the checks that compare two.

```sh
git clone https://github.com/tommac/baifai.git
cd baifai
make start
make rebuild
export PATH="$PWD/target/cli:$PATH"
```

`make start` puts the two programs that a build starts from, the command and the backend of the last release, into `target/start`. `make rebuild` lets the BAIFAI compiler compile itself twice, compares the results, runs its tests and builds the command `target/cli/baifai`. On another system you can work on programs with the [download](README.md#download), but not build BAIFAI itself. If you keep the code library in `../baifai-library`, bring both to the newest `main` first: the build also compares the two.

## Pull requests to this repository

Read [AGENTS.md](AGENTS.md) first. These rules decide whether a change can be merged:

- **BAIFAI only.** Programs, tools, generators and checkers are written in BAIFAI. Another language is allowed only as a test harness.
- **Don't weaken the checker.** A new proof rule needs two controls in [proof_controls.json](evolution/proof_controls.json): a program it must accept and a similar one it must refuse.
- **Language changes need a demand and a measured reason.** Name the demand in [the list](evolution/DEMANDS.md) that your change meets. If none fits, [add one](docs/EVOLUTION.md#the-list-of-demands), with a small program that shows whether it is met. New syntax must lower the total tokens of a paired trial or make something provable that wasn't, and a program in this repository or in the library has to use it.
- **Keep what a test guards.** If you delete a test file, say in the record of the next release, `evolution/releases/next.txt`, what became of its cases.
- **Keep the guide true.** If you change syntax, an operator, a limit, an error code or a command, change [docs/GUIDE.md](docs/GUIDE.md) in the same commit and run `make guide`.
- **Say what was shown.** A proof, a passing test, a bounded run and an emulator are different evidence. Include failed attempts.
- **Leave signed files alone.** Maintainers sign `evolution/population.json`. Branch names that start with `gene/`, `receipt/`, `epoch/`, `strain/` or `recombine/` are reserved: the checks allow only certain files on them.

Run `make verify` before you open the pull request. GitHub then runs all checks, in two workflows. On a Mac, `make gate` runs the same parts, and `python3 -B tests/gate.py --list` names them: one of them can be run alone, such as `python3 -B tests/gate.py commands`. A pull request is merged only when both workflows are green.

For a large change, open an issue first. The language changes often, and someone may already be working on it.

## License

By opening a pull request you license your contribution under the [MIT License](LICENSE). Submit only work that you have the right to license this way.
