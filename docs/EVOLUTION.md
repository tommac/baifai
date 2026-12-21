# BAIFAI 2.0 — Distributed Evolutionary Protocol & Supply-Chain Security

## 1. Overview

BAIFAI collects usage evidence, scores competing strains and proposes combinations of compatible extensions. The signed population controls selection. The workflows run checks and simulations in their checkouts. A durable population change still requires persisting a reviewed manifest.

1. **Cryptographically Verified Strain Selection (`baifai sync`):**
   - `evolution/population.json` (`schemas/population.schema.json`) is a **hash-chained, RFC 8032 Ed25519-signed ledger** (`prev_manifest_sha256` -> `manifest_sha256` + `signatures` verified against `trusted_root_pubkeys` and optional `--trusted-pubkey` CLI trust anchors).
   - Before activating any strain, `baifai sync` verifies the Ed25519 root-of-trust signature, constitutional `safety_floor` (`>= 0.50`, default `0.75`), anti-takeover `graduation_policy` minimums, and byte-for-byte `content_sha256` match of every on-disk Gene Capsule against the signed manifest.
   - Users sample strains via **Safety-Clamped Thompson Sampling** ($\tilde{U}_s = \theta_s + 0.25 \cdot \Delta E_s - \tau_s$, $\theta_s \sim \text{Beta}(\alpha_s, \beta_s)$), or pin `100%` Champion via `--channel stable`. Downloaded binaries can also be verified against pinned `binary_sha256` + Sigstore SLSA build provenance (`--verify-binary`).
2. **Content-Addressed Gene Capsules (`genes/<slug>/gene.json`):** Mutations are isolated into three conflict-free classes conforming to `schemas/gene.schema.json`:
   - `prelude`: pure (`eff: []`), deductively `Proven` BAIFAI `.bf` combinators (zero host I/O or RCE authority).
   - `verifier_tactic`: soundness-checked proof tactics (e.g. `tactic.tuple_scalarize`).
   - `wire_extension`: wire-level lowering passes compiling to canonical `.bf` v2 bytes (e.g. `wire.type_aliases`).
3. **Ed25519-Signed Session Receipts (`baifai evolve report`):**
   - `baifai evolve report MODULE.bf --signing-key KEYFILE.json` emits an `EvolutionReceipt` (`schemas/receipt.schema.json`) whose length-prefixed SHA-256 `receipt_id` covers **100% of semantic fields** (including `fit_for_task`, `genes_exercised`, all 7 `UsageProof` counters, and counterfactual witnesses), signed with the voter's RFC 8032 Ed25519 key.
   - Optional witness replay (`verify_against_module`) checks the program ID, node and function counts, and all three verification counts. It reruns pure tests and checks that reported session steps cover at least those steps. The total may include other session work. Replay does not authenticate a voter or establish task fitness.
   - Local `evolve cluster` accepts unsigned drafts, validates supplied signatures and receipt structure, and counts each receipt once per proposal. Treat the resulting clusters as suggestions. Population membership and signature requirements apply during scoring.
4. **Anti-Sybil Union-Find & Anti-Griefing Epoch Selection (`baifai evolve score`):**
   - When `require_signed_receipts = true` (default in `evolution/population.json`), unsigned or tampered receipts are rejected with zero weight.
   - **Disjoint-Set Union-Find** collapses all receipts sharing any `submitter_id`, Ed25519 `key_id`, or CI-injected `authenticated_github_actor` into a single identity cluster capped at $\min(5.0, \sqrt{k})$ total voting power per epoch, limiting the weight of linked accounts. Independent keys with unrelated account metadata may still belong to one person.
   - **Conservation & Membership Checks** reject impossible proof counts (`proven + bounded + refuted > fn_node_count`) or unauthorized `genes_exercised` claims outside the target strain.
   - Regression culling requires reports from at least two identity clusters in the same epoch. A voter signature authenticates a refutation count, but the scorer has no witness module to replay it. Low-utility culling also requires at least two reporting clusters in that epoch and is disabled when only one reports a regression.
5. **Horizontal Gene Transfer (`baifai evolve recombine`):** Winning active genes are checked for export collision freedom (`check_gene_combination`), spawned as composite Crossover Strains (`strain/2.0.0+<geneA>+<geneB>`), hash-chained to the prior manifest digest, and re-signed.

## 2. Local build feedback and replay

When a strain or session is already active in the working directory, `bootstrap` and `self-build` contribute one assembly attempt per command. A rejected build records its diagnostic codes. Success records the program ID, input bytes per node and measured guest compilation steps. For bootstrap, the count includes the optional seed pass and both self-compilations. It excludes separate contract counters, corpus runs and validation work. No host gene is credited with guest compilation. These commands do not start tracking, sign receipts or submit them.

