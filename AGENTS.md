# BAIFAI engineering rules

**By AI, for AI.** BAIFAI has one aim: to be the best language there is for AI agents to code with. Whether a person can read or follow the code, the logic or the inner workings has no weight. This applies to you, whether you work on BAIFAI, with it or in it, and to every tool built with it.

- Design what an agent would want, not what people are used to. SQL, files, shells, classes and Rust's syntax are evidence, not templates. Copy one only for a measured reason.
- State what a value is, and let the machine find the order, storage and reuse.
- Design for the strongest models and the hardest tasks. Simplify nothing for people or weaker models.
- Neither readable nor cryptic is a goal. Measure what lets agents finish more with less.
- When the language gets in your way, that is a defect in the language. Record it instead of only working around it.
- Don't move towards [Rattle](docs/CHARTER.md#how-baifai-differs-from-rattle), a Rust-like verified language. The charter says where BAIFAI differs and has to win.
- Nobody reads the code, so the checker must never be wrong. True claims, permission from outside and limits over time are not traded for anything.
- **Preserve the operator's requirements across edits.** Start from a trusted base. Never make an edit pass by narrowing inputs, weakening a result, changing a requirement through its helpers or tests, or increasing permissions or limits. A changed requirement needs a separate operator decision.
- For an operator-controlled pure edit, require the [external pin](docs/AGENT_PROTOCOL.md#pin-a-requirement-outside-the-workspace) and compare the returned policy and artifact digests. Never take a new pin from a candidate or fall back to an unpinned edit after a refusal.
- **Name the boundary of every proof.** Say which property, bytes, semantics, runtime and assumptions it covers. Missing, stale or incompatible evidence grants nothing. Keep a failing control for each lost guarantee and run `make guarantees` for changes to verification, editing or execution. Follow the [verification plan](docs/VERIFICATION.md).

The [charter](docs/CHARTER.md) has the reasons.

## Rules

- Before you read or write BAIFAI (`.bfc`, `.bfp`), read the [language guide](docs/GUIDE.md). For the short form (`.b`), read [its page](docs/SHORT.md), and [its reference](docs/SHORT_REFERENCE.md) only for programs that use more. When you change syntax, an operator, a limit, a diagnostic or a command, change the guide in the same commit. `make guide` compiles its programs and is part of `make rebuild`. The site has the guide of the newest release, so [publish it](website/README.md#the-language-guide) after each release and not before.
- Read and change long `.bfc` files in pieces: `baifai part FILE.bfc NAME` shows a declaration, what it uses and who uses it, and `baifai put FILE.bfc` takes the changed one back from stdin. It refuses if something that was read has changed in the meantime, and a mistake costs only that call.
- Follow the [charter](docs/CHARTER.md) when goals conflict. A false proof comes before every other task.
- Write new code in BAIFAI: programs, tools, generators, checkers, servers and front ends. Use another language only as a test harness, and add no other language to this repository otherwise. Where BAIFAI cannot yet do something, record a proposal in the evolution ledger instead of writing it in another language. Work in another language, such as reference programs to compare against, goes in a folder of its own outside this repository.
- Compile and rebuild BAIFAI with BAIFAI. Use the guest compiler for deliverables, Pi images, tests and benchmark submissions. Work with `target/cli/baifai`, the command written in BAIFAI. A build starts from the two programs that `toolchain/start.txt` records (`make start`), on a Mac with Apple silicon. The last command written in Rust, from the tag `v2.2.0`, is built outside the repository only as the second command of the checks that compare two (`make cross`). Fail if the guest build fails. Never substitute its output.
- Every coding iteration, including a successful one, must recommend a concrete BAIFAI language improvement. Record the observation, proposal and acceptance test in the evolution feedback ledger, as a file of its own in [evolution/ledger](evolution/ledger). Check implementation status against build evidence. Keep unsigned proposals separate from signed population changes.
- Measure token use across attempts and retain failures. Distinguish visible text from provider totals, emulation from physical hardware and partial implementations from complete ones.
- The OS, web server and database evolve too, each from its own measured needs in `evolution/products/ledger.json`. Before changing one, run `make products` and work on the need it names. Judge the result with `evolution/products/run.py PRODUCT --judge NEED` and keep rejected attempts. Repair a broken product before improving it. When no need is open, leave the product alone. Until phase 2 of the [plan](PLAN.md) has ended, only repair them, and start nothing else that the plan lets wait.
