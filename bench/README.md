# Token efficiency benchmark

The [project plan](../PLAN.md) makes total tokens per successful task the primary efficiency metric. This directory contains a replayable first experiment and the input format for future measurements. The scorer runs locally and has no authority to promote a strain.

## After each build

`make`, `make rebuild`, `make bootstrap` and targets that rebuild the compiler run [the replay](after_build.py) after the two guest builds agree, the compiler tests pass and the evolution checks finish. Building just the host CLI or compiling an individual program does not trigger another compiler build.

The output compares each cost with the previous local run and the newest dated [release report](../evolution/reports/). Full runs use the last complete local baseline. A changed workload, tokenizer or success cohort gets no delta. Smaller byte counts, VM step counts and visible token costs show up as improvements. Machine-dependent OS timings and memory stay in the replay log. Replaying saved submissions measures reproducibility and costs on those inputs. It makes no new model calls.

* Open `target/bench/builds/latest.md` for the table or `latest.json` for the values, guest digest, source revision, working tree status, attempt history and comparison data. Each UTC run directory retains its report and log, including on failure. A failed benchmark fails the build and preserves both prior baselines. A partial run leaves `latest-complete.json` intact.
* The portable benchmark compiles two short OS submissions with the rebuilt guest and measures the resulting binaries and VM steps across 896 checks each. The packed replay also runs on every rebuild. Install the [tokenizers](#replay-the-fixed-samples), Go, C and the [Lean toolchain](verified/README.md) for the editing, proof, OS, first-program, schema and dictionary comparisons. Only use reviewed fixtures. The native comparisons compile and run local programs.
* Run `make bench-all` once to populate the two vocabulary caches and require every suite. Ordinary builds work offline and list any missing tools, vocabularies or incompatible historical compiler pins. The explicit `-check` goals skip token scoring. CI requires the full replay, posts the table in its job summary and retains the run history as an artifact.

The [website](https://baifai.dev/reports/#changes) follows the [reviewed publication process](../website/README.md#evolution-reports). Local builds never sign a population or publish a working tree.

## Verified tasks

The [BAIFAI and Rattle comparison](verified/README.md) uses a separate version 2 matrix for proof-generating tasks. Run `make verified-bench` to score it with both tokenizers or `make verified-bench-check` to replay only the proofs. The combined `make bench` and `make bench-check` targets run both pilots and require elan with Lean 4.37.1. Run `python3 bench/pilot.py --check-only` after `make rebuild` to replay the original matrix alone.

## Dripstone against SQL

The [database comparison](dripstone/README.md) gave agents the same tasks with Dripstone's request language and with SQL on SQLite. It records accuracy and provider tokens on first attempts. Run `make dripstone-grade` to run the saved answers again and check every verdict. It calls no model, and ordinary builds do not include it.

## Pilot results

The initial prompt requested three functions in one response. They compute a median, perform signed division with a fallback, and sum a clamped arithmetic progression. The follow-up changes the sum to include only even indices. The response must replace just the changed function. The same 878 checks per language cover each version, including extreme signed integers, ties, division by zero, overflow and empty sequences.

The table counts **visible message content** with `o200k_base`. The guide is included in the prompt. The final column sums the original attempt, any repair and the retained-context edit, including replayed message text.

| Language and guide | First prompt | First answer | First attempt | Edit answer | Build and edit |
|---|---:|---:|---:|---:|---:|
| Python | 166 | 78 | 244 | 28 | 576 |
| Rust | 169 | 90 | 259 | 43 | 621 |
| Go | 177 | 91 | 268 | 37 | 633 |
| BAIFAI, brief | 211 | 107 | 318 | 40 | 736 |
| C | 174 | 137 | 311 | 57 | 739 |
| BAIFAI, full | 275 | 107 | 382 | 40 | 864 |
| BAIFAI, no initial guide | 168 | 143 | 311, failed | 40 | 1,399 |

The short guide added 43 tokens. It produced the same accepted code as the 107-token guide. With no guide the first response used incompatible syntax. Replaying that history with the compiler diagnostic and brief guide cost another 494 visible tokens, or 805 through the first successful build. On the build and edit together, the brief guide saved 14.8% over the full guide. The three-token margin over C is too small to draw conclusions.

Each initial trial had a separate context with the same task and a language-specific instruction. The BAIFAI guides were tailored to the operations needed. The brief and no-guide variants and the follow-up were exploratory. All answers were fixed before their acceptance checks. The cases were hidden from the responding agents and are now public fixtures. The three correct BAIFAI submissions and the three edit responses were identical and share files.

This small pilot used the session's default model without a pinned revision. The two encodings are alternate measurements of the same messages. Role framing, platform instructions, internal reasoning and service accounting were unavailable. Retained input is reconstructed by summing the visible message contents again on each request. No model is called during replay. [Recorded counts](pilot-results.json) include both encodings and content hashes. The [prompts](prompts.json), [answers](answers/) and [edits](edits.json) are available for inspection.

## Replay the fixed samples

Use Python 3.9+, a C17 compiler, Rust and Go 1.21+. Run from the checkout root. `make bench-check` checks the programs without the tokenizer dependency. This compiles and executes the reviewed native fixtures on the host. Never replace them with untrusted submissions. A future live harness needs isolated grading.

```sh
make bench-check
python3 -m venv target/bench-env
target/bench-env/bin/python -m pip install -r bench/requirements.txt
make bench
cmp bench/pilot-results.json target/bench/pilot.json
```

The first tokenization downloads the two public vocabulary files into `target/tokenizer-cache` unless already cached. Subsequent runs can work offline. Only the vocabularies require a fetch. The pilot computes all counts locally. Use `python3 bench/pilot.py --prompt baifai-brief` for the initial prompt or `python3 bench/pilot.py --seed 514 --check-only` for new test inputs.

The pilot regenerates four retrospective plan, trial and report sets below `target/bench/{o200k_base,cl100k_base}/{fresh,retained}/`. The seed controls the test inputs. Changing it rechecks the same answers. It does not constitute an independent model trial.

```sh
dir=target/bench/o200k_base/retained
target/release/baifai evolve compare "$dir/plan.json" "$dir/results.json" --json --pretty
```

## Run a paired comparison

For a prospective experiment, freeze the plan before generating answers. Use one model revision, tokenizer and context policy per plan. The first arm is the baseline. Arms may represent different languages, compiler versions, gene selections or guide variants. Give every arm the same task IDs, seeds, oracle and token budget. Use a new plan for each changed setting.

The generated `plan.json` and `results.json` above are complete input examples. For a study with actual usage data, set the following fields before collecting results.

| Plan field | Meaning |
|---|---|
| `version`, `meter` | Version 1. Use `provider_usage` for complete per-request usage or `visible_text` for reconstructed text only |
| `model`, `tokenizer`, `context` | Exact model and encoding identifiers, with `fresh` or `retained` |
| `controls_sha256` | Digest of the fixed prompts, guides, evaluator, hidden tests, starting artifacts, allowed tools, resource limits and sampling settings |
| `arms`, `tasks`, `seeds` | Ordered array of objects with `id` and `revision`, ordered task IDs and integer seeds |
| `budget_tokens` | Maximum inclusive input plus output tokens per arm, task and seed, including every retry |
| `population_sha256` | Optional signed manifest digest. Supply the matching `--population PATH` when pinned |

Results are a JSON array with exactly one record per arm, task and seed. A record contains `plan_sha256` over the exact plan file bytes including the final newline, `arm`, `task`, `seed`, `outcome`, `evidence_sha256` and `turns`. Use a distinct evidence digest for every provider trial over the archived request IDs, usage, response and independent grader result. Keep those underlying records private. The command checks digest shape and plan agreement. It cannot authenticate provider usage, verify precommit timing or establish the truth of an evaluator's claims.

- Record one turn per request. Use `phase` of `learning`, `generation`, `repair` or `modification` with inclusive `input_tokens` and `output_tokens`. Include tool feedback and all prior context actually submitted. Count every model call once, including delegated work.
- Optional `cached_input_tokens` and `reasoning_tokens` are subsets of input and output. The report leaves their totals null if any turn lacks the breakdown. `guide_tokens` assigns part of that turn's input to learning. Do not also count the same guide as a standalone learning turn.
- Outcomes are `passed`, `failed`, `timeout` and `budget_exhausted`. An over-budget pass becomes a failure. Preserve all consumed tokens. Missing usage makes an experiment incomplete. Do not substitute zero or drop an unfavorable trial.
- The main ratio includes failed work. Zero successes gives a null ratio. Paired savings compare only cases solved by both arms. Lost and gained tasks are listed independently. `lower_cost_for_review` requires provider usage, no lost tasks, lower cost on matched successes and fewer tokens per success across the whole suite. This flag is descriptive and carries no statistical or voting authority.

In a retained session, keep tasks in plan order within each seed. Charge initial learning to the first task and charge all repeated context where it occurs. For independent behavior estimates, also run fresh contexts and rotate order across separately frozen plans.

## Larger programs, in BAIFAI and in Python

[The token trials on complex tasks](complex/README.md) compare reading, changing and writing whole programs, with every attempt kept. They need no signed plan and change no population.

## Tokens to the first verified program

[The plan](first.json) and [oracle](first.py) were frozen before collecting the two [attempt histories](first/). Each fresh session received only the task, a newline and the guide. Both used the same model family and supplied the same answer. The provider build and usage totals were unavailable. This targets lack of prior session context. Pretraining familiarity cannot be excluded.

Each of the two sessions used 59 visible input tokens, including the 13-token guide, and 20 output tokens. The guest compiled the submitted function, the verifier proved totality and the result matched 256 boundary pairs including signed overflow. These tests check behavior on that finite set. They do not prove the mathematical specification over all i64 pairs. The two identical successes give a median and total per success of 79 tokens.

Run `make targets`. The first-program harness charges every visible request and answer, including repeated history and diagnostic text on retry. Its budget is per session. Keep unsuccessful sessions, including timeouts with empty responses, when adding reviewed transcripts. When all fail, both median and aggregate tokens per success are null. Record different task and model cohorts separately. Use fresh prompts and hold out new cases before drawing conclusions about learning or language rankings.
