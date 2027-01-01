# Building BAIFAI with BAIFAI

The maintained compiler is [compiler/compiler.bf2.json](../compiler/compiler.bf2.json). Its instructions implement the JSON parser, type interning, symbolic linking, recursive component ordering, content hashing, binary encoder and decoder, static checks and a register interpreter. The compiler accepts core flat SSA JSON and produces a portable BAIFAI v2 binary.

## Native Linux deployment

[Beacon](../native/linux/) uses the self-built guest to compile its policy and Linux service loop. The native backend translates their checked bytecode ahead of time and links a freestanding Linux executable with C value and operating system primitives. No compiler or interpreter is needed to serve the site. This backend covers a restricted profile. The development toolchain and proofs below remain separate.

## Standalone VM

`make standalone` builds the [BAIFAI interpreter](../native/standalone/) and core compiler with Python and Go. It produces a native driver for trusted core modules and a separate restricted Beacon executable. The new path checks byte identity with the maintained compiler. The rest of this page covers the `baifai` command, its proof engine and the evolution checks.

## Reproduce a build

Run from the checkout root on a Mac with Apple silicon, with Python 3.9+, Make and `cmp`. `make start` downloads [the two programs that a build starts from](#the-program-that-starts-a-build).

```sh
make start
make rebuild
make verify
```

| Pass | Compiler | Input | Output |
|---|---|---|---|
| Stage 0 → 1 | [Second assembler](#the-second-assembler) | Compiler source | First executable BAIFAI compiler |
| Stage 1 → 2 | Stage 1 | Same source bytes | Second compiler |
| Stage 2 → 3 | Stage 2 | Same source bytes | Third compiler |

`make bootstrap` checks **Stage 1 = Stage 2 = Stage 3** with direct byte comparisons. A mismatch reports both digests and the first differing offset. The driver checks compiler entrypoint signatures, disallows holes and effects, and runs the compiler's internal tests. Stage 2 checks its own program ID and decodes and re-encodes itself. It must also compile `core`, `io`, `holes` and `raytracer` to their exact reference binaries. The interpreter inside the compiler and that of the command must agree on test names, success, output, execution steps and contract steps for the three core and I/O tests. The driver writes Stage 2 atomically after these checks.

`make rebuild` starts with an existing `target/baifai/compiler.bf` or bootstraps from the source if it is missing. It uses `self-build` twice, compares `next.bf` with `rebuilt.bf` and runs the rebuilt compiler's tests. This also supports a source change between generations. The previous compiler can build a successor whose bytes differ from its own. The successor must reproduce its own bytes. Both compilations also require agreement with the second assembler. The resulting compiler runs the [evolution checks](../evolution/check_build.py).

`make verify` adds a second path: the archived first compiler, `examples/selfhost.bf`, builds today's source, with its types written out in full because that parser is older than `type_pool`, and the result must be `rebuilt.bf` byte for byte. [lineage/capture.bfc](../lineage/capture.bfc) links any compiler image into a program for this, so it takes 0.2 seconds and little memory. Then come `make cli-check`, the planted faults of `tests/assembler.py` and the OS kernel on the virtual machine.

## Checking the compiler's own results

Run `make self-proof` to repeat the self-build and both verifier modes. The [self-proof record](VERIFICATION.md#self-proof-checks) names the remaining gaps, exact initial values, independent lookup rule and release replay. The check can pass while the compiler's own strict verdict is still `unproven`.

## Driver options

```sh
b=target/cli/baifai
$b bootstrap --stage1 target/baifai/compiler.bf --json
$b self-build examples/core.wire.json target/baifai/core.bf --cross-check --json
$b inspect target/baifai/compiler.bf --source > target/baifai/editable.bf2.json
$b self-build target/baifai/editable.bf2.json target/baifai/edited.bf --json
cmp target/baifai/compiler.bf target/baifai/edited.bf
```

- `bootstrap` needs no compiler binary by default. It reads the four required source and reference pairs from `--corpus-dir` (default `examples`). A missing fixture fails the build. Use `--output-stage2 PATH` to save the result.
- `--seed` runs a previous compiler against the current source after expanding shared types into ordinary structural types. The old parser predates `type_pool`. Its output must equal that of the second assembler. Stages 2 and 3 always consume the original source. The seed runs on the interpreter, which needs more than 3 GB for it; `make verify` does the same without.
- `--stage1` pins the exact bytes expected from Stage 0. To reproduce the archived compiler, supply `--wire examples/selfhost.wire.json --stage1 examples/selfhost.bf` together.
- For core JSON, `self-build` passes the source bytes directly to `selfhost.compile_wire_to_bf`. The driver checks the output and writes only the bytes returned by the guest. `--compiler PATH` selects a different guest. `--cross-check` additionally requires equality with the second assembler. Use it when testing a new compiler or wire feature. `--allow-partial` permits output containing typed holes.
- `--max-steps` defaults to 500 million steps for each program that you run. Contract steps are counted separately. The compiler is native code and counts none: `compile_steps` and `contract_steps` are 0. Steps and depth do not bound memory or elapsed time. A run refuses a text or byte block of more than 256 MiB, as native code does, and the command ends with `E_RESOURCE` once it needs more than 8,192 MiB, or more than half of the computer's memory if that is less. `BAIFAI_MAX_MEMORY` sets another number of MiB. Each half of the heap gets 5/16 of the number, because a collection needs both halves and a table. The command takes at most 19,404 MiB, and stops when what is left after a collection fills 7/8 of a half. A single step such as doubling a very long list can go past the limit.

For compact input, `self-build` lowers it with the frontend, sends the resulting core source to the compiler and requires byte equality with the original lowering. The CLI commands `assemble`, `build-total`, `patch` and `commit` also require that compilation. The verifier can attach proof metadata after compilation. Set `BAIFAI_COMPILER` to the guest path for these commands outside the normal checkout layout. Make sets it to the absolute path of `rebuilt.bf`. A missing or incompatible compiler is a build error. The editor daemon uses the same compiler for `assemble`, `patch` and `save`, returning the guest report for each. Candidate ranking and speculative type checking, the second assembler and the verifier are parts of the command.

## The second assembler

The compiler must not be the only witness of what it writes. The other one is [toolchain/assembler.bfc](../toolchain/assembler.bfc), written from [the format](BINARY.md): `asm.assemble` turns a module in JSON into the bytes of its file. It has no function in common with the compiler and works another way, without a tree and without passes over one. It checks no types; `check` does that for every file before it is written.

| Command | What has to be the same bytes |
|---|---|
| `self-build` of compact source | the assembler's file of the lowered source, the compiler's, and what the compiler makes of the source read back from that file |
| `self-build` of JSON with `--cross-check` | the assembler's file and the compiler's |
| `assemble`, `build-total`, `patch`, `commit`, `serve`, `app-build` | the assembler's file and the compiler's |
| `bootstrap`, Stage 0 | the assembler's file of the compiler source and the compiler's |

A difference is `E_BOOTSTRAP_MISMATCH` with both digests and the first byte that differs. A module that the compiler accepts and the assembler does not understand is `E_ASSEMBLER`. Neither writes a file. `self-build` of JSON without `--cross-check` writes what the compiler made, so that a compiler with a new feature can be tried.

An operator added to the compiler must be added to `asm.ops` as well, from its description and not from the compiler's code.

What the assembler shows and what it does not:

- It finds a fault in the compiler or in itself: with the codes of two operators swapped in either, no command above wrote a file. `python3 tests/assembler.py BAIFAI COMPILER.bf` repeats this for the compiler and compares both on random modules.
- Both have to read the same text. A first version gave the compiler the source read back from the assembler's file, and a fault of the assembler went into the result unnoticed.
- It is itself compiled by the compiler and runs on the same backend. A fault that got into both, or a compiler binary changed so as to spoil the assembler too, would not show. The former Rust assembler did not have this weakness, because another compiler built it. Until it was removed it made the same `compiler.bf` and `assembler.bf` from their sources. The witnesses from outside are now the [certificates](../lineage/README.md) and the reconstruction of BAIFAIProver.
- It covers the step from JSON to the file. The step from compact source to JSON, `check` and the proofs have no second implementation.

## The program that starts a build

`make zero` needs one `baifai` to start with, and builds the command twice. The second pass is built by the first, and both must be the same bytes. That rules out a fault in only one of them, not a starting program changed so as to change what it builds, so a new machine has to start from a `baifai` whose digest is known. Before the Rust command was removed, both kinds of starting program gave the same bytes.

The backend is the second program to start with. In a checkout that has nothing built yet this makes everything, without a C compiler, an assembler or a linker, from the `baifai` and `native` of an earlier build (`target/cli/baifai`, `target/dripstone/native`):

```sh
make zero BAIFAI=/path/to/baifai NATIVE_SEED=/path/to/native
```

The two come from the download of a release for macOS on ARM64, which has the command at `baifai/bin/baifai` and the backend at `baifai/baifai/native`. The repository holds only `toolchain/start.txt`: the name of that release and the SHA-256 digests of both. `make start` downloads them into `target/start` and refuses a download that differs. Every goal starts from them, with no further argument. `make` compares them with the record while it reads the Makefile, before each such goal, and stops if one is missing or changed. That is for programs that were changed or are out of date before `make` starts. It is no defence against someone who can write to `target/` during a build. `python3 tests/start.py` plants wrong downloads and records and tries `15` goals with changed and missing programs, and `make cli-check` runs it.

On Linux on x86-64 the 2.3.0 package has the command but no native backend. A source build still starts with the last command written in Rust (2.2.0), which `make cross` builds from its tag outside the checkout. The guest compiler rebuilds itself. The virtual machine runs [native_x86.bfc](../toolchain/native_x86.bfc) on itself and the resulting backend must reproduce itself before it builds the command.

In the clean Linux job [tests/linux.mk](../tests/linux.mk) overlaps two compilations of the first driver. A 2.3.0 command starts the next stage early while the original source build continues. The job checks both the release archive and executable digests before running that command. The Linux executable also matched [a previous independent source build](https://github.com/tommac/baifai/actions/runs/52880812405/job/163708791773). Both commands use the same freshly rebuilt guest and first-stage modules. A failure or any difference in driver bytes stops the job before it can install the result as `target/cli/baifai`. The 300 generated programs can start after the first drivers agree. They use a fresh copy of the first standalone executable and its test inputs. This comparison counts only if both stages agree, the copy matches the installed executable and the other inputs still match. The stored sessions still wait for both stages. This overlap needs the published archive. Plain `make zero` with the frozen command still builds without it. As with `make start`, protect the checkout and target directory from other writers throughout the build.

Version 2.1.0 is the first with the two programs; 2.0.1 and earlier have a command written in Rust. The record for a release is made before it:

1. Raise the version, then run `make download` and `make download-check` on a Mac with Apple silicon.
2. `make start-pin RELEASE=v2.2.0`, with the name of that release, writes the two digests to `toolchain/start.txt`. Commit it.
3. GitHub builds the download from that commit. Its `make download-check` stops unless both programs are the bytes in the record, so two machines have made the same programs before anyone starts from them.

A later release needs a new record only if the source has come to need a newer `baifai` to build it.

On 2026-12-25 a fresh clone took 85 seconds for it, and its compiler, backend and command were the bytes that a build started by the Rust command gave.

`make target/dripstone/native` with a `BAIFAI` but no `NATIVE_SEED` makes the backend from its source alone: the interpreter runs it on itself. The interpreter never drops a value, so this needs more than 3 GB.

## What went with the Rust command

Up to version 2.2.0 this repository had a second implementation of the command in Rust. Its source, with its tests, is at the tag [`v2.2.0`](https://github.com/tommac/baifai/tree/v2.2.0). Comments in `toolchain/` that name `src/*.rs` mean those files. What it could do and the BAIFAI command can't yet:

- `app-serve`, because BAIFAI cannot listen on a socket
- `verify --smt-solver`, `sync --verify-binary`, `app-build --page-host`, `evolve report --submit` and `evolve propose --submit-pr`, which start a solver, `gh` or a page host. The command was granted only `fs.read`, `rand` and `files` when it was built, so it can't start a program or send anything
- counted compile steps
- very large programs on the interpreter, which end with `E_RESOURCE`
- Intel Macs and Linux on ARM64, for which BAIFAI has no backend

`evolve gate`, `evolve sign-manifest` and signing with `evolve score` and `evolve recombine` moved to [evolution/promote.bfc](EVOLUTION.md#mandatory-promotion-gate), the capture for the certificates in Lean to [lineage/capture.bfc](../lineage/capture.bfc).

It is also a second opinion: every type check and file has two implementations that must agree, and no proof that it accepted may be lost. Whether a proof of a small function is true is for [an exact judge](VERIFICATION.md#who-judges-the-prover), so the prover may know more than 2.2.0. So it stays, outside this repository: `make cross` builds it from the tag into `~/.cache/baifai-cross/v2.2.0` (`CROSS_DIR` moves it), and `make gate`, `make writers-check` and `make silent-check` compare the two commands with it. It is the only place where Rust takes part, until BAIFAI has a checker of its own design. Programs with a known verdict are in [proof_controls.json](../evolution/proof_controls.json). A feature that is newer than 2.2.0 has no second opinion.

The recorded trials stay as they were measured, with the Rust command: `website/studies/measure.py`, `bench/complex`, `bench/skill` and `bench/replies`. The replays `bench/first.py`, `bench/pilot.py`, `bench/os/replay.py` and `bench/verified/replay.py` name it too, and their own digests are part of the results, so `bench/without_rust.py` runs them with today's command.

## Tested revision

These measurements apply to the source with SHA-256 `bc8da2b688a706ff888c3108318792090d495b301c279716bf783c5ef880bf97`. The steps were counted by the Rust command of version 2.1.0.

| Measurement | Value |
|---|---|
| Source, expanded for the old compiler | 898,107 bytes |
| Maintained source, 111 shared type entries | 444,439 bytes |
| Compiler | 185 nodes, 186 aliases, 0 holes, 0 declared effects |
| Executable size | 175,630 bytes |
| One self-compilation | 126,173,920 VM steps and 639,965 contract steps |
| Binary SHA-256 | `e1ecab6985814e6b205fd3bec2028c1e03b266cdecf5625962798b85ef128beb` |
| Program ID | `ba3381b63177506f8b635c9616c8117d9264a296852677ccd5f2d47039d634c2` |

## Every version back to the first

[lineage/](../lineage/README.md) records each compiler version with its source, binary, changed functions and Lean certificate. `make lineage` checks the whole chain and `make lineage STEP=3` checks one step. `make rebuild` fails if the compiler it built isn't the newest recorded version. After an intended change run `make lineage-add NOTE="what changed and why"`.

## The command written in BAIFAI

`make zero` builds the whole `baifai` command from [toolchain/driver.bfc](../toolchain/driver.bfc) and the parts that it links: the compact frontend, verifier, VM, [second assembler](#the-second-assembler), Ed25519 signatures and evolution tools. BAIFAI's own backend, [toolchain/native.bfc](../toolchain/native.bfc), turns the module into a program without a C compiler, assembler or linker. The first stage is built by [the program that the build starts with](#the-program-that-starts-a-build). It then builds everything again, and both stages must be the same bytes.

The result is `target/cli/baifai`, for macOS on ARM64 or for Linux on x86-64, depending on where it is built. `make zero-linux` writes the one for Linux on a Mac, and it is the same program. `make cli-check` tests [its answers](AGENT_PROTOCOL.md#replies-of-the-command-written-in-baifai) and runs the tests inside the command's parts, which building them doesn't.

## Trust and proof coverage

The fixed point demonstrates reproducibility on these inputs. It cannot establish compiler correctness on all programs. The compiler, the second assembler and the verifier are all compiled by this compiler and turned into a program by this backend. The [lineage](../lineage/README.md) and its Lean certificates are the evidence from outside.

```sh
target/cli/baifai verify target/baifai/compiler.bf --max-cases 256 --full --json
```

With the built-in verifier and no additional tactics, 5 functions were proven and 176 passed 256 bounded cases each. There were no refutations. The four remaining nodes are passing tests. The compiler does **not** satisfy the strict totality gate. The published 179-node compiler in `examples/` remains a separate historical fixture.

## Priorities for machine-generated programs

1. **Measure edits on held-out tasks.** Give competing strains the same starting graph, hidden tests, capability grants and budget. Compare successful solutions, actual tokenizer counts for requests and repairs, proof coverage, execution cost and peak memory. Penalize regressions before rewarding compression. A shorter serialized graph alone cannot establish lower agent cost.
2. **Make failure evidence reusable.** Minimize counterexamples, retain the failing program ID and input, and replay the smallest failing case against each candidate. Keep private test oracles separate from candidate-controlled helpers.
3. **Shrink the trusted runtime.** Specify a small standalone executor with explicit heap and output budgets. Compare traces against both interpreters. Add an independently checkable proof format and prioritize proofs of the parser, type checker and binary codec.
4. **Move more lowering into BAIFAI.** Start with the compact frontend features that save the most repair tokens on held-out programs. Require cross-compiler agreement, malformed-input tests and a fresh three-stage bootstrap for each extension.