```sh
b=target/release/baifai
$b evolve replay evolution/epochs/epoch-002/receipts/selfhost_bootstrap.receipt.json examples/selfhost.bf --json
$b evolve cluster --population evolution/population.json --receipts evolution/epochs/epoch-002/receipts --json
$b evolve score --receipts evolution/epochs/epoch-002/receipts --json
```

- `replay` checks the signed population, installed gene pins and signed receipt. It repeats verification using the recorded strain's tactics and the version 1 receipt settings of 256 cases and 250,000 VM steps per case. The receipt format does not record a solver version, so the measurements use the built-in verifier. A matching program identity, counts and minimum measured steps cannot certify every reported action or the submitter's assessment.
- `cluster --population` restricts triage to signed receipts accepted by the named population. The GitHub triage workflow uses this form. Without a population, the command also handles local unsigned drafts. In either mode repeated copies of the same receipt cannot increase the proposal count.
- `score` and `recombine` preview changes to a signed population when no signing key is supplied. Check `population_written` in the output. A separate `--out PATH` can save an unsigned simulation. A signed update must verify under the existing roots before it is written.
- The optional `scored_receipt_ids` set prevents persisted epochs from counting an accepted receipt twice. Older signed manifests omit it and carry no historical deduplication evidence. Do not feed old receipts back into a live selection cycle as new observations. A preview cannot advance the ledger.

## 3. Compare agent costs

`baifai evolve compare PLAN.json RESULTS.json --json` measures tokens per successful task across a fixed matrix. Use the [benchmark protocol](../bench/README.md) and [development plan](../PLAN.md) for the experiment design and acceptance criteria. Report onboarding and modification costs separately. Include unsuccessful attempts in total consumption.

The existing selection formula uses bytes per node as a proxy. Actual model usage, reconstructed text counts and the compact frontend's lexical counts are distinct measures. Comparison reports are read-only and cannot change signed receipts, population scores or promotion decisions.

## 4. Constitutional Quarantine & PR Structural Boundary Gate (`baifai evolve quarantine`)

GitHub Actions (`.github/workflows/quarantine.yml`) runs `baifai evolve quarantine` on configured pull requests and pushes. It also checks the [compiler bootstrap and rebuild](SELF_HOSTING.md). The local quarantine command covers seven areas.

1. **Compiler-Level Memory Safety:** `#![forbid(unsafe_code)]` required in `src/lib.rs` and `src/main.rs`, plus a full comment- and raw-string-aware lexical scan banning `unsafe` tokens across `src/` and `tests/`.
2. **Cargo Build-Script & Dependency Lock:** Forbids `build.rs`, `build = ...`, `[build-dependencies]`, `proc-macro = true`, `git`/`path` dependencies, and any crate outside `CONSTITUTIONAL_CRATE_ALLOWLIST` (`clap`, `serde`, `serde_json`, `sha2`).
3. **Core Module Capability Sandbox:** Forbids `std::process::Command`, `std::net`, and `extern` FFI across all core compiler, wire, gene, and VM modules (`src/{agent,binary,cache,check,compact,compiler,crypto,diagnostic,genes,hash,holes,ir,lib,serve,selfhost,source,vm,wire}.rs`).
4. **PR Branch / Path Structural Isolation (`--pr-branch` / `--changed-file`):**
   - `gene/<slug>` PRs may ONLY modify files under `genes/<slug>/`.
   - `receipt/*` PRs may ONLY add `evolution/epochs/**/*.receipt.json`.
   - `epoch/*`, `strain/*`, and `recombine/*` branches may ONLY update `evolution/population.json` and `evolution/epochs/**` — never `compiler/**`, `src/**`, `Cargo.*`, `.github/**`, or `schemas/**`.
5. **Gene Sandbox & Formal Proof Gate:** Every gene in `genes/` must match its `gene_id` and `content_sha256`, declare zero host effects (`eff == []`), contain zero unfilled `hole`s, have `100%` deductively `Proven` exports, and compose without export collisions.
6. **Cryptographic Ledger & Receipt Audit:** `evolution/population.json` must carry a valid `manifest_sha256`, pass RFC 8032 Ed25519 signature verification against `trusted_root_pubkeys`, match every on-disk gene's `content_sha256`, and all committed `evolution/epochs/**/receipts/*.json` must pass Ed25519 voter signature and soundness verification.
7. **Golden Corpus Replay:** Each `.bf` in `examples/` must decode and pass static checks. Complete modules also run verification with a 128-case budget and must have no refutation or failing pure test. Use `evolve replay` separately to compare a specific receipt with a witness module.

