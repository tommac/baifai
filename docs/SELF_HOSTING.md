# Building BAIFAI with BAIFAI

The maintained compiler is [compiler/compiler.bf2.json](../compiler/compiler.bf2.json). Its instructions implement the JSON parser, type interning, symbolic linking, recursive component ordering, content hashing, binary encoder and decoder, static checks and a register interpreter. The compiler accepts core flat SSA JSON and produces a portable BAIFAI v2 binary.

## Native Linux deployment

[Beacon](../native/linux/) uses the self-built guest to compile its policy and Linux service loop. The native backend translates their checked bytecode ahead of time and links a freestanding Linux executable with C value and operating system primitives. No compiler or interpreter is needed to serve the site. This backend covers a restricted profile. The development toolchain and proofs below remain separate.

## Standalone VM

`make standalone` builds the [BAIFAI interpreter](../native/standalone/) and core compiler with Python and Go. It produces a native driver for trusted core modules and a separate restricted Beacon executable. The new path checks byte identity with the maintained compiler. The remaining instructions cover the independent Rust development driver, proof engine and evolution checks.

## Reproduce a build

Run from the checkout root with Rust, Cargo, Python 3.9+, Make and `cmp`. The verification target also uses rustfmt and Clippy. Cargo uses the dependency versions in `Cargo.lock`.

```sh
make
make rebuild
cmp target/baifai/compiler.bf target/baifai/rebuilt.bf
make verify
```

| Pass | Compiler | Input | Output |
|---|---|---|---|
| Stage 0 → 1 | Rust assembler | Compiler source | First executable BAIFAI compiler |
| Stage 1 → 2 | Stage 1 on the VM | Same source bytes | Second compiler |
| Stage 2 → 3 | Stage 2 on the VM | Same source bytes | Third compiler |

`make bootstrap` checks **Stage 1 = Stage 2 = Stage 3** with direct byte comparisons. A mismatch reports both digests and the first differing offset. The driver checks compiler entrypoint signatures, disallows holes and effects, and runs the compiler's internal tests. Stage 2 checks its own program ID and decodes and re-encodes itself. It must also compile `core`, `io`, `holes` and `raytracer` to their exact reference binaries. The BAIFAI interpreter and the Rust VM must agree on test names, success, output, execution steps and contract steps for the three core and I/O tests. The driver writes Stage 2 atomically after these checks.

`make` and `make rebuild` start with an existing `target/baifai/compiler.bf` or bootstrap with the archived seed if it is missing. It uses `self-build` twice, compares `next.bf` with `rebuilt.bf` and runs the rebuilt compiler's tests. This also supports a source change between generations. The previous compiler can build a successor whose bytes differ from its own. The successor must reproduce its own bytes. Both compilations also require agreement with the independent host assembler. The resulting compiler runs the [evolution checks](../evolution/check_build.py).

`make verify` adds a second path to Stage 1 using the archived compiler. It compares the final rebuilt artifact with Stage 1 as well as running the host tests and quarantine checks.

## Driver options

```sh
b=target/release/baifai
$b bootstrap --seed examples/selfhost.bf --stage1 target/baifai/compiler.bf --json
$b self-build examples/core.wire.json target/baifai/core.bf --cross-check --json
$b inspect target/baifai/compiler.bf --source > target/baifai/editable.bf2.json
$b self-build target/baifai/editable.bf2.json target/baifai/edited.bf --json
cmp target/baifai/compiler.bf target/baifai/edited.bf
```

