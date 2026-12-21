# Tokens per verified task

This exploratory pair of tasks measures source generation and a separate
proof response in fresh contexts, retaining history within a task. The
first task requests both byte extrema. The second requests a median of
three bytes. A task earns one success only if all its functions satisfy
the common Lean specification on every input in 0 through 255.

| Arm | Initial source | First proof | Repairs | Verified | Visible tokens per verified task |
|---|---:|---:|---:|---:|---:|
| BAIFAI | 259 | 485 | 598 | 2/2 | 671 |
| Rattle source | 300 | 475 | 0 | 2/2 | 387.5 |

These are `o200k_base` counts from [the messages](messages.json).
[Results](results.json) also include `cl100k_base`. The BAIFAI trials
required repairs for a syntax error and an unsolved proof. Each repair
was charged for the complete visible history, diagnostic prompt and answer.
Both Rattle trials passed the shared Lean check on the first proof attempt.
The two tasks used one unpinned model per arm from the same session.
The first prompt supplies most of the selector syntax. With this small
sample the proof choices drive the observed difference. It does not
establish a language ranking. No provider totals, hidden reasoning, service
framing or proof-checker CPU work are included.

## Scope of the check

BAIFAI submissions pass the rebuilt guest and strict totality. The grader
reads the actual inspected SSA. For [Rattle](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle),
a closed parser accepts only the exact u8 signatures and expressions made
of variables and nested less-than conditionals. Both translations generate
Lean propositions over bounded naturals with the submitted branches and an
independent max/min specification. Only reviewed tactic lines are accepted.
The two [translations](selectors_ir.py) are trusted. A deliberately swapped
branch must fail.

**No official Rattle or AnTT result is claimed.** The development host and
its Docker engine were ARM64. The official toolchain requires x86-64 Linux
with AVX2. Its separate ratio remains null. On a supported machine with the
pinned upstream checkout bootstrapped, the optional command adds a normal
Bazel proof build of each exact source library. This checks Rattle's default
safety obligations. Functional correctness still comes from the shared Lean
proofs. The optional integration has not been run on a supported machine.

```sh
make verified-bench-check
# Install the tokenizers as described in bench/README.md before counting.
make verified-bench
cmp bench/verified/results.json target/bench/verified/shared.json
# Optional additional official gate
target/bench-env/bin/python -B bench/verified/replay.py --rattle-checkout /path/to/rattle
```

Under `target/bench/verified`, inspect the task folders for every proof and
diagnostic, then `shared/<tokenizer>/` for plans, evidence, trials and scored
reports. The official gate writes separately and exits unsuccessfully on
a failed or unavailable build. No trial gets official credit on those paths.

## Scoring other trials

Version 2 of `baifai evolve compare` keeps the [existing matrix](../README.md)
and accepts `verified`, `failed`, `timeout`, `budget_exhausted` and
`unavailable`. A bare `passed` is invalid. Each verified task requires both
a measured generation or modification turn and a measured `proof` turn.
Count proof repairs as `repair`, retaining every earlier request. The
numerator includes all input and output from every turn including unsolved
and over-budget tasks. The denominator counts only verified tasks within
budget. A zero denominator gives null. Missing toolchains block promotion.
The scorer validates the matrix and usage shape. The grader is responsible
for the proof and evidence, and the scorer does not authenticate provider
usage. Version 1 keeps its original pass criterion.
