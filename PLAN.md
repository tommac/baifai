# BAIFAI development plan

The [charter](docs/CHARTER.md) ranks the goals. True claims, permission from outside and limits over time are never traded. This plan says what comes next, how each step is judged and when an idea is given up. It replaces the earlier one since 25 December 2026.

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

- The phases follow this order with one exception. If test B says go, phase 3 precedes 2.5 and the remainder of 2.4. Nothing new starts before 0.1 is closed. Every step's *done when* is its test. It is written before the work and kept with its result.
- Every step leaves its entry in the [ledger](evolution/ITERATIONS.md), a file of its own in [evolution/ledger](evolution/ledger), and changes the [guide](docs/GUIDE.md) in the same commit.
- Trials, reference programs and rivals' programs stay outside this repository.
- Each toolchain file has one owner at a time. The core compiler is changed only for the faults of 0.4.

## Phase 0: nothing false, nothing lost

Each fault is first stored as a control that fails, then repaired.

- [x] **0.1 No verdict from outside the run.** A program called `z3` on the path, a stored check or a stored proof could make the command certify a wrong program. A solver may now propose a failing input and never decides, and no command reads or writes such stores.
- [x] **0.2 No confirmed edit gets lost.** Two processes that wrote the same module overwrote each other, and both were told yes. Each now locks a file of its own beside the module, reads the module again, compares, writes and lets go. This holds for `commit`, `patch`, `verify --write-certs`, and `save` and `fork` in `serve`. 20 processes that mix them, with 5 edits each in 10 rounds, leave 1,000 of 1,000 edits.
- [x] **0.3 A permission covers the act itself.** `--guard net=@may` proved that a function asked, not that it then did what it asked about. Until permissions are data (3.4), the operator names the one function in which the effect may stand, by its content id. Native programs get only what was granted when they were built.
- [x] **0.4 No wrong answer without a word.** Numbers above 64 bits, Python that means something else in the short form, faulty strict programs that pass in silence, native programs that print raw memory, contracts lost on the way to WebAssembly, an old output file after a refused build, and deep nesting: each is now right, or a clear refusal, in the same words by both commands, and `526` written-down sessions hold it (`make silent-check`). The short form's cases stand in `bench/complex/short/tests`.
- [x] **0.5 A release with all of this.** Release 2.2.0 (`f703ab5`) has 0.1 to 0.4. The library's proofs ran again with both commands, the one written in BAIFAI and the one in Rust: `1,105` programs, `1,000` of them proven, and the `8,954` generated ones, all proven. All program ids stay the same: the downloads of 2.0.1, 2.1.0 and 2.2.0 for Macs with Apple silicon give the ids that the library's commit `cfab56e` records.

## Phase 1: a gate, and four cheap tests

- [ ] **1.1 One gate before GitHub's `main`, and a way back.** It checks the ids and proofs of the whole library, every proof control, every stored right program with its answers, every stored refusal, and both native backends. Each short-form program says which version of the meaning it was written for, or is of the first one, and a compiler refuses any other than its own; when a stored program that ran gives something else, the gate passes only with a new number or as a repair of a wrong answer. `make gate` runs all of this side by side and leaves a receipt for the tree, a hook refuses a push to `main` without one, and GitHub builds the command for Linux on Linux and replays the written-down sessions there. *Done when* 30 faults of ten kinds, planted by someone else, never reach `main`, and one planted bad change has been undone.
- [ ] **1.2 A trial bench that can't fool us.** The agent reaches only its own provider. Tasks, models, runs and the way of averaging are fixed by hash before the first run. Hidden tests notice at least 90% of the planted faults that change an answer. *Done when* Python against Python gives an interval that contains 1 and is no wider than 4% either way, and a probe finds no hidden test, key or network.
- [ ] **1.3 Four tests, each able to end an idea.**
  - **A. What do new programs cost** on 24 unseen tasks, with models of three makers? Up to 1.15 times Python: phase 2 in full. Above 1.5 times: only what board 2 needs as well.
  - **B. Do proofs catch what tests miss?** 40 tasks with a contract by someone else, hostile input and three changes each, written in Python with its own tests. Decide before 2.3 ends. Go when at least 8 of 160 runs report success despite failing the operator after checking the contract on every answer, and the strict form can express at least half of those contracts and refuses the wrong programs. Two or fewer, confirmed on larger programs, end the case for board 2. Until resolved, keep the result open.
  - **C. Does a proven promise replace reading?** It has to make changes at least 20% cheaper than today's view of a function and than signatures alone. If not, contracts carry no claim about cost.
  - **D. Can the small checker also limit steps and memory?** Half of the functions get a limit at most 100 times too high.
- [ ] **1.4 `part` and `put` for our own source.** `part` shows a function, what it uses and who uses it. `put` replaces it and refuses if something that was read has moved. Both are in the command written in BAIFAI, and what was shown goes back without a changed byte. In the replay readers still took 58% of the characters and missed 20 of 379 touched lines, so the step stays open. *Done when* writing back what was shown gives the same bytes for every `.bfc` file in `examples/`, and a replay of 30 past changes misses no touched line with at most half of the characters agents read then.
- [ ] **1.5 People without a stake** write contracts, tasks and speed tests, and repeat both boards.