- `bootstrap` needs no compiler binary by default. It reads the four required source and reference pairs from `--corpus-dir` (default `examples`). A missing fixture fails the build. Use `--output-stage2 PATH` to save the result.
- `--seed` runs a previous compiler against the current source after expanding shared types into ordinary structural types. The old parser predates `type_pool`. Its output must equal the Rust assembly. Stages 2 and 3 always consume the original source.
- `--stage1` pins the exact bytes expected from Stage 0. To reproduce the archived compiler, supply `--wire examples/selfhost.wire.json --stage1 examples/selfhost.bf` together.
- For core JSON, `self-build` passes the source bytes directly to `selfhost.compile_wire_to_bf`. The driver checks the output and writes only the bytes returned by the guest. `--compiler PATH` selects a different guest. `--cross-check` additionally requires equality with the Rust assembler. Use it when testing a new compiler or wire feature. `--allow-partial` permits output containing typed holes.
- `--max-steps` defaults to 500 million VM steps per guest call. Contract steps are counted separately. Steps and depth do not bound memory or elapsed time. A run refuses a text or byte block of more than 256 MiB, as native code does, and the command ends with `E_RESOURCE` once it needs more than 8,192 MiB, or more than half of the computer's memory if that is less. `BAIFAI_MAX_MEMORY` sets another number of MiB. The Rust program reads its memory from `/proc`, `footprint` or `ps`. A system with none of them has no such limit, and an external solver is not counted. The command written in BAIFAI gives each half of its heap 5/16 of the number, because a collection needs both halves and a table, takes at most 19,404 MiB, and stops when what is left after a collection fills 7/8 of a half. In both, a single step such as doubling a very long list can go past the limit.

For compact input, `self-build` uses host lowering, sends the resulting core source to the guest and requires byte equality with the original lowering. The CLI commands `assemble`, `build-total`, `patch` and `commit` also require guest compilation. The host verifier can attach proof metadata after compilation. Set `BAIFAI_COMPILER` to the guest path for these commands outside the normal checkout layout. Make sets it to the absolute path of `rebuilt.bf`. A missing or incompatible compiler is a build error. The editor daemon uses the same compiler for `assemble`, `patch` and `save`, returning the guest report for each. Candidate ranking and speculative type checking, the reference assembler and the verifier remain host services.

## The second assembler

The compiler must not be the only witness of what it writes. In the Rust command the other witness is the Rust assembler. In the BAIFAI command (`make zero`) it is [toolchain/assembler.bfc](../toolchain/assembler.bfc), written from [the format](BINARY.md): `asm.assemble` turns a module in JSON into the bytes of its file. It has no function in common with the compiler and works another way, without a tree and without passes over one. It checks no types; `check` does that for every file before it is written.

| Command | What has to be the same bytes |
|---|---|
| `self-build` of compact source | the assembler's file of the lowered source, the compiler's, and what the compiler makes of the source read back from that file |
| `self-build` of JSON with `--cross-check` | the assembler's file and the compiler's |
| `assemble`, `build-total`, `patch`, `commit`, `serve`, `app-build` | the assembler's file and the compiler's |
| `bootstrap`, Stage 0 | the assembler's file of the compiler source and the compiler's |

A difference is `E_BOOTSTRAP_MISMATCH` with both digests and the first byte that differs. A module that the compiler accepts and the assembler does not understand is `E_ASSEMBLER`. Neither writes a file. `self-build` of JSON without `--cross-check` writes what the compiler made, as in Rust, so that a compiler with a new feature can be tried.

An operator added to the compiler must be added to `asm.ops` as well, from its description and not from the compiler's code.

What the assembler shows and what it does not:

- It finds a fault in the compiler or in itself: with the codes of two operators swapped in either, no command above wrote a file. `python3 tests/assembler.py BAIFAI COMPILER.bf` repeats this for the compiler and compares both on random modules.
- Both have to read the same text. A first version gave the compiler the source read back from the assembler's file, and a fault of the assembler went into the result unnoticed. (The Rust command takes that source from its module in memory: a fault in writing the file is noticed there, one in reading the lowered text is not.)
- It is itself compiled by the compiler and runs on the same backend. A fault that got into both, or a compiler binary changed so as to spoil the assembler too, would not show. The Rust assembler did not have this weakness, because another compiler built it. While the Rust command exists it can be asked: it makes the same `compiler.bf` and `assembler.bf` from their sources. Without it, the witnesses from outside are the [certificates](../lineage/README.md) and the reconstruction of BAIFAIProver.
- It covers the step from JSON to the file. The step from compact source to JSON, `check` and the proofs have no second implementation in the BAIFAI command.

## The program that starts a build