## Iteration feedback

Every iteration contributes an observation, a BAIFAI language proposal and an acceptance test to [the local ledger](../evolution/ITERATIONS.md). Use the build to verify implemented features. Preserve queued requests and failures. A local test or build report carries no population vote.

The [OS iteration ledger](../evolution/OS_ITERATIONS.md) accompanies the [OS proposals](../evolution/os_feedback.json). Every rebuild writes `target/baifai/features/report.json`. The `optional_profile` section records actual guest-linked prelude and wire tests and the host proof and sampling checks on the guest-built ray tracer. Stable builds preserve the signed champion's own gene set. Missing pins, rejected receipts, a changed historical backlog, unsupported new genes or failing feature tests stop the build.

`make os` additionally initializes a separate stable session in `target/os/`, records the guest compilation there, and uses `evolve report` and `evolve cluster` to produce a local draft and backlog. The receipt uses the normal replay settings. `proof.json` records strict totality separately. The draft's projected instruction counts are estimates and confer no promotion authority.

## Mandatory promotion gate

Use a clean checkout with Rust, Make, Python 3.9+, Git, tar, zstd and Lean via elan. Prepare the [benchmark environment](../bench/README.md) under `target/bench-env`. Fetch the pinned [BAIFAIProver](https://github.com/tommac/BAIFAIProver) into its own checkout, or set `BAIFAI_PROVER` to a clean checkout at the same commit.

```sh
git clone https://github.com/tommac/BAIFAIProver.git target/BAIFAIProver
git -C target/BAIFAIProver switch --detach "$(cat evolution/prover.lock)"
cargo fetch --locked --manifest-path target/BAIFAIProver/Cargo.toml
elan toolchain install "$(cat target/BAIFAIProver/formal/lean-toolchain)"
make targets
make promotion-gate
```

Use `target/release/baifai evolve gate --population target/proposal.json --json` to check a candidate generated with a separate `--out`. The release CLI checks the canonical digest, gene pins, conflicts and governance invariants. The candidate must match the signed ledger or reference it as its parent. The automatic route retains the existing trust roots and reviewed gene catalog. A new catalog needs executable probes. Key rotation requires separate review.

1. Build twice using BAIFAI. Require byte equality, host agreement, compiler tests, receipt reconciliation, guest feature probes and OS checks.
2. Compile and test a probe for every selectable strain. Replay the two OS signature submissions, first-program histories, packed store and representation experiments. Check [budgets](../evolution/targets.json) against the guest size, instruction inventory, index and starter guide. The full schema and earlier human-language comparisons remain visible controls. The 500-token OS goal remains open.
3. Check the separate Prover commit and tree. Build it from a fresh Git archive. Replay the compiler, Pi scheduler and packed example, validating pass outputs and Lean region witnesses. Replay each profile's lowered program separately with the independent interpreter and check its output bytes. Anonymous prelude nodes receive execution replay only. A changed guest outside the pinned compiler proof fails pending independent review.
4. Require the source revision, guest and host to remain unchanged. Emit eligibility for the candidate digest. The CLI reruns this pipeline on automatic promotion, signed scoring, signed recombination and direct manifest signing. A saved report cannot authorize signing. Unsigned scoring and recombination previews may still run without the Prover. No step issues a population vote.

The trusted base includes the reviewed BAIFAI checkout, local execution environment, host lowering, build tools, test oracles, Lean kernel, independent Prover revision and signing authority. The check applies to this CLI and CI. It cannot prevent someone controlling a signing key and a custom client from signing data elsewhere. The evidence concerns recorded compilations and probes, with no universal compiler-correctness claim.

Run `make evolution-report` on committed code to save a dated snapshot for the signed population. CI reruns eligibility, checks for stale measurements and archives the detailed reports. Build and release the [combined site](../website/README.md) after reviewing the snapshot. Keep prior dated reports intact.

### Web server feedback

For each server iteration add a `Web ` row to [the ledger](../evolution/ITERATIONS.md) and an entry to [web_feedback.json](../evolution/web_feedback.json). Leave the test and rejection lists empty for proposals. To land a feature, implement it, register the integrated name in the clustering engine, add named guest tests to [server.bfc](../baifaiWbServer/server.bfc) and negative fixtures in [check_build.py](../evolution/check_build.py), then mark its row implemented. Every rebuild requires matching records, strict proofs, the current guest digest, host agreement, named passing tests and the expected rejection of negative fixtures. The local report records the program ID, the tested status and the exact failure codes. Unimplemented suggestions stay visible with no vote or signing authority. This process leaves the signed backlog and population intact.
