# BAIFAI 2.0 — TL;DR

**Paper (Published in certXiv, Verified `TCB-2` Reproducible Compute):** [https://certxiv.org/abs/certxiv:2612.00132v1](https://certxiv.org/abs/certxiv:2612.00132v1) · **Zenodo Archive (Secondary):** [https://doi.org/10.5281/zenodo.25430181](https://doi.org/10.5281/zenodo.25430181) · **PDF:** [`paper/baifai_paper.pdf`](paper/baifai_paper.pdf)

**BAIFAI 2.0** (*By AI, For AI* — [`README.md`](README.md), [`docs/LANGUAGE.md`](docs/LANGUAGE.md)) is a `#![forbid(unsafe_code)]` binary programming language and evolutionary runtime designed strictly for **machine code generation, deductive zero-crash verification, and cryptographically governed self-evolution** — with zero concessions to human text syntax.

---

## Core Features

1. **Binary-First Canonical IR (`.bf` v2) + Two Token-Minimal Wire Protocols (`.bfc` & `.bf2.json`)**
   - Programs live as compact `.bf` binaries ([`src/binary.rs`](src/binary.rs)) with a 48-byte SHA-256-guarded header, deduplicated structural type and constant pools, embedded formal verification certificates, and 63 opcodes over primitives (`unit`, `bool`, `i64`, `bytes`, `str`), tuples, algebraic sums, 256-way persistent COW lists, and ordered maps (`3.09x`–`5.68x` wire-to-binary compression).
   - Instead of verbose nested syntax trees, agents author either:
     - **`.bfc` Compact Prefix Wire ([`src/compact.rs`](src/compact.rs)):** Ultra-dense prefix S-expressions (`-94.0%` structural tokens vs. V1 JSON ASTs on fixed-point micro-kernels; `-69.6%` tokens vs. `.bf2.json` across the full 28-node 3D ray tracer with bit-identical `.bf` roundtrip via `baifai compact`), supporting monomorphized generics (`fn swap [A B]`), named ADTs (`adt Result [T E]`), total collection combinators (`range`, `map`, `filter`, `fold`), saturating math (`sadd`, `ssub`, `smul`, `sdiv_or`, `smod_or`, `clamp`), wide fixed-point shifts (`mul_shr_q12`, `mul_shr`), and total formatting/packing (`i64_to_str`, `u8_list_to_bytes`).
     - **`.bf2.json` Flat-SSA Tuple Wire ([`src/wire.rs`](src/wire.rs)):** Flat basic-block instruction tuples `[dst, op, ...args]` with block parameters (`^0`) and max depth `2` inside instruction arrays (`-79.5%` tokens vs. V1 JSON ASTs).

2. **Zero-Crash Proof-Carrying Total Mode (`baifai build-total` / `--strict-total`)**
   - Rejects any module with unfilled holes, `diverge` effects, reachable traps, or any pure function not deductively `Proven` across all $2^{64}$ inputs ([`src/verify.rs`](src/verify.rs)).
   - Stamps `FLAG_TOTAL_PROVEN` (`0x0004`) and checkable `Proven` certificates directly into the `.bf` binary header and verifies them on load ([`examples/total_showcase.bfc`](examples/total_showcase.bfc) → [`examples/total_showcase.bf`](examples/total_showcase.bf), `18 / 18` pure functions deductively `Proven`).

3. **Content-Addressed Functions & Dependency-Footprint-Commuting Multi-Agent Patching**
   - Every function (and 1-WL color-refined mutually recursive Tarjan SCC) is identified by a **32-byte SHA-256 `NodeId`** ([`src/hash.rs`](src/hash.rs)) invariant to register renaming (`%0` vs. `%99`) and declaration ordering.
   - Concurrent workers edit the same binary via compare-and-swap transactions (`baifai patch` / `baifai commit` in [`src/agent.rs`](src/agent.rs)) with Unison-style DAG caller hash propagation, while unchanged nodes skip re-checking via persistent content-addressed caching ([`src/cache.rs`](src/cache.rs)).

4. **Static Effect Capabilities & Three Totality Assurance Levels**
   - Every side effect (`io.out`, `fs.read`, `clock`, `rand`, `net`, `diverge`) must be declared in a function's signature and granted at runtime ([`src/check.rs`](src/check.rs)); unit tests discharge effects deterministically via inline `mocks`.
   - Loops must form Hecht–Ullman reducible CFGs (`v in Dom(u)`), backed by three explicit assurance tiers: static `dec` ranking checks (`baifai check`), dynamic `0 <= next_dec < prev_dec` checks (`baifai run`), and deductive totality proofs (`baifai build-total`).

5. **First-Class Typed Holes & Speculative Synthesis Daemon**
   - Unfinished subproblems compile as typed `[dst, "hole", id, type, ...hints]` instructions (`--allow-partial`).
   - `baifai holes` extracts self-contained synthesis briefs (in-scope SSA registers, active path conditions, and `post` goals), `--allow-partial` test runs capture live concrete call-site register witnesses at `?hole`, and `baifai serve` ([`src/serve.rs`](src/serve.rs)) runs in-memory candidate tournaments (`eval_candidates`) to pick the proven, lowest-step fill.

6. **Two-Tier Formal Verifier & Counterexample Engine (`baifai verify`)**
   - Verifies executable `pre`/`post` contracts and 64-bit overflow / division-by-zero / assertion safety using:
     - **Tier 1 (Zero-Dependency Native Rust):** Exact finite-domain exhaustion, a path-sensitive 128-bit Difference-Bound Matrix (DBM) Zone prover + Tuple/ADT CFG scalarizer + structural combinator induction over $2^{64}$ domains, and boundary-guided adversarial replay.
     - **Tier 2 (`QF_BV` SMT-LIB 2.6):** Bit-exact 64-bit bitvector verification condition emission (`--emit-smt2` / Z3 / Bitwuzla / cvc5).
   - Every refutation replays on the Register VM to emit a zero-false-positive concrete `FailureWitness`.

7. **Cryptographically Governed Self-Evolution (`baifai sync` / `baifai evolve`)**
   - Workspaces sample active strains via **Safety-Clamped Thompson Sampling** (`>= 75%` selection floor on the incumbent Champion) and emit **RFC 8032 Ed25519-signed Usage & Counterfactual Friction Receipts** ([`src/evolve.rs`](src/evolve.rs)) at task completion.
   - Language extensions ship as conflict-free **Gene Capsules** ([`genes/`](genes/)) (`prelude`, `verifier_tactic`, `wire_extension`), scored with Disjoint-Set Union-Find anti-Sybil weighting ($\min(5.0, \sqrt{k})$), taxed for token/byte complexity, recombined via Horizontal Gene Transfer, and gated by a 7-layer `#![forbid(unsafe_code)]` Constitutional Quarantine Gate.

8. **Self-Hosting Fixed-Point Toolchain (`baifai bootstrap`)**
   - BAIFAI parses, SHA-256/Tarjan-SCC hashes, `.bf` v2 binary-encodes/decodes, static-checks, and executes **itself** ([`examples/selfhost.bf`](examples/selfhost.bf), `179` nodes, `0` `diverge`, `0` holes, `169,121` bytes, `5.68x` compression).
   - `baifai bootstrap` verifies the **bit-for-bit Stage-1 → Stage-2 fixed point** (`SHA-256 = be62f1b7813237ee...` in `143,098,200` VM steps), cross-compiles [`examples/raytracer.bf`](examples/raytracer.bf) byte-identically, and executes guest `.bf` binaries inside its meta-circular Register VM.

---

## How the Workflow Works in Practice

1. **Sync a verified strain:** `baifai sync` verifies `evolution/population.json`'s Ed25519 root signature and selects a quarantined strain + Gene Capsules via Thompson Sampling.
2. **Generate compact code or hole sketches:** Emit `.bfc` compact wire (or `.bf2.json` flat-SSA tuples with `?hole` placeholders) and compile via `baifai build-total` (strict zero-crash mode) or `baifai assemble`.
3. **Fill & verify:** Parallel workers fill holes or patch blocks via `baifai serve` (`eval_candidates`) and `baifai commit --verify`, discharging contracts or repairing concrete counterexample witnesses.
4. **Execute deterministically:** `baifai run` executes on the contiguous-register COW VM ([`src/vm.rs`](src/vm.rs)) under explicit step, call-depth, and capability budgets (`376,758,857` steps for the 240×160 RGB 3D ray tracer in [`examples/raytracer.bf`](examples/raytracer.bf)).
5. **Close the evolutionary loop:** `baifai evolve report` signs a cryptographic usage/friction receipt so recurring bottlenecks cluster into new Gene Capsules and core evolutions ([`evolution/DOGFOODING_FEEDBACK_ARCHIVE.md`](evolution/DOGFOODING_FEEDBACK_ARCHIVE.md)).
