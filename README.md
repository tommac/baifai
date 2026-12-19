# BAIFAI 2.0

**Paper (Published in certXiv, Verified `TCB-2` Reproducible Compute):** [https://certxiv.org/abs/certxiv:2612.00132v1](https://certxiv.org/abs/certxiv:2612.00132v1) (`certxiv:2612.00132v1`, sandbox replay `job-cef191e8b759` verified) · **Zenodo Archive (Secondary):** [https://doi.org/10.5281/zenodo.25430181](https://doi.org/10.5281/zenodo.25430181) · **PDF:** [`paper/baifai_paper.pdf`](paper/baifai_paper.pdf) · **Quick Overview:** [**`TLDR.md`**](TLDR.md)

**BAIFAI 2.0** is a binary programming language and evolutionary runtime (`#![forbid(unsafe_code)]`) engineered exclusively for autonomous machine generation, formal verification, and cryptographically governed self-evolution rather than human visual parsing.

![BAIFAI 2.0 3D Fixed-Point Ray Tracer Render (240x160 RGB, 376,758,857 VM steps, 0 diverge effects)](paper/figures/baifai_raytracer_render.png)

## Core Architecture

- **Flat Typed SSA, Ultra-Dense `.bfc` Wire, & Canonical Binary Container (`.bf` v2):** Replaces nested syntax trees with bounded-depth SSA instruction tuples (`.bf2.json`), an ultra-dense prefix S-expression compact wire format (`.bfc`, **`-94.0%` structural tokens** vs. V1 nested AST JSON on fixed-point micro-kernels and **`-69.6%` tokens** (`-62.1%` bytes) vs. `.bf2.json` across the full 28-node 3D ray tracer with bit-identical `.bf` roundtrip), and a 48-byte-header binary module format with block parameters, deduplicated structural type/constant pools, and embedded verification certificates (`3.09x`–`5.68x` wire-to-binary compression).
- **Zero-Crash Proof-Carrying Total Mode (`baifai build-total` / `--strict-total`):** Rejects any module with typed holes, `diverge` effects, reachable traps, or any pure function not deductively `Proven` across all $2^{64}$ inputs, embedding `FLAG_TOTAL_PROVEN` (`0x0004`) and formal certificates directly in the `.bf` container header (`examples/total_showcase.bfc` → `examples/total_showcase.bf`).
- **Parametric Generics, Named ADTs, Total Combinators, & Saturating/Wide Intrinsics:** Zero-overhead monomorphized generic functions (`fn swap [A B]`), exhaustive named Algebraic Data Types (`adt Option [T]`, `adt Result [T E]`), total DBM-proven saturating/guarded arithmetic (`sadd`, `ssub`, `smul`, `sdiv_or`, `smod_or`, `clamp`), limb-decomposed wide fixed-point multiply-shift (`mul_shr`, `mul_shr_q12`), total formatting/packing (`i64_to_str`, `u8_list_to_bytes`), and structural-induction-proven collection combinators (`range`, `map`, `filter`, `fold`).
- **Alpha-Invariant 1-WL Tarjan-SCC Content Addressing:** Functions and mutually recursive strongly connected components (SCCs) are addressed by 32-byte SHA-256 `NodeId`s over alpha-canonicalized registers with 1-WL color-refined SCC ordering, enabling dependency-footprint-commuting compare-and-swap (`baifai patch`) edits across concurrent workers.
- **Typed-Hole Synthesis Witnesses & Speculative Daemon:** Partial modules (`?hole_id`) type-check cleanly (`baifai holes`), capture live call-site `FailureWitness` register bindings on `--allow-partial` runs, and evaluate candidate fills in memory via `baifai serve` (`eval_candidates`).
- **Two-Tier Formal Verifier (`baifai verify`):** Combines exact finite-domain exhaustion, a zero-dependency path-sensitive 128-bit Difference-Bound Matrix (DBM) Zone prover + path-guarded ADT/Tuple CFG scalarizer + structural combinator induction, guided inflection-boundary adversarial replay, and `QF_BV` SMT-LIB 2.6 generation (`--emit-smt2`).
- **Cryptographically Governed Language Evolution (`baifai sync` / `baifai evolve`):** Evolves conflict-free **Gene Capsules** (`prelude`, `verifier_tactic`, `wire_extension`) over GitHub using RFC 8032 Ed25519-signed telemetry receipts (Epoch #1 3D ray tracer + Epoch #2 self-hosting bootstrap), Disjoint-Set Union-Find anti-Sybil Bayesian scoring (`min(5.0, sqrt(k))`), Safety-Clamped Thompson Sampling (`>= 0.75` Champion floor), metabolic token-complexity taxation, automated lateral gene recombination, and a 7-layer Constitutional Quarantine Gate.
- **Self-Hosting Toolchain in BAIFAI (`examples/selfhost.bf` / `baifai bootstrap`):** Complete `.bf2.json` RFC 8259 arena parser, FIPS 180-4 SHA-256 & Tarjan-SCC content-addressing hasher, `.bf` v2 binary encoder/decoder, reducible-CFG & SSA dominance/type/effect/totality checker, and fuel-bounded meta-circular Register VM implemented in `179` pure, zero-`diverge` BAIFAI nodes (`169,121` bytes, `5.68x` binary compression), reaching a bit-for-bit Stage-1 → Stage-2 self-compilation fixed point (`SHA-256(Stage2) == SHA-256(Stage1)`).

## Quick Start

```bash
# Build release toolchain and run the full conformance + red-team security suite
cargo build --release
cargo test

# Enforce all 7 supply-chain & cryptographic quarantine layers
./target/release/baifai evolve quarantine --json --pretty

# Compile a zero-crash proof-carrying total module (.bfc -> .bf with FLAG_TOTAL_PROVEN)
./target/release/baifai build-total examples/total_showcase.bfc examples/total_showcase.bf --json --pretty
./target/release/baifai run examples/total_showcase.bf --json --pretty

# Inspect any .bf binary in ultra-dense .bfc compact wire format
./target/release/baifai compact examples/raytracer.bf --json --pretty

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
4. [`docs/AGENT_PROTOCOL.md`](docs/AGENT_PROTOCOL.md) — CLI commands, `.bf2.json` / `.bfc` wire assembly, CAS patching, and `baifai serve` JSON-RPC protocol.
5. [`docs/EVOLUTION.md`](docs/EVOLUTION.md) — Cryptographic supply-chain boundaries, Gene Capsules, Thompson Sampling, and GitHub Actions automation.
6. [`docs/IMPLEMENTATION.md`](docs/IMPLEMENTATION.md) & [`docs/VERSIONING.md`](docs/VERSIONING.md) — Rust crate architecture and binary compatibility boundaries.
7. [`evolution/DOGFOODING_FEEDBACK_ARCHIVE.md`](evolution/DOGFOODING_FEEDBACK_ARCHIVE.md) & [`evolution/FORMAL_VERIFICATION_AUDIT.md`](evolution/FORMAL_VERIFICATION_AUDIT.md) — Permanent archive of all Epoch-1, Epoch-2, and formal verification feedback and incorporation resolutions.
8. [`paper/baifai_paper.tex`](paper/baifai_paper.tex) & [`verify_baifai_paper.py`](verify_baifai_paper.py) — Manuscript source ([**Published in certXiv**](https://certxiv.org/abs/certxiv:2612.00132v1)), proofs, and standalone verification script.

## Citation

If you build on BAIFAI, please cite the **certXiv** article ([`CITATION.cff`](CITATION.cff)):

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
