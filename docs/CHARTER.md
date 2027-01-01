# BAIFAI charter

**By AI, for AI.** BAIFAI is the language an AI agent would make for itself. It has one aim: to be the best language there is for AI agents to code with, above all on the hardest work. It should feel like a natural extension of the agent.

**Nobody has to be able to read it.** Whether a person can follow the code, the logic or the inner workings has no weight in any decision. That holds for the language and for everything made with it: compiler, operating system, database, web server and tools.

This is the direction Tom Maciejewski set on 24 December 2026. It applies to every agent that works on BAIFAI, with BAIFAI or in BAIFAI.

## The top priority: code that proves itself

**Code that doesn't prove itself will not survive.** When agents write the code and nobody reads it, a proof is the only reason left to trust it. So BAIFAI has to be a self-proved language before it is anything else. Tom Maciejewski set this priority on 1 January 2027. It has two halves, and neither is enough alone.

1. **Every program proves itself.** The source states what must hold, the machine finds the proof, and the artifact carries it, so that another machine can check it from the bytes. A program without a complete proof is a draft. It may run, and it is called unproven.
2. **The language proves itself.** The checker, the compiler, the interpreter and the backends are BAIFAI programs, and the same rule holds for them.

What follows from it:

- **Proof goes first.** Work that lets more code be proven, or makes a proof rest on less, comes before lower cost, speed, size and new features.
- **Self-proved doesn't mean that a program vouches for itself.** The requirement comes from outside, and the program can't influence the checker that judges it. A wrong checker would accept itself as well, so the one that decides is small, of its own design, and proven right by a system outside BAIFAI.
- **Safe isn't enough.** A function that never crashes can still give the wrong answer. Count a program as self-proved only when it states the result that it owes and that result is proven.
- **Never prove more by asking less.** A narrower input, a weaker result or an assumption that nobody checks doesn't raise the count.
- **A form that can't be proven has no future here.** A new form brings the rule that proves it. An old one gets such a rule or goes.

## How to decide

Ask what an agent needs to get the work done, and build that.

- **Human solutions are evidence, not templates.** SQL, files and folders, shells, classes, package managers, text logs and Rust's syntax answer human limits. Before you build something that has a human counterpart, write down what the agent needs from it and design from that. Copying the counterpart needs a measured reason.
- **Say what, not how.** A program states a value, a relationship, a limit or an effect once. The machine finds the order, the storage and the reuse. Loops, indexes and state passed along by hand are work the language should take over.
- **One way of working everywhere.** The same statements should reach memory, disk, network and machine. A second language for data, builds, configuration or proofs is a defect.
- **Full control when the agent wants it.** Anything an agent can state and the checker accepts is allowed, down to the single instruction. An agent that has to work around the language has found a defect in the language. Record it.
- **Design for the strongest models and the hardest tasks.** Never simplify a form for weaker models or for people. As models improve, take away what holds them back.
- **Natural means measured.** Readable isn't better, and unreadable isn't better either. What counts is whether agents finish more with less. A familiar word stays if agents do better with it and goes if they don't.
- **Evolve from use.** Every task shows where the language cost too much. Turn that into a proposal with a test, keep what wins and retire what loses. No form is safe because it is old.

## What is never traded

Since nobody reads the code, the checker is its only reader. These three hold whatever the gain, the top priority included, and the earlier one wins. A false proof is worse than no proof.

1. **A claim must hold.** "Proven" covers every input that the stated precondition allows. One false proof is a release blocker. Fix it before any new feature and keep the program that showed it.
2. **Authority comes from outside the program.** An agent can't grant itself a permission. The operator names the only functions that may act, by their content, and an action anywhere else doesn't build.
3. **Limits hold over time.** A budget, quota or rate must hold for a sequence of any length, not only for one step.

People say what the work is for, what it may do and what it may cost. They never have to approve code by reading it.

## Guarantees survive edits

