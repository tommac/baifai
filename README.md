# BAIFAI 2.0

**BAIFAI 2.0** is a binary programming language and evolutionary runtime (`#![forbid(unsafe_code)]`) engineered exclusively for autonomous machine generation, formal verification, and cryptographically governed self-evolution rather than human visual parsing.

![BAIFAI 2.0 3D Fixed-Point Ray Tracer Render (240x160 RGB, 376,758,857 VM steps, 0 diverge effects)](paper/figures/baifai_raytracer_render.png)

## Core Architecture

- **Flat Typed SSA & Canonical Binary Container (`.bf` v2):** Replaces nested syntax trees with bounded-depth SSA instruction tuples (`.bf2.json`) and a 48-byte-header binary module format with block parameters, deduplicated structural type/constant pools, and embedded verification certificates (`-79.5%` structural tokens on fixed-point micro-kernels; `3.09x` wire-to-binary compression on the 28-node 3D ray tracer).
- **Alpha-Invariant Tarjan-SCC Content Addressing:** Functions and mutually recursive strongly connected components (SCCs) are addressed by 32-byte SHA-256 `NodeId`s over alpha-canonicalized registers, enabling lock-free commuting compare-and-swap (`baifai patch`) edits across concurrent workers.
- **Typed-Hole Synthesis Witnesses & Speculative Daemon:** Partial modules (`?hole_id`) type-check cleanly (`baifai holes`), capture live call-site `FailureWitness` register bindings on `--allow-partial` runs, and evaluate candidate fills in memory via `baifai serve` (`eval_candidates`).
- **Two-Tier Formal Verifier (`baifai verify`):** Combines exact finite-domain exhaustion, a zero-dependency path-sensitive 128-bit Difference-Bound Matrix (DBM) Zone prover, guided inflection-boundary adversarial replay, and `QF_BV` SMT-LIB 2.6 generation (`--emit-smt2`).
- **Cryptographically Governed Language Evolution (`baifai sync` / `baifai evolve`):** Evolves conflict-free **Gene Capsules** (`prelude`, `verifier_tactic`, `wire_extension`) over GitHub using RFC 8032 Ed25519-signed telemetry receipts, Disjoint-Set Union-Find anti-Sybil Bayesian scoring (`min(5.0, sqrt(k))`), Safety-Clamped Thompson Sampling (`>= 0.75` Champion floor), metabolic token-complexity taxation, automated lateral gene recombination, and a 7-layer Constitutional Quarantine Gate.
- **Self-Hosting Toolchain in BAIFAI (`examples/selfhost.bf` / `baifai bootstrap`):** Complete `.bf2.json` RFC 8259 arena parser, FIPS 180-4 SHA-256 & Tarjan-SCC content-addressing hasher, `.bf` v2 binary encoder/decoder, reducible-CFG & SSA dominance/type/effect/totality checker, and fuel-bounded meta-circular Register VM implemented in `179` pure, zero-`diverge` BAIFAI nodes (`169,121` bytes, `5.68x` binary compression), reaching a bit-for-bit Stage-1 → Stage-2 self-compilation fixed point (`SHA-256(Stage2) == SHA-256(Stage1)`).

## Quick Start

```bash
# Build release toolchain and run the 25-test conformance + red-team security suite
cargo build --release
cargo test

# Enforce all 7 supply-chain & cryptographic quarantine layers
./target/release/baifai evolve quarantine --json --pretty

# Verify and execute the 28-node 3D fixed-point multi-bounce ray tracer
./target/release/baifai verify examples/raytracer.bf \
  --gene tactic.tuple_scalarize \
  --gene tactic.tuple_bound_sampling \
  --json
./target/release/baifai run examples/raytracer.bf \
  --allow-io \
  --max-steps 50000000 \
  --trust-verified-contracts \
  --json

# Verify the Stage-1 -> Stage-2 self-hosting fixed-point bootstrap (`Stage2 == Stage1` bit-for-bit)
./target/release/baifai bootstrap --json --pretty

# Independently verify all cryptographic signatures, CFG theorems, and empirical metrics
python3 verify_baifai_paper.py
```

## Normative Specification & Documentation

Agents and toolchains should start with [`docs/AGENT_INDEX.md`](docs/AGENT_INDEX.md) or query `./target/release/baifai schema`:

1. [`docs/AGENT_INDEX.md`](docs/AGENT_INDEX.md) — Normative entry points and operational workflow.
2. [`docs/LANGUAGE.md`](docs/LANGUAGE.md) — Types, flat SSA instructions, algebraic effects, contracts, and totality (`dec`).
3. [`docs/BINARY.md`](docs/BINARY.md) — Exact `.bf` v2 binary container and alpha-invariant Tarjan-SCC SHA-256 hashing.
4. [`docs/AGENT_PROTOCOL.md`](docs/AGENT_PROTOCOL.md) — CLI commands, `.bf2.json` wire assembly, CAS patching, and `baifai serve` JSON-RPC protocol.
5. [`docs/EVOLUTION.md`](docs/EVOLUTION.md) — Cryptographic supply-chain boundaries, Gene Capsules, Thompson Sampling, and GitHub Actions automation.
6. [`docs/IMPLEMENTATION.md`](docs/IMPLEMENTATION.md) & [`docs/VERSIONING.md`](docs/VERSIONING.md) — Rust crate architecture and binary compatibility boundaries.
7. [`paper/baifai_paper.tex`](paper/baifai_paper.tex) & [`verify_baifai_paper.py`](verify_baifai_paper.py) — Manuscript source, proofs, and standalone verification script.
