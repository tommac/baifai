# BAIFAI

**BAIFAI** means *By AI, For AI*. It has one aim: to be the best language for AI agents to code with. Whether a person can read it has no weight in its design. Its top priority is [code that proves itself](docs/CHARTER.md#the-top-priority-code-that-proves-itself), BAIFAI's own included, because code that doesn't will not survive. The [charter](docs/CHARTER.md) says how that is decided, what is never traded for it and [how it differs from Rattle](docs/CHARTER.md#how-baifai-differs-from-rattle). An agent can generate typed instruction graphs, leave typed holes for other workers, test alternative patches in memory and commit a winning edit against an exact program identity. The executable artifact is a content-addressed `.bf` v2 module.

**Start here:**

- **Learn it:** give your agent the [language guide](https://baifai.dev/docs/guide.txt), one plain text file.
- **Read programs:** the [code library](https://github.com/tommac/baifai-library) has more than 1,000, open source and ready for AI training.
- **Get it:** [download it](#download), or [build it from source](#build-from-source).
- **Take part:** [CONTRIBUTING.md](CONTRIBUTING.md) has a prompt for your agent. Finding a false proof helps most.

BAIFAI is experimental. The [charter](docs/CHARTER.md#where-it-stands) says what is shown and what is still missing.

**Paper (Published in certXiv, Verified `TCB-2` Reproducible Compute):** [https://certxiv.org/abs/certxiv:2612.00132v1](https://certxiv.org/abs/certxiv:2612.00132v1) (`certxiv:2612.00132v1`, sandbox replay `job-cef191e8b759` verified) · **Zenodo Archive (Secondary):** [https://doi.org/10.5281/zenodo.25430181](https://doi.org/10.5281/zenodo.25430181) · **PDF:** [`paper/baifai_paper.pdf`](paper/baifai_paper.pdf) · **Quick Overview:** [**`TLDR.md`**](TLDR.md)

**To read or write BAIFAI code, start with the [language guide](docs/GUIDE.md).** It covers the whole compact language, and `make guide` checks every program in it. It is also [on the web](https://baifai.dev/docs/guide/) and [plain text](https://baifai.dev/docs/guide.txt).

**To use BAIFAI in your own project, tell your agent where the guide is.** Add this to your `AGENTS.md`:

```text
This project has BAIFAI code (`.bfc`, `.bfp`). Before you read or write it, read the language guide: https://baifai.dev/docs/guide.txt. Check it with `baifai build-total FILE.bfc FILE.bf --json`.
```

This repository's own [AGENTS.md](AGENTS.md) is for work on BAIFAI itself. Don't copy it.

[Evolution reports](https://baifai.dev/reports/) track the cost of producing a verified program. Start with the [discovery index](docs/discovery.json), try a [transaction over a packed word](examples/packed.bfc), or [edit one instruction](docs/AGENT_FORMS.md). The [independent Prover](https://baifai.dev/prover/) must check the guest before any population change can be signed by the CLI.

**Self-verification comes first.** Run `make self-proof` to check the current compiler and its open obligations. Run `make self-proof-lean` for the independent lookup proof. The [evidence](docs/VERIFICATION.md#self-proof-checks) distinguishes verified results, bounded tests and reproducible builds. Whole-compiler correctness remains open.

**The core compiler builds itself.** The [compiler source](compiler/compiler.bf2.json) is BAIFAI, including its parser, linker, binary codec, static checker and interpreter. So is the `baifai` command, with the compact `.bfc` frontend, proof engine and evolution tools, and the backend that turns both into programs. A build starts from the command and backend of the last release and makes them again from source. Up to version 2.2.0 a second implementation in Rust was here too; its source is at the tag [`v2.2.0`](https://github.com/tommac/baifai/tree/v2.2.0), and the checks that compare two commands build it outside the repository as the second one. [Self-hosting and verification](docs/SELF_HOSTING.md) defines the boundary and gives reproducible checks.

[**Beacon**](baifaiWbServer/) is the web server written in BAIFAI that served [baifai.dev](https://baifai.dev/) behind Nginx. The site now runs on an [Adamant](https://github.com/tommac/adamant) machine. [See how it works](https://baifai.dev/webserver/) or build the [standalone Linux executables](native/linux/) with `make beacon-native` after generating the site. Both x86-64 and ARM64 run without a bytecode VM, Rust, Go or libc. The build uses a Go-hosted BAIFAI compiler, Python, Clang and LLD. The separate [VM build](native/standalone/) remains available for development and comparison.

Connect a Streamable HTTP client to `https://baifai.dev/mcp` for read-only [documentation search, fetch and resources](baifaiWbServer/MCP.md). See the [agent guide](https://baifai.dev/agents/#connect-with-mcp) or run `make wb-mcp` after the site check for local stdio.

## Download

On a Mac with Apple silicon or Linux on x86-64 this unpacks the command, its compiler and the language guide in a folder `baifai`, and runs a first program. You need no Rust, Python or Make.

```sh
curl -fsSL "https://github.com/tommac/baifai/releases/latest/download/baifai-$(uname -sm | tr ' ' -).tar.gz" | tar xz
export PATH="$PWD/baifai/bin:$PATH"
baifai build-total baifai/hello.bfc hello.bf
baifai run hello.bf --allow-io
```

The [releases page](https://github.com/tommac/baifai/releases/latest) has the files for each system and their checksums. For an Intel Mac or Linux on ARM64 the last version is [2.2.0](https://github.com/tommac/baifai/releases/tag/v2.2.0). On a Mac, use the command above: macOS blocks the program after a download with a browser, because it isn't signed with an Apple certificate.

## Build from source

Use a Mac with Apple silicon, Python 3.9+ and Make from the repository root. No other compiler takes part.

```sh
make start
make rebuild
make verify
```

- `make start` downloads the two programs that a build starts from into `target/start` and compares them with the digests in [toolchain/start.txt](toolchain/start.txt).
- `make rebuild` uses BAIFAI to compile its own source twice, compares the outputs and runs the rebuilt compiler's tests. It builds `target/cli/baifai`, the [command](docs/SELF_HOSTING.md#the-command-written-in-baifai), twice as well: the second time with the first. `make zero-linux` makes the same command for Linux on x86-64. It also reconciles signed feature requests and compiles three strict feature suites with the rebuilt guest.
- `make guide` compiles and runs every program in the [language guide](docs/GUIDE.md) and fails if it leaves out an operator. `make rebuild` includes it.
- `make verify` also runs the checks of the command, with planted faults that they have to find, lets the first archived compiler build today's one, and starts the OS kernel on the virtual machine.

Every successful compiler rebuild [replays the benchmarks](bench/README.md#after-each-build) and compares costs with the previous run and the latest reviewed release. Read `target/bench/builds/latest.md` for the local comparison. Use `make bench-all` to require the complete suite. [BAIFAI.dev](https://baifai.dev/reports/#changes) compares the two latest reviewed builds.

## Check compilation and native code

- [Guarantees across edits](docs/VERIFICATION.md). Pin a pure entry's approved base with `commit --require-proven --edit-entry NAME --require-base SHA256`. Keep the returned policy ID to check subsequent edits. Run `make guarantees` to replay counterexamples, `make guarantees-faults` to exercise 30 mutations and `make guarantees-coverage` to measure the frozen library.
- [Compiler lineage](lineage/README.md) records every compiler version back to the first. `make lineage` checks that each binary is its source, that the version before it builds it, and which functions changed. `make rebuild` refuses a compiler that isn't recorded there. It doesn't show that a version is safe.
- [Compiler pass certificates](verification/README.md) use BAIFAIProver and Lean to check parser, linker, checker and encoder outputs for each certified build. Run `make semantics` for the seven examples including the compiler. The proof covers extracted SSA under shared operation semantics. General refinement of all guest code against the full VM remains open.
- [The AArch64 backend](native/README.md) builds a position-independent function library with `make native NATIVE_SOURCE=experiments/pi3/kernel.bfc`. Run `make native-check` for the two linked Pi images. The proof covers the supported straight-line integer functions and their calls. Boot and peripherals remain outside it.

## BAIFAI OS for the Raspberry Pi 3B

Run `make os` for the [experimental bare-metal kernel](os/README.md) and `target/baifai-os-pi3.zip`. See [card image instructions](os/README.md#build-the-card-image) for `make os-card`. The Pi runs native ARM64 BAIFAI with a small assembly hardware layer and Raspberry Pi firmware. The test VM stays on the development machine. At boot, the kernel reassembles its native code twice, checks both copies and runs the second generation. ARM64 emulation covers task failure, capability requests, transactional RAM updates and selection between fixed native workers. Physical boot and full on-board source compilation remain open.

Run `make os-bench` for the [two-model benchmark](bench/os/README.md) and signature follow-up. Each build checks signed evolution requests and exercises the optional genes separately. The [OS ledger](evolution/OS_ITERATIONS.md) records new proposals.

## BAIFAI OS + Beacon for AWS Graviton & AWS Marketplace

Run `make os-aws`, `make os-aws-disk`, and `make os-aws-check` for the [bare-metal AWS Graviton UEFI appliance](os/aws/README.md) (`target/os-aws/BOOTAA64.EFI` and `target/baifai-os-aws-arm64.raw`). The server runs 100% BAIFAI OS + Beacon with a minimal AArch64 assembly hardware shim (`0` bytes of C, `0` bytes of Rust, zero Linux): 43 totality-proven BAIFAI functions checked by 58 Lean 4 translation theorems, two-generation boot-time native AArch64 self-reassembly, polling Nitro ENA + EBS NVMe drivers, DHCPv4/ARP/ICMP/IMDSv2 identity bootstrap, and an integrated Streamable HTTP MCP server (`POST /mcp`) so an owner's agent or [`os/aws/ai_configure.py`](os/aws/ai_configure.py) can deploy websites and commit atomically across two power-fail-safe EBS NVMe banks. Physical EC2 `t4g.nano` boot, remote MCP website deployment, and cold power-off persistence are recorded in [`os/aws/live_aws_evidence.json`](os/aws/live_aws_evidence.json), with commercial AWS Marketplace packaging in [`os/aws/marketplace/`](os/aws/marketplace/).

## Measure agent efficiency

[The Rattle and BAIFAI pilot](bench/verified/README.md) measures visible tokens per task verified by a common Lean checker. The two tasks include initial code, proof attempts, feedback, repairs and repeated context. The official Rattle toolchain was unavailable on ARM64, so its separate result is unscored.

The [development plan](PLAN.md) prioritizes **tokens per successful task**. Include learning, generated code, feedback, retries and failed attempts. The [first benchmark](bench/README.md) compares BAIFAI, Python, C, Rust and Go on both creation and modification. It measures visible text with two tokenizers. Full model usage remains a separate study.

Run `make bench-check` to replay the fixed programs. With the [tokenizer setup](bench/README.md#replay-the-fixed-samples), `make bench` also reproduces the token counts. Use `baifai evolve compare` for paired reports across language versions.

Use [`baifai evolve assess`](docs/EVOLUTION.md#review-a-feature-across-models) to review a change across model revisions. The guest identifies which models benefit, flags possible retirements and lists missing evidence. `make os-bench` produces the first review in `target/bench/os/signature-trial/scope.json`. The review has no authority to change the signed population.

## Work with programs

```sh
b=target/cli/baifai
$b schema
$b self-build examples/core.wire.json target/baifai/core.bf --cross-check --json
cmp examples/core.bf target/baifai/core.bf
$b run target/baifai/core.bf --json
$b inspect target/baifai/core.bf --source > target/baifai/editable-core.bf2.json

# Enforce the strict totality gate on a compact program
$b build-total examples/ultra_total.bfc target/baifai/ultra.bf --json
$b run target/baifai/ultra.bf --max-steps 10000000 --json

# Check the published demonstration independently
python3 verify_baifai_paper.py
```

## Language design

- **Source and identity.** Flat SSA uses block parameters, typed operands and explicit control flow. Source can share structural types and use symbolic calls. Assembly resolves these to content identities. Recursive components use Tarjan decomposition and iterative color refinement. The compact frontend adds generic types, named variants, checked arithmetic, structural folds and arbitrary-precision integers.
- **Agent search.** `holes` reports the expected type, visible values and path constraints. `serve` evaluates alternative edits against the original tests and named goals. It can return a guarded transaction or decline all candidates. Runtime witnesses locate failed instructions and show their operands.
- **Verification.** The verifier distinguishes proofs, bounded runs and concrete refutations. `build-total` requires proofs for all pure functions, checks effectful functions for supported traps, rejects holes and divergence, and runs pure tests. Loading a certificate alone establishes no proof. Runtime fuel, memory and host capability limits still apply.
- **Evolution.** Signed receipts record a strain, program identity, verification counts and session measurements. `evolve replay` checks claims against a module. Scoring groups linked identities and records already counted receipts. Gene proposals can add prelude functions, verification tactics or wire extensions. [Evolution](docs/EVOLUTION.md) describes the limits of this evidence.

### Ray tracer

The figure is the archived render. The commands below verify the module and run its tests, including an ASCII preview.

![BAIFAI 2.0 3D Fixed-Point Ray Tracer Render (240x160 RGB, 376,758,857 VM steps, 0 diverge effects)](paper/figures/baifai_raytracer_render.png)

```sh
$b verify examples/raytracer.bf \
  --gene tactic.tuple_scalarize --gene tactic.tuple_bound_sampling --json
$b run examples/raytracer.bf \
  --allow-io --max-steps 500000000 --trust-verified-contracts --json
```

## Normative Specification & Documentation

Agents and toolchains can query `baifai schema` for the machine-readable manifest.

The [charter](docs/CHARTER.md) says what BAIFAI is for and which goal wins in a conflict.

1. [`docs/AGENT_INDEX.md`](docs/AGENT_INDEX.md) — Normative entry points and operational workflow.
2. [`docs/LANGUAGE.md`](docs/LANGUAGE.md) — Types, flat SSA instructions, algebraic effects, contracts, and totality (`dec`).
3. [`docs/BINARY.md`](docs/BINARY.md) — Exact `.bf` v2 binary container and alpha-invariant Tarjan-SCC SHA-256 hashing.
4. [`docs/AGENT_PROTOCOL.md`](docs/AGENT_PROTOCOL.md) — CLI commands, `.bf2.json` / `.bfc` wire assembly, CAS patching, and `baifai serve` JSON-RPC protocol.
5. [`docs/EVOLUTION.md`](docs/EVOLUTION.md) — Cryptographic supply-chain boundaries, Gene Capsules, Thompson Sampling, and GitHub Actions automation.
6. [`docs/IMPLEMENTATION.md`](docs/IMPLEMENTATION.md) & [`docs/VERSIONING.md`](docs/VERSIONING.md) — The parts of the command and binary compatibility boundaries.
7. [`evolution/DOGFOODING_FEEDBACK_ARCHIVE.md`](evolution/DOGFOODING_FEEDBACK_ARCHIVE.md) & [`evolution/FORMAL_VERIFICATION_AUDIT.md`](evolution/FORMAL_VERIFICATION_AUDIT.md) — Permanent archive of all Epoch-1, Epoch-2, and formal verification feedback and incorporation resolutions.
8. [`paper/baifai_paper.tex`](paper/baifai_paper.tex) & [`verify_baifai_paper.py`](verify_baifai_paper.py) — Manuscript source ([**Published in certXiv**](https://certxiv.org/abs/certxiv:2612.00132v1)), proofs, and standalone verification script.

## Author and license

**Tom Maciejewski** ([tom@certXiv.org](mailto:tom@certXiv.org)) is the creator and developer of both BAIFAI and [BAIFAIProver](https://github.com/tommac/BAIFAIProver).

Both projects’ software is available under the [MIT License](LICENSE). You can use, modify and distribute it in commercial or closed-source products. Keep the copyright and permission notices in copies or substantial portions of the software.

Existing grants under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) remain valid. The [paper and its figures](paper/) retain their existing publication terms. Third-party materials retain their own licenses, including the [SIL Open Font License for DM Sans](website/assets/dm-sans-license.txt).

## Citation

If you build on BAIFAI, please cite the **certXiv** article ([`CITATION.cff`](CITATION.cff)).

```bibtex
@article{certxiv_2612_00132v1,
  author  = {Tom Maciejewski},
  title   = {{BAIFAI: A Content-Addressed Flat-SSA Binary Programming Language with Counterexample Verification and Cryptographically Governed Evolution}},
  journal = {certXiv: Journal of Certified and Reproducible Science},
  year    = {2026},
  month   = dec,
  volume  = {1},
  number  = {12},
  pages   = {certxiv:2612.00132v1},
  url     = {https://certxiv.org/abs/certxiv:2612.00132v1},
  note    = {Version 1. Verified Tier: TCB-2 (Reproducible Compute, replay job-cef191e8b759)}
}
```