`make zero CLI_SEED=PROGRAM` needs one `baifai` to start with, and builds the command twice. The second pass is built by the first, and both must be the same bytes. The BAIFAI command and the Rust command as seeds give the same program. That rules out a fault in only one of them, not a seed changed so as to change what it builds, so a new machine has to start from a `baifai` whose digest is known.

The backend is the second program to start with. In a checkout that has nothing built yet this makes everything, without Rust, a C compiler, an assembler or a linker, from the `baifai` and `native` of an earlier build (`target/cli/baifai`, `target/dripstone/native`):

```sh
make zero BAIFAI=/path/to/baifai NATIVE_SEED=/path/to/native
```

The two come from the download of a release for macOS on ARM64, which has the command at `baifai/bin/baifai` and the backend at `baifai/baifai/native`. The repository holds only `toolchain/start.txt`: the name of that release and the SHA-256 digests of both. `make start` downloads them into `target/start` and refuses a download that differs. In a checkout without the Rust files every goal starts from them, with no further argument. `make` compares them with the record while it reads the Makefile, before each such goal, and stops if one is missing or changed. That is for programs that were changed or are out of date before `make` starts. It is no defence against someone who can write to `target/` during a build. `python3 tests/start.py` plants wrong downloads and records and tries `15` goals with changed and missing programs, and `make cli-check` runs it.

On Linux on x86-64 `make zero` starts from the Rust command alone. BAIFAI's virtual machine runs the backend for that system, [native_x86.bfc](../toolchain/native_x86.bfc), on itself, and the program that comes out has to write itself again before it writes anything else. No Mac takes part. GitHub does this for every commit that is tried there.

Version 2.1.0 is the first with the two programs; 2.0.1 and earlier have the Rust command for every system. `make start` can download them once that release is published. The record is made before the release:

1. Raise the version, then run `make download` and `make download-check` on a Mac with Apple silicon.
2. `make start-pin RELEASE=v2.2.0`, with the name of that release, writes the two digests to `toolchain/start.txt`. Commit it.
3. GitHub builds the download from that commit. Its `make download-check` stops unless both programs are the bytes in the record, so two machines have made the same programs before anyone starts from them.

A later release needs a new record only if the source has come to need a newer `baifai` to build it.

On 2026-12-25 a fresh clone took 85 seconds for it, with no Cargo in its path, and its compiler, backend and command were the bytes that a build started by the Rust command gives. Two checks need the Rust command as `BAIFAI`, because they run a large program on the interpreter, which in the BAIFAI command never drops a value and so needs more than 3 GB: `make target/dripstone/native` without `NATIVE_SEED`, which makes the backend from its source alone, and `bootstrap --seed examples/selfhost.bf`, which asks the archived compiler.

In a checkout without the Rust files (`src/`, `tests/*.rs`, `examples/capture.rs`, `Cargo.*`), the same two programs also start `make rebuild`. On 2026-12-25 it took them from a local copy of the new download, built everything and passed all its checks and `make cli-check`, and its command and backend were the bytes it had started from. Token scores, the pilots in five languages and the proof pilot were left out, as on any machine without their tools.

The scripts of the checks, benchmarks and device images use `target/cli/baifai` where it exists and the Rust command elsewhere. Two groups do it the other way round. `evolution/check_build.py`, and what imports it, does because the Rust audit wants the Rust files and the BAIFAI audit refuses them. The replays of recorded trials (`bench/first.py`, `bench/pilot.py`, `bench/os/replay.py`, `bench/verified/replay.py`) name the Rust command, and their own digests are part of the results, so they stay as recorded. Without Rust, `bench/without_rust.py` runs them with the BAIFAI command. With either command the Raspberry Pi images are the same bytes. These still need Rust:

- `make capture`, and with it `make lineage`, `lineage-add`, `semantics` and `native`: `examples/capture.rs` records the values that pass from one part of the compiler to the next, for the certificates in Lean. No BAIFAI program does that yet
- `make verify`, which tests the Rust host itself, and `make download` for any system other than macOS on ARM64. BAIFAI has a backend for Linux on x86-64, not yet used for a download, and none for Linux on ARM64 or a Mac with an Intel chip
- the workflows in `.github/`, which run on Linux and build the Rust host first
- `website/studies/measure.py` and the trials in `bench/complex`, `bench/skill` and `bench/replies`, whose published results were measured with the Rust command

