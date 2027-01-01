# BAIFAI development plan

The [charter](docs/CHARTER.md) ranks the goals. True claims, permission from outside and limits over time are never traded, and [code that proves itself](docs/CHARTER.md#the-top-priority-code-that-proves-itself) is the top priority. This plan says what comes next, how each step is judged and when an idea is given up. It replaces the earlier one since 25 December 2026.

## First priority

**Self-verification and self-proof govern every phase.** Steps 3.1 through 3.4 and 3.6 have first claim on engineering time and compute. Keep false-proof repairs, externally imposed authority and limits above all other work. The [current evidence and next obligations](docs/VERIFICATION.md#self-proof-checks) determine what to prove next. The two cost comparisons below measure progress separately.

**Adamant verification comes before expansion.** A byte-identical build establishes reproducibility of the image alone. Hold new work, including A2 additions, until the [TLS capacity failure](https://github.com/tommac/adamant/actions/runs/53147755855/job/164579766477) has repeated passing idle and capacity replays on the same image and a full passing verification run. Preserve the failed case. Report emulation and physical runs separately.

## Aim

**The lowest cost for a program that provably keeps a contract someone else has set, and still keeps it after many changes.** Beside it, a place among the five languages in which agents finish ordinary programs for the least.

There are two boards, and they are never blended.

**Board 1, ordinary programs: the top five.** Small programs from a request in words, with hidden tests, by authors who have hardly worked on BAIFAI. It holds when all three are true:

- At least 100 fresh tasks, three runs each, models of four makers named beforehand, against Python, JavaScript, TypeScript, Go, Rust, Java and C++, and against MoonBit, Blood and Rattle without its proofs. The cost is the ratio to Python per task, then the geometric mean, failed runs included. BAIFAI is fifth or better, its middle value is at or below Python's and the upper end of the 95% interval is below 1.06.
- In a fork of [gungnir](https://github.com/GustavoWidman/gungnir) in which nothing else changes, BAIFAI is fifth or better on the study's own index in at least 80% of resamples. Compiler, library and guide are frozen first, and nothing is added for one of its tasks.
- Someone without a stake has repeated both.

**Board 2, programs that keep a contract: first.** An outsider writes each contract in words, with a program that tests it, before knowing what any language can prove. At least half say what the result must be. Then the requirements change, three times at first, later ten. A version counts when the hidden tests pass and the language's own strict check proves the contract for every input, with nothing assumed. BAIFAI also has to pass a second checker. The number is the whole bill divided by the versions that count. It is won when BAIFAI is the cheapest of all that prove, the whole interval is below the next one, no smaller share is solved, and a stranger has repeated it.

The cost is the provider's whole bill for all attempts, divided by the finished tasks. Visible text, provider totals and list prices are kept apart. All attempts are listed, the lost ones too. The [machine-readable budgets](evolution/targets.json) and [dated reports](https://baifai.dev/reports/) go on.

## How the work runs

- Nothing new starts before 0.1 is closed. The phases run in order with one exception, in force since 1 January 2027: self-proved code comes first. Steps 3.1 to 3.4 and 3.6 start now and wait neither for phase 2 nor for test B. Steps 2.1 to 2.3 go on beside them, and where both need the same file, machine or budget, phase 3 gets it. The rest of 2.4 and 2.5 come after 3.4. Every step's *done when* is its test. It is written before the work and kept with its result.
- Every step leaves its entry in the [ledger](evolution/ITERATIONS.md), a file of its own in [evolution/ledger](evolution/ledger), and changes the [guide](docs/GUIDE.md) in the same commit.
- Trials, reference programs and rivals' programs stay outside this repository.
- Each toolchain file has one owner at a time. The core compiler is changed only for the faults of 0.4 and for 3.6.
- Follow [the verification plan](docs/VERIFICATION.md) within these phases. The operator sets the requirements before editing. A change cannot count as a success by dropping one. Keep compiler, interpreter and native evidence separate.

## Phase 0: nothing false, nothing lost

Each fault is first stored as a control that fails, then repaired.

- [x] **0.1 No verdict from outside the run.** A program called `z3` on the path, a stored check or a stored proof could make the command certify a wrong program. A solver may now propose a failing input and never decides, and no command reads or writes such stores.
- [x] **0.2 No confirmed edit gets lost.** Two processes that wrote the same module overwrote each other, and both were told yes. Each now locks a file of its own beside the module, reads the module again, compares, writes and lets go. This holds for `commit`, `patch`, `verify --write-certs`, and `save` and `fork` in `serve`. 20 processes that mix them, with 5 edits each in 10 rounds, leave 1,000 of 1,000 edits.
- [x] **0.3 A permission covers the act itself.** `--guard net=@may` proved that a function asked, not that it then did what it asked about. Until permissions are data (3.4), the operator names the one function in which the effect may stand, by its content id. Native programs get only what was granted when they were built.
- [ ] **0.4 No wrong answer without a word.** Numbers above 64 bits, Python that means something else in the short form, faulty strict programs that pass in silence, native programs that print raw memory, contracts lost on the way to WebAssembly, an old output file after a refused build, and deep nesting: each must be right, or a clear refusal, in the same words by both commands, and `526` written-down sessions hold it (`make silent-check`). The short form's cases stand in `bench/complex/short/tests`.

  Reopened December 31. The public 2.3.0 is affected: `? True == False` passes in an ordinary run, and `check` accepts wrong assertions about aliases, defaults, generator order, chained comparisons, `is`, and which failure comes first. Under an operator's pin it also reports the approved tests as passed when a tested name has been given other code ([details](evolution/ledger/2026-12-31-names-keep-tested-code.md)). Until a release holds the repairs, a passed test of 2.3.0 in the short form and a pinned edit of 2.3.0 need a second look. A passing recorded session is insufficient evidence for those cases. Run the paired short checks ([order](tests/short_order.py), [once](tests/short_once.py)) via the standalone suite, and the [caller test](tests/guarantee_callers.py) under `make guarantees`, and retain the [failed attempts](evolution/ledger/2026-12-31-consumer-order.md). Close only after the affected revisions pass the full local and hosted gates and a clean release repeats the controls. A lowering refusal earns no typed completion. Extend the [source tracking controls](evolution/ledger/2026-12-31-alias-completeness.md) through removals, copies, search bounds and writes via another name. Also compare the typed display and the message matched by the assertion.

- [x] **0.5 A release with all of this.** Release 2.2.0 (`f703ab5`) has 0.1 to 0.4. The library's proofs ran again with both commands, the one written in BAIFAI and the one in Rust: `1,105` programs, `1,000` of them proven, and the `8,954` generated ones, all proven. All program ids stay the same: the downloads of 2.0.1, 2.1.0 and 2.2.0 for Macs with Apple silicon give the ids that the library's commit `cfab56e` records.

## Phase 1: a gate, and four cheap tests

As part of 1.1, `silent-check` runs `make self-proof`, `make guarantees` and `make guarantees-faults` on the rebuilt command. The library gate also runs `make guarantees-coverage`. Keep refusals, replay counterexamples and check the exact artifact named by each successful strict build. The local mutation and recovery tests leave the independent fault trial, release rollback and interpreter proof open.

- [ ] **1.1 One gate before GitHub's `main`, and a way back.** It checks the ids and proofs of the whole library, every proof control, every stored right program with its answers, every stored refusal, and both native backends. Each short-form program says which version of the meaning it was written for, or is of the first one, and a compiler refuses any other than its own; when a stored program that ran gives something else, the gate passes only with a new number or as a repair of a wrong answer. `make gate` runs all of this side by side and leaves a receipt for the tree, a hook refuses a push to `main` without one, and GitHub builds the command for Linux on Linux and replays the written-down sessions there. *Done when* 30 faults of ten kinds, planted by someone else, never reach `main`, and one planted bad change has been undone.
- [ ] **1.2 A trial bench that can't fool us.** The agent reaches only its own provider. Tasks, models, runs and the way of averaging are fixed by hash before the first run. Hidden tests notice at least 90% of the planted faults that change an answer. *Done when* Python against Python gives an interval that contains 1 and is no wider than 4% either way, and a probe finds no hidden test, key or network.
- [ ] **1.3 Four tests, each able to end an idea.**
  - **A. What do new programs cost** on 24 unseen tasks, with models of three makers? Up to 1.15 times Python: phase 2 in full. Above 1.5 times: only what board 2 needs as well.
  - **B. Do proofs catch what tests miss?** Run B alongside 2.2 and get its answer before 2.3 ends. Each of 40 Python tasks has an independently written contract, hostile inputs, the agent's own tests and three changes. Count runs where the agent reports success but the program still fails with the contract checked on every answer. A stop partway through counts as a failure.
    - **Go** if at least 8 of 160 runs fail that way and BAIFAI's strict form can state the full contracts for at least half of those failures and reject the corresponding wrong programs.
    - **Stop** if at most two runs fail that way and a repeat with programs over 500 lines also finds at most two. Then board 2 loses its point, and 3.5 is dropped.
    - Otherwise the result is inconclusive.

    B decides about the comparison with rivals and what may be claimed about cost. It doesn't decide whether code has to prove itself: 3.1 to 3.4 and 3.6 go on in every case.
  - **C. Does a proven promise replace reading?** It has to make changes at least 20% cheaper than today's view of a function and than signatures alone. If not, contracts carry no claim about cost.
  - **D. Can the small checker also limit steps and memory?** Half of the functions get a limit at most 100 times too high.
- [ ] **1.4 `part` and `put` for our own source.** `part` shows a function, what it uses and who uses it. `put` replaces it and refuses if something that was read has moved. Both are in the command written in BAIFAI, and what was shown goes back without a changed byte. Replaying 30 changes with the 5f6e7bf guest cost 1,669,211 of 2,876,201 characters and missed 34 of 379 touched lines. The former 20 excluded two seven-line guide declarations. Four examples round-tripped exactly. Even with hindsight, the best zero-miss replay tried so far took 55.33%, so the step stays open. [Replay limits](evolution/ledger/2026-12-30-recover-the-full-read-set.md). *Done when* writing back what was shown gives the same bytes for every `.bfc` file in `examples/`, and a replay of 30 past changes misses no touched line with at most half of the characters agents read then.
- [ ] **1.5 People without a stake** write contracts, tasks and speed tests, and repeat both boards.

## Phase 2: the top five

- [ ] **2.1 One command, one reply.** The short form moves into `baifai FILE`. It applies every repair that has exactly one answer and can't change a result, reports all faults at once with the next step, runs the file's tests, and says what "safe" leaves out. *Done when* 95% of 240 first programs on 40 new topics run, as many changes come out right as with Python, no repair changes a right result, and the median answer takes less than a second.
- [ ] **2.2 Most programs get types, and with them the proof.** A small checker answers first. *Done when* two thirds of 240 first programs on 40 new topics, and 85% of the finished ones, have types and are at least checked.
- [ ] **2.3 Programs read and write, and strangers can run them.** Standard input, arguments, big and fractional numbers with types, and one offline download for Linux and macOS. *Done when* a fresh agent finishes a task on a clean Linux machine without network, Python or Rust.
- [ ] **2.4 At most 1.5 times Go's time.** Finish maps and lists first. Further speed work waits for 3.4. *Done when* twelve small programs chosen by someone else reach it in the geometric mean, none above 4 times, with at most 3 times Go's memory.
- [ ] **2.5 Measure, then let strangers measure.** We stop after two rounds that miss the goal, or if programs still take more than twice Go's time by then.

## Phase 3: the cheapest proven programs

Under 3.1 and 3.2, prove two separate results. Show that the independent checker is sound, and show that the interpreter implements the semantics it checks. The [division model test](tests/guarantee_model.py) connects the exact body to a Lean result. Next connect the actual loader and interpreter transitions, then the compiler's byte encoders. Count an entry only when its entire path meets the [acceptance tests](docs/VERIFICATION.md).

- [ ] **3.1 The small checker decides, and Lean proves it right.** It shares no code with today's verifiers, which only propose. *Done when* Lean accepts, for the very program that decides, that what it accepts never crashes and always ends. We stop adding rules at 2,000 lines, and it never gets a search.
- [ ] **3.2 Contracts in the short form, and a prover that can do them.** Someone else's contract lies in a file that the agent can't change, and its id is part of the verdict. *Done when* at least 80 of 100 true contracts pass without a helper condition, and none of 100 false ones. An extension that doesn't unlock at least three is dropped.
- [ ] **3.3 Contracts are tested before they are trusted.** One that allows two results for one input is refused unless the freedom is declared.
- [ ] **3.4 Permissions and limits come from outside, as data:** effect, targets, limit and period. The gate proves that every act stays inside, over any sequence of calls, and the runtime holds the same limits.
- [ ] **3.5 The comparison with rivals.** Unless B says **stop**, begin with six tasks and two changes per task against every board 2 rival, including Bend 2. The steps before this one don't wait for it. Use the same contracts, hidden tests and budget for each language. After 3.1 through 3.4, run a second pilot on twelve tasks. If we lose it, repair and run a third. We stop when both pilots after 3.4 are lost.
- [ ] **3.6 BAIFAI proves itself.** Run `make self-proof` on each toolchain change. Require the same named proof obligations and independent replay, then extend the [lookup rule](verification/lookup.bfc) to the next compiler paths. *Done when* the small checker and core compiler prove every required result and the gate rejects a dropped proof or weaker requirement. Establish interpreter and backend refinement separately before claiming end-to-end correctness.

## Phase 4: the cheapest programs that live

- [ ] **4.1 Check only what a change touches, within a second.** Reasons of proofs are kept and replayed. A kept verdict alone never counts.
- [ ] **4.2 A change says what it changes.** The old and the new version run on recorded calls, and the reply is one line. *Done when* 160 of 200 planted changes are named within two seconds.
- [ ] **4.3 `part` shows promises instead of bodies,** if test C said yes.
- [ ] **4.4 Two, then four agents on one program,** against one agent restarted in fresh sessions with the same tokens. We stop if two bring no gain.
- [ ] **4.5 The comparison over ten changes.** Python gets the same tool for parts. If that wipes out the gain, the gain belongs to the tool, and we say so.

## Phase 5: others confirm it and use it

- [ ] **5.1** An operator without a stake repeats both boards on a model released after the rules were published.
- [ ] **5.2** The library grows only if tasks find something in it that fits.
- [ ] **5.3** A public set of refused programs with their repairs.
- [ ] **5.4** MCP with the same operations as the command, for agents without a shell.
- [ ] **5.5** One BAIFAI program does one unattended job in public for 30 days, with every stop in a public log.

## Delivery checks for the next independent trial

An agent should be able to change one named result without reading unrelated code or renegotiating the original task. The unit of cost is a finished change that survives independent checks. Human readability gets zero weight. First place requires a repeatable advantage on both boards. The top-five ordinary-program bar remains an intermediate milestone.

### Release and recovery

1. Record the source tree and both parents for every integration. Archive unmerged branches and compare the paths each introduces. Each item gets a source, reproducer, owner, status and next decision. Treat the release tag, installed executable, running image and searchable pages as separate observations.
2. Keep one refusing test for each lost guarantee. Check the original externally approved base, preserve all protected names, test helpers and limits, then verify the output digest before using it. A permitted edit must accept the same external policy on a following no-op. Run `make guarantees guarantees-faults` and the pinned library replay. Distinguish a refutation, an unproven claim, an execution limit and a failed test.
3. Use two matching guest builds and the full local gate. Require both GitHub workflows for the candidate commit. Record every skipped hardware or container check. A later code change invalidates the earlier result. Keep the last working binaries and image available until independent readback succeeds.
4. Publish the guide only after its release. Compare the offline help, manifest, search, catalog, both text indexes and MCP results with the same source revision. Check the challenge page and every incoming link. A six-file update cannot refresh the compiled catalog. Test the full image with the companion pages and preserve the storage reserve.
5. Roll back on lost proofs, changed requirements, lost writes, wrong releases or broken discovery. Never replace an operator pin with one obtained from a failed candidate.

### Language work in order

| Step | Trial | Pass condition |
|---|---|---|
| First use | Build every source profile. Keep the original study prompt frozen. Exercise one missing field among fourteen and six independent faults spanning syntax, types, proofs and tests. | Every source profile builds. Name a field only when unique. Keep the coordinates and full evidence. Count how many independent faults survive the first reply and how many round trips remain. |
| Entry context | Compare ordinary parts, one complete part and the whole module on every recorded call. Include cycles, aliases, orders of evaluation, top-level effects and an edit between reads. | Same answers and effects. Reject changed sources and incomplete writes. Count omissions, retries, output and failures. A smaller first view wins when it already suffices. |
| Typed entries | Record source and view digests, named roots and the exact boundary. Check dynamic siblings, reachable unknown calls, updates through aliases and stale helpers. | A reachable unknown dependency cannot earn credit. No outer test, contract or effect can vanish. Accept the experiment only if it improves independent coverage. Retain full-file refusal as the control. |
| Typed outcomes | Distinguish lowering, assertions, generated calls, limits and proof. Run correct, incorrect and exhausted cases from the same source. | No written assertions means absent. A failed check or limit cannot issue a success receipt. Exploratory calls alone cannot prove an intended answer. |
| Speed | Replay slow proofs with identical source, compiler, controls and budget. Measure keyed updates, allocation and copying with the same output checks as Go. | Log timeouts and slow cases as well as means. Apply the twelve-program bar of 2.4 before making a speed claim. |
| Agent edits | Test fresh and restarted Codex and Claude Code sessions on unseen repairs. Include a changed helper, a competing editor and a request requiring a separate operator decision. | Compare accepted edits, attempts, costs and high-percentile latency per model. A lower token count cannot compensate for a lost requirement. |

Use the regression programs in [tests](tests/) for development. Preserve independent tasks for evaluation. Repeat the entry measurements after each group of changes. A diagnostic that adds tokens needs a measured saving on the next complete edit.

### Operating system and tools

Keep the [hold below](#what-waits) and its one exception. Each product starts with its own measured need, a control that fails on the old bytes and an independent judge. Keep rejected attempts. Never transfer a proof across runtime boundaries merely because the source is shared.

| Owner | Evidence to collect before the next change | Next qualifying result |
|---|---|---|
| Adamant | Keep one register of full proposal IDs, aliases, accepted criteria and failed attempts across branches. Reconcile renumberings without collapsing distinct acceptance tests. | Identity and conserved budgets on Parley and browser, orders with receipts, trial and adoption, handoff, then ARM64. Repeat authorization failures, restart and recovery on each target. Measure physical hardware separately. |
| Pi kernel | Reproduce the idle-services baseline and retain the failed cost model. | Reconsider the native choice operation only when it meets the measured step target and preserves calls, fairness and bounds. |
| Dripstone | Reconcile the exact candidate bytes with the last admitted storage source. Keep a history of acknowledged writes and committed groups. | Prove or demonstrate the promised persistence level with failure injection and reopen tests. Process termination alone gives no power-loss guarantee. |
| Beacon | Identify the serving binary for each site and benchmark. Verify the discovery image and baseline size per representation. | Judge compression first, then connection reuse. Check identity and compressed bodies, cache variation, entity tags, errors and interleaved requests. |
| Parley and MCP | Freeze the tool and resource inventory per endpoint, including version, permitted effects and authentication boundary. | Replay initialization, list, search and fetch, stale revisions and refused writes. Require full approval and artifact identity before exposing a command that edits. |
| bfz | Replay the strict codec counterexamples separately from file tests. Compare every tuned kernel with the plain implementation. | Preserve all round trips and damaged-stream controls. Establish entry reachability for every counterexample. Report peak memory, size and time by file class with a frozen comparison. |

### Dependencies between Adamant and BAIFAI

Use [separate language and OS decisions](docs/EVOLUTION.md#adamant-and-the-language). The [hold below](#what-waits) applies to everything but the assigned A2 work that it names. Use prior operating systems, including Plan 9, as sources of experiments. Linux compatibility and human readability carry zero weight. The interface that serves people need not determine the kernel. Test even the persistent task abstraction against competing designs under the same operator requirements. Write new components in BAIFAI and replace inherited assembly and foreign tools with independently checked implementations on the path to a self-hosted build.

The local product ledger covers the Raspberry Pi kernel. [Adamant](https://github.com/tommac/adamant) owns the cloud OS ledger in `evolution/ledger.json`. Follow its PLAN.md and docs/EVOLUTION.md. Its process must meet or exceed BAIFAI’s. Keep failures and evaluate against the trusted predecessor. Require separate approval for any signed population change, OS acceptance and operation of a machine. An unsuccessful replay reopens the need with its counterexample.

| Dependency | Evidence that would justify adoption |
|---|---|
| Persistent tasks, handoff and restoration | Exercise 3.2 to 3.4. Replay revoked parents, obsolete assignments, pending orders and restored snapshots against the original external authority. No child can amplify a grant. Repeated calls conserve the budget. |
| Native Parley requests | Revisit the unsigned BFC-NATIVE-BYTES-019 request. Compare the AArch64 service and hosted replies byte for byte on the original non-storage workload. Exhaust a bounded request arena, require a typed error and a working next request, then verify unchanged memory use across 10,000 requests. |
| Review of private trials | Exercise 4.1 to 4.4 and BFC-REVIEW-FIELDS-001 on the exact trial and artifact. Reject a swapped evidence kind or a stale trial before evaluation. Recheck affected dependencies before adoption. |
| Building and distributing software | Rebuild the isolated guest and OS twice. Compare one node with three on the same workload. Record a 30-day synthetic endurance run separately from the public unattended job in 5.5. |

### Training and adoption

- Pin a downloadable core with license, exact toolchain, expected results, machine-readable proof scope and reproducible examples. Track generated programs separately. Deduplicate by source, structure and transformation family before splitting. Keep blind tasks and their siblings out of training.
- Package positive examples beside minimal refusals, repairs, effect boundaries and full revision histories. Preserve wrong answers that passed weak specifications. Verify clean installation, restart and the cost of the first correct edit in each client.
- Compare a plain model with the same model using retrieval, tools and a documented adapter. Hold prompts, tasks, budgets and checkpoints fixed. Report solved share, hidden failures, all visible retries, provider totals when available and cost per accepted edit.
- Keep practice unranked. Require a frozen independent round and a reproducible rerun before listing a ranked score. Require a data revision, training recipe, checkpoint and evaluation before claiming training. Publish only approved claims with dates and reproduction instructions.

## What waits

Work to make BAIFAI known may start once 2.3 passes. Publication and outreach still need separate approval.

Once the verification hold clears, the assigned Adamant A2 work continues in its own workstream on durable task identity, authority, conserved budgets, orders with receipts, private trials and their adoption, handoff, and recovery after a restart. The OS and the language may record new needs at any time. A language change that A2 asks for still takes its place in the phases and passes the gate.

While B is unresolved the following work stays paused. If B says **go**, it waits until the second pilot of 3.5 is complete. Otherwise it waits until phase 2 ends.

Other new features for Adamant, new features for Beacon and Dripstone, more speed for Dripstone, the compiler on Adamant, more backends, shorter spellings, proofs of today's large verifiers, more library programs, and the jobs of the [signed population](docs/EVOLUTION.md) all wait. Repairs go on everywhere, and so does what has a date. Values that are stated instead of computed step by step ([results](bench/complex/RESULTS-derived.md)) stay in Dripstone: on programs that aren't about related data they saved almost nothing more.

Nobody says "correct" for what the gate accepts, or "cheaper than Python" before an unseen trial shows it.