An agent can replace an implementation. Only the operator can change what must hold. Keep the starting requirements outside the proposed edit, including the allowed inputs, required results, definitions they depend on, permitted actions and limits. A proof of a weaker requirement cannot discharge the original one. Keep the original tests and judge changes to requirements separately.

For every required entry point, the agent should be able to ask what still holds, what was lost and which input or missing proof explains the loss. A repair must preserve the requirement. One confirmed false acceptance blocks release. Keep the smallest failing example in the gate.

Every claim has a boundary. Distinguish a test, a bounded check, a proof of a contract, validation of one translation and a proof about execution on a particular runtime. State the artifacts and assumptions. Recheck evidence after changes to anything it depends on. An unknown result cannot satisfy a required guarantee.

The [verification plan](VERIFICATION.md) records what the command enforces today and what remains to be proved.

## What everything else is judged by

1. **How much proves itself.** The share of finished programs, and of BAIFAI's own functions, that state their result and have it proven for every allowed input.
2. **Cost per finished task, on hard tasks.** Count every token: learning, reading, failed attempts and repairs. The [plan](../PLAN.md) sets the targets.
3. **Speed and size.**

## How BAIFAI differs from Rattle

[Rattle](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56) is Anthropic's verified language. It is described as "Rust-like", and one of its open questions is how to make contracts legible to people. BAIFAI goes the other way.

| | Rattle | BAIFAI | Where BAIFAI stands |
|---|---|---|---|
| Made for | Programmers who know Rust, and AI models | AI agents only | The source still follows human habits: functions, folds and state passed along |
| A program is | Files in a crate, with folders for specifications and proofs | A graph of definitions addressed by content. An agent asks for one and changes one | Works: `query`, `holes`, `patch`, `eval_candidates` |
| Work is described by | Statements, ownership and borrowing | What a value is and what it comes from | Only in Dripstone. [Three programs](../bench/complex/RESULTS-derived.md) take 64% to 74% less text than in Python |
| Proofs | A second language, AnTT, for what its tactics can't prove | No proof text. The gate finds the proof or says unproven | Works, but proves far less than Rattle can |
| Time and permission | Makes no claims about running time, memory use or side channels. Effects have separate mechanisms | Budgets over any sequence, and permission before an action, checked by the gate | Works for folds and recursion. Memory and running time aren't covered |
| Data and machine | A process on x86-64 Linux | Its own database, web server and operating system, reached by agents directly | Working, experimental, and not yet one language |
| Change | A research preview that isn't maintained | Evolves from measured use | The [protocol](EVOLUTION.md) runs. Most proposals are still open |

- **Don't race Rattle where it is strong.** It proves programs down to machine code, has a verified optimizing compiler and most of Mathlib. BAIFAI has to win on the cost of finished work, control over what agents may do, and how fast the language improves. Proof comes first here too, but in BAIFAI's own way: no proof text, a small checker that decides, and requirements set from outside.
- **Don't borrow its shape.** No ownership syntax, crates or proof language. Its facts and techniques are free to learn from, if they win a measurement.
- **The advantage isn't proven yet.** In a [pilot with two tasks](../bench/verified/README.md) Rattle's source needed fewer tokens per verified task (387.5 against 671), BAIFAI's own source takes [117% more than Python](../bench/complex/RESULTS-own-language.md), and two held-out trials with 20 tasks didn't make new programs cheaper to write ([ledger](../evolution/ITERATIONS.md)). Claim an advantage only for what has been measured on tasks held back from the author, with learning and failures counted.

## Rules