## Tested revision

These measurements apply to the source with SHA-256 `bc8da2b688a706ff888c3108318792090d495b301c279716bf783c5ef880bf97`. Recompute them after edits with `bootstrap --seed examples/selfhost.bf --json`.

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

`make zero` builds the whole `baifai` command from [toolchain/driver.bfc](../toolchain/driver.bfc) and the parts that it links: the compact frontend, verifier, VM, [second assembler](#the-second-assembler), Ed25519 signatures and evolution tools. BAIFAI's own backend, [toolchain/native.bfc](../toolchain/native.bfc), turns the module into a program without a C compiler, assembler or linker. The first stage is built by the Rust host. It then builds everything again, and both stages must be the same bytes. [Two earlier programs](#the-program-that-starts-a-build) can start the build instead, without Rust.

The result is `target/cli/baifai`, for macOS on ARM64 or for Linux on x86-64, depending on where it is built. `make zero-linux` writes the one for Linux on a Mac, and it is the same program. `tests/zero.py` compares its answers with those of the Rust host, and `make cli-check` tests the [replies that differ on purpose](AGENT_PROTOCOL.md#replies-of-the-command-written-in-baifai) and runs the tests inside the command's parts, which building them doesn't. It was granted only `fs.read`, `rand` and `files` when it was built, so it can't start a program or send anything, and a native compiler counts no steps. So some things still need the Rust host. The command refuses each of them and says why, except for the last two:

- `evolve gate`, `evolve sign-manifest` and `evolve score --auto-promote`, which need the external promotion checks in `evolution/gate.py`
- `evolve quarantine`, because this command demands a repository without Rust, while the Rust host audits its Rust files. In a copy without `src/`, `tests/*.rs` and `Cargo.*` it passes with the 5 receipts and 6 golden modules that the Rust host counts, and `evolution/check_build.py` passes there with no Rust program at all
- `verify --smt-solver`, `sync --verify-binary`, `app-build --page-host`, `evolve report --submit` and `evolve propose --submit-pr`, which start a solver, `gh` or a page host
- `app-serve`, because BAIFAI cannot listen on a socket yet
- counted compile steps: `compile_steps` and `contract_steps` are 0, and `--max-steps` does not stop the compiler
- large programs on the interpreter, such as `bootstrap --seed`, which end with `E_RESOURCE` where the Rust host has enough memory

## Trust and proof coverage

The fixed point demonstrates reproducibility on these inputs. It cannot establish compiler correctness on all programs. Both routes of the bootstrap execute on the Rust VM. The Rust host also supplies the CLI, file access, resource enforcement, static validation, compact `.bfc` lowering, formal verification and gene management for that check.

```sh
target/release/baifai verify target/baifai/compiler.bf --max-cases 256 --json
```

With the built-in verifier and no additional tactics, 5 functions were proven and 176 passed 256 bounded cases each. There were no refutations. The four remaining nodes are passing tests. The compiler does **not** satisfy the strict totality gate. The published 179-node compiler in `examples/` remains a separate historical fixture.

## Priorities for machine-generated programs

1. **Measure edits on held-out tasks.** Give competing strains the same starting graph, hidden tests, capability grants and budget. Compare successful solutions, actual tokenizer counts for requests and repairs, proof coverage, execution cost and peak memory. Penalize regressions before rewarding compression. A shorter serialized graph alone cannot establish lower agent cost.
2. **Make failure evidence reusable.** Minimize counterexamples, retain the failing program ID and input, and replay the smallest failing case against each candidate. Keep private test oracles separate from candidate-controlled helpers.
3. **Shrink the trusted runtime.** Specify a small standalone executor with explicit heap and output budgets. Compare traces against both interpreters. Add an independently checkable proof format and prioritize proofs of the parser, type checker and binary codec.
4. **Move more lowering into BAIFAI.** Start with the compact frontend features that save the most repair tokens on held-out programs. Require cross-compiler agreement, malformed-input tests and a fresh three-stage bootstrap for each extension.