## Phase 2: the top five

- [ ] **2.1 One command, one reply.** The short form moves into `baifai FILE`. It applies every repair that has exactly one answer and can't change a result, reports all faults at once with the next step, runs the file's tests, and says what "safe" leaves out. *Done when* 95% of 240 first programs on 40 new topics run, as many changes come out right as with Python, no repair changes a right result, and the median answer takes less than a second.
- [ ] **2.2 Most programs get types, and with them the proof.** A small checker answers first. *Done when* two thirds of 240 first programs on 40 new topics, and 85% of the finished ones, have types and are at least checked.
- [ ] **2.3 Programs read and write, and strangers can run them.** Standard input, arguments, big and fractional numbers with types, and one offline download for Linux and macOS. *Done when* a fresh agent finishes a task on a clean Linux machine without network, Python or Rust.
- [ ] **2.4 At most 1.5 times Go's time.** Maps and lists first. The rest waits for test B. *Done when* twelve small programs chosen by someone else reach it in the geometric mean, none above 4 times, with at most 3 times Go's memory.
- [ ] **2.5 Measure, then let strangers measure.** We stop after two rounds that miss the goal, or if programs still take more than twice Go's time by then.

## Phase 3: the cheapest proven programs

- [ ] **3.1 The small checker decides, and Lean proves it right.** It shares no code with today's verifiers, which only propose. *Done when* Lean accepts, for the very program that decides, that what it accepts never crashes and always ends. We stop adding rules at 2,000 lines, and it never gets a search.
- [ ] **3.2 Contracts in the short form, and a prover that can do them.** Someone else's contract lies in a file that the agent can't change, and its id is part of the verdict. *Done when* at least 80 of 100 true contracts pass without a helper condition, and none of 100 false ones. An extension that doesn't unlock at least three is dropped.
- [ ] **3.3 Contracts are tested before they are trusted.** One that allows two results for one input is refused unless the freedom is declared.
- [ ] **3.4 Permissions and limits come from outside, as data:** effect, targets, limit and period. The gate proves that every act stays inside, over any sequence of calls, and the runtime holds the same limits.
- [ ] **3.5 The comparison with rivals.** Include Bend 2 among board 2 rivals and in the first pilot. Pilots first. We stop when both pilots after 3.4 are lost.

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

## Adamant and the language

Adamant asks what operating system agents would choose. Use Plan 9 to generate experiments. Linux compatibility carries zero weight. A Linux host for compiler tests creates no requirement for the OS. Build Adamant in BAIFAI, including the path to a self-hosted build. Keep native interfaces open to replacement by measured alternatives.

| When Adamant encounters a limit | BAIFAI work and acceptance |
|---|---|
| Persistent tasks and handoffs | Exercise 3.2 to 3.4 on independently pinned effects. Include revoked parents, old assignments, pending orders and restored snapshots. A child cannot amplify the grant. |
| Bounded native services | Evaluate the recorded `BFC-NATIVE-BYTES-019` proposal with an explicit request arena, typed results, exhaustion and reuse. Require a matching guest build, negative controls and separate ARM64 evidence. |
| Private trials and adoption | Exercise 4.1 to 4.4. Recheck affected dependencies and the exact tested artifact before adoption. A stale version must fail even when its previous checks passed. |
| Native software development and distribution | Rebuild the isolated guest and OS twice. Compare one node with three on the same workload. A 30-day synthetic exercise supplies evidence only for its stated scope. The public job in 5.5 retains its own test. |

Follow [the shared evolution rules](docs/EVOLUTION.md#adamant-and-the-language). A language improvement needs independent proof and replay in BAIFAI and a measured gain on Adamant. Either side may reject it. Preserve all earlier acceptance criteria, external pins, stop rules and permission boundaries.

## What waits

The assigned Adamant A2 work on durable task identity, authority, budgets, orders, private trials and handoff proceeds in its own workstream. The OS and language may record new needs now. A proposed language change still follows the compiler’s sequence and gates.

For everything else below, wait until the second pilot of 3.5 if test B says go, or the end of phase 2 otherwise. Keep unresolved work paused while the test is open. Awareness work can start after 2.3.

The pause covers other new features for Adamant, Beacon and Dripstone, more speed for Dripstone, the compiler on Adamant, more backends, shorter spellings, proofs of today's large verifiers, more library programs and the jobs of the [signed population](docs/EVOLUTION.md). Repairs go on everywhere, and so does what has a date. Values that are stated instead of computed step by step ([results](bench/complex/RESULTS-derived.md)) stay in Dripstone: on programs that aren't about related data they saved almost nothing more.

Nobody says "correct" for what the gate accepts, or "cheaper than Python" before an unseen trial shows it.