- **Say what was shown.** A proof, a bounded run, a passing test and an emulator are different evidence. Never report one as another. "Unproven" is an acceptable answer.
- **Attack the checker.** Change programs that it accepts, one part at a time, and run each accepted variant. Plant faults in the checker itself and confirm that something notices. Keep every false proof in [proof_controls.json](../evolution/proof_controls.json).
- **Test the tests.** `baifai faults` lists the faults that no test notices. A passing test only counts for what it would catch.
- **A failed proof grants nothing.** A timeout, an exhausted budget or an unknown construct ends as unproven.
- **Prefer BAIFAI to the host.** Each check that moves from Rust into BAIFAI shrinks what must be trusted. Until BAIFAI has a checker of its own design, others look at its proofs: the last Rust command, of version 2.2.0, which stays outside this repository, and for small functions [an exact judge](VERIFICATION.md#who-judges-the-prover), which decides where the two differ.
- **New syntax needs a measured gain.** It must lower the total tokens of a paired trial, or make something provable that wasn't.

The [signed population rules](EVOLUTION.md) stay as they are. This charter ranks goals. It doesn't change a signature, quorum or safety floor.

## Where it stands

State of 26 December 2026, the first two rows of 1 January 2027.

| Promise | Shown | Missing |
|---|---|---|
| Programs that prove themselves | 1,000 of the library's 1,105 programs pass the strict check: for every input that they allow they never crash and always end ([frozen results](VERIFICATION.md#frozen-library-results)). | None of the library's 2,860 named functions states the result that it owes, so none counts as self-proved yet. |
| A language that proves itself | The [self-proof checks](VERIFICATION.md#self-proof-checks) reproduce the compiler, strictly prove safety for 146 of 181 functions in a closed subset and check external result evidence for 60 with Lean replay. | The whole compiler has seven direct refusals and 28 blocked callers. Its image has no result contracts. General checker soundness and runtime refinement remain open. |
| Best for agents | Statements that say what a value is take 64% to 74% less text than Python for 18 functions about related data, with the same answers. They run in Dripstone. | The same in BAIFAI's own source, which takes more than Python today, and a trial with fresh agents. |
| Limits over time | A spending cap over any list of payments is proven for a fold, a recursion over the list and a counted recursion. | Mutual recursion, conditions on every element of a list, and loops written as blocks. |
| Permission before action | With `--guard net=ID`, a program builds only if nothing but the functions that the operator names by their content performs the effect. A native program gets only what it was granted when it was built. | [Adamant](https://github.com/tommac/adamant) doesn't use it yet. Someone still has to read the named functions. The permission should be stated as data that the gate can check. |
| Effects under proof | Functions that read files, use the clock or send data can pass the strict gate for any answer from outside. | Whether the outside system did what it reported. |
| A checker that holds | The two verifiers, the one in BAIFAI and the last one in Rust (version 2.2.0, built outside this repository for the gate), judge the 128 programs with a known verdict alike: 89 refused, 39 accepted. The smallest program of every false proof that is found goes in there. Source text without effect, such as a comparison whose result is thrown away, is refused or named. | The BAIFAI verifier is a port of the Rust one, so a mistake in an idea would be in both. An exact judge in the tests sees such a mistake in small functions over numbers only. One search-free rule has an independent kernel test. A complete independent deciding checker remains open. |
| Tests that notice faults | `baifai faults` plants operator, constant and branch faults. | Faults that need two changes at once, or a missing requirement. |
| Outside evidence | AWS Graviton hardware ran the OS and the web server. | A boot on a physical Raspberry Pi 3B, and a program specified and written by someone outside the project. |

## Outside checks still to do

The author of a checker is a poor judge of it. Neither check can be done from inside the repository.

- **A physical Pi 3B boot.** It needs the board, a spare card and a 3.3 V serial adapter. Build the image with `make os-card` and follow [First boot](../os/README.md#first-boot-on-a-pi-3-model-b). It passes if `os/pi3/console.py` prints `PASS`. Record the board revision, the image digest and the raw serial log, including failed boots.
- **A program from an outside author.** Someone who hasn't worked on BAIFAI picks a task with a limit or a permission in it, and writes the requirement and hidden tests before seeing a solution. They write the program with the public documentation only. Count attempts, tokens and refusals. Then they plant ten faults of their own choice. It passes if the strict gate accepts the program, the hidden tests pass and no fault that breaks the requirement is accepted. Publish the result either way.
