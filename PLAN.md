# BAIFAI development plan

## Primary objective

Minimize the number of model tokens required to deliver working, verified software. Count everything consumed on the way to a correct result. A shorter answer that fails more often can be more expensive.

**Tokens per successful task = sum of input and output tokens across all attempts ÷ number of tasks passed.** Use a fixed suite and fixed per-task budget. Report success rate alongside cost. A run with no successes has no finite score.

A candidate that loses a previously solved task requires investigation even if the ratio improves. Keep compiler reproducibility, verification soundness, runtime safety and resource budgets as separate acceptance criteria. Human readability has no weight.

## 1. Establish the baseline

- [x] Run the same fresh coding task in BAIFAI, Python, C, Rust and Go. Compare a full guide, a short guide and no guide for BAIFAI.
- [x] Preserve the failed attempt, repeat with compiler feedback, then measure a change to existing code in retained context.
- [x] Check the original and modified programs against the same edge cases and generated inputs. Count the visible messages with two tokenizers.
- [x] Add a read-only comparison command for a fixed matrix of models' usage records, including retries and failures. Keep visible text measurements separate from provider totals.

The [pilot](bench/README.md) found that showing a short BAIFAI guide up front saved 128 visible tokens across creation and editing compared with the full guide. Python still needed 160 fewer visible tokens than the short-guide BAIFAI run. This is a single small experiment. The next study must measure full usage before changing evolution weights.

## 2. Measure real agent sessions

- [x] Reconcile per-request usage with an independent export and evaluator outcomes in the [offline importer](bench/PROVIDER_USAGE.md). Synthetic tests cover missing, repeated and inconsistent records.

- [ ] Freeze the task set, expected behavior, language versions, starter artifacts, test oracle, tools, environment, per-task budgets and model settings before collecting results. Keep hidden acceptance cases out of agent workspaces. Store a hash of the controls and commit the plan before running a study.
- [ ] Capture provider-reported usage on every request, including retries, tools and delegated calls. Retain request IDs and evaluator evidence privately. Reconcile counts with an independent usage export. Flag missing data. Never treat unreported reasoning as free.
- [ ] For each model and tokenizer, run separate fresh and retained-context studies. Balance task order across seeds and share each order across languages. Start each language in a clean context. Measure onboarding, first successful build, repair, modification and cumulative cost after 1, 5, 10 and 20 tasks.
- [ ] Expand beyond arithmetic to parsing, string and collection transforms, state machines, graphs, error handling, changing an API, fixing a supplied bug and compiler maintenance. Include both writing new programs and patching an existing binary.
- [ ] Run multiple independent trials under the same resource policy. Report per-task success, paired changes in cost, uncertainty across tasks and the point at which learning cost is recovered, if any. Publish no superiority claim from the pilot.

## 3. Evolve the language against the benchmark

- [ ] Compare the current compiler against one candidate change per experiment. Start with shorter signatures, a minimal machine-readable instruction guide, compact diagnostics and smaller edits through typed holes. Measure each separately so an improvement can be attributed to its cause.
- [ ] Use disjoint development and held-out suites. Reserve a second unseen suite for release decisions and rotate it as tasks become known. Record compiler and guide revisions separately.
- [ ] Require no lost tasks, no weaker proof coverage, no new resource violations and a repeatable improvement in tokens per success. Repeat seeded and source-only bootstrap checks. Require new compiler generations to agree byte for byte.
- [ ] Define an authenticated, versioned record for matched experiments and independent replay before permitting the results to affect selection. Keep historical signatures valid and avoid counting the existing wire-size proxy twice.

## 4. Continue compiler work

- [x] Check [178 control flow proofs](docs/COMPILER_SAFETY.md) in two implementations. Replay the malformed type arena on every rebuilt guest.
- [x] Add [failure minimization and replay](docs/FAILURES.md), per-VM logical heap limits and shared text and raw output limits.
- [x] Build the [scalar compact subset](docs/GUEST_COMPACT.md) through the guest. Cross-check the resulting programs against host lowering.
- [x] Exercise [deterministic binary64, wider multiplication and byte output](docs/NATIVE.md) via explicit host imports.
- [ ] Prove semantic preservation and check binary identity independently.
- [ ] Extend guest lowering to collections, generics, nested branches and the parser itself. Move verification and resource enforcement into an independently executable guest.
- [ ] Standardize binary instruction tags, guest interpreter behavior and proofs for native operations. Preserve all archived v2 binaries and evidence.

## 5. BAIFAI OS

- [x] Compile and rebuild with BAIFAI. Audit signed feedback and exercise each pinned gene in separate build profiles.
- [x] Run the [two-model five-language pilot](bench/os/README.md) and compare short signatures on fresh trials.
- [x] Run [the Pi 3B image](os/README.md) in CPU emulation. Reassemble the native kernel twice, compare it with the reference, reject damaged code, recover a failed task and replace its worker after exhaustive testing.
- [x] Generate local evolution drafts linked to the guest-built OS and [iteration evidence](evolution/OS_ITERATIONS.md).
- [ ] Qualify the firmware and peripherals on a physical Pi 3B. Measure complete-board boot time, energy and RAM.
- [ ] Add a persistent block driver, recovery after real power loss, checked page ownership, process isolation and an external network stack. Test full subsystems under concurrent traces and injected failures.
- [ ] Move general BAIFAI source lowering and compiler execution onto the target. Validate authenticated boot, upgrade and rollback before retaining a kernel across resets.
- [ ] Repeat the competition with held-out programming problems, provider totals and repair budgets.
