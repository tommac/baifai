# BAIFAI 2.0 — Distributed Evolutionary Protocol & Supply-Chain Security

## 1. Overview

BAIFAI evolves continuously through usage-driven selection on GitHub without breaking `.bf` v2 binary compatibility or exposing users to unverified or supply-chain-tampered mutations:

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
   - Optional zero-trust replay (`verify_against_module`) re-verifies `.bf` witness modules inside the pure compiler/DBM sandbox.
4. **Anti-Sybil Union-Find & Anti-Griefing Epoch Selection (`baifai evolve score`):**
   - When `require_signed_receipts = true` (default in `evolution/population.json`), unsigned or tampered receipts are rejected with zero weight.
   - **Disjoint-Set Union-Find** collapses all receipts sharing any `submitter_id`, Ed25519 `key_id`, or CI-injected `authenticated_github_actor` into a single identity cluster capped at $\min(5.0, \sqrt{k})$ total voting power per epoch, defeating key-rotation and sockpuppet Sybil attacks.
   - **Conservation & Membership Checks** reject impossible proof counts (`proven + bounded + refuted > fn_node_count`) or unauthorized `genes_exercised` claims outside the target strain.
   - **Multi-Identity Anti-Griefing Guard** requires `>= 2` independent identity clusters (or an objective `verified_refuted_nodes > 0` counterexample) before culling a candidate strain for regressions, preventing single-actor rival assassination.
5. **Horizontal Gene Transfer (`baifai evolve recombine`):** Winning active genes are checked for export collision freedom (`check_gene_combination`), spawned as composite Crossover Strains (`strain/2.0.0+<geneA>+<geneB>`), hash-chained to the prior manifest digest, and re-signed.

## 2. Constitutional Quarantine & PR Structural Boundary Gate (`baifai evolve quarantine`)

GitHub Actions (`.github/workflows/quarantine.yml`) runs `baifai evolve quarantine` on every PR and push, enforcing seven non-bypassable supply-chain layers:

1. **Compiler-Level Memory Safety:** `#![forbid(unsafe_code)]` required in `src/lib.rs` and `src/main.rs`, plus a full comment- and raw-string-aware lexical scan banning `unsafe` tokens across `src/` and `tests/`.
2. **Cargo Build-Script & Dependency Lock:** Forbids `build.rs`, `build = ...`, `[build-dependencies]`, `proc-macro = true`, `git`/`path` dependencies, and any crate outside `CONSTITUTIONAL_CRATE_ALLOWLIST` (`clap`, `serde`, `serde_json`, `sha2`).
3. **Core Module Capability Sandbox:** Forbids `std::process::Command`, `std::net`, and `extern` FFI across all core compiler, wire, gene, and VM modules (`src/{agent,binary,cache,check,compiler,crypto,diagnostic,genes,hash,holes,ir,lib,serve,vm,wire}.rs`).
4. **PR Branch / Path Structural Isolation (`--pr-branch` / `--changed-file`):**
   - `gene/<slug>` PRs may ONLY modify files under `genes/<slug>/`.
   - `receipt/*` PRs may ONLY add `evolution/epochs/**/*.receipt.json`.
   - `epoch/*`, `strain/*`, and `recombine/*` branches may ONLY update `evolution/population.json` and `evolution/epochs/**` — never `src/**`, `Cargo.*`, `.github/**`, or `schemas/**`.
5. **Gene Sandbox & Formal Proof Gate:** Every gene in `genes/` must match its `gene_id` and `content_sha256`, declare zero host effects (`eff == []`), contain zero unfilled `hole`s, have `100%` deductively `Proven` exports, and compose without export collisions.
6. **Cryptographic Ledger & Receipt Audit:** `evolution/population.json` must carry a valid `manifest_sha256`, pass RFC 8032 Ed25519 signature verification against `trusted_root_pubkeys`, match every on-disk gene's `content_sha256`, and all committed `evolution/epochs/**/receipts/*.json` must pass Ed25519 voter signature and soundness verification.
7. **Golden Corpus Replay:** Every `.bf` module in `examples/` must decode, pass static SSA/type/totality checking, pass formal verification with `0` refutations, and pass all pure VM tests.
