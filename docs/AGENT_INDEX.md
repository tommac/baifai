# BAIFAI 2.0 — Agent Documentation Index

## Audience and status

This documentation is written exclusively for AI coding, synthesis, and language-implementation agents. It specifies **BAIFAI 2.0.0** and makes zero concessions to human source readability.

BAIFAI 2.0 is a content-addressed, Flat-Typed-SSA, statically checked and formally verifiable binary language with block parameters, first-class typed holes (`hole`), two-tier SMT/DBM counterexample verification, a Zero-Crash Proof-Carrying Total Mode (`baifai build-total`, `FLAG_TOTAL_PROVEN = 0x0004`), structured failure witnesses, dependency-footprint-commuting CAS patches, and a deterministic contiguous-register VM. The primary artifact is a `.bf` v2 binary module (`BAIFAI\0\x02`). Two lossless machine wire protocols compile directly to `.bf` v2: the ultra-dense prefix S-expression compact wire format (`.bfc`, supporting monomorphized generics, named ADTs, total collection combinators, and saturating/wide fixed-point intrinsics) and the flat-tuple JSON inspection/assembly protocol (`.bf2.json`, fixed depth-2 instruction arrays inside blocks).

The following keywords are normative: MUST, MUST NOT, SHOULD, MAY.

## Normative artifacts

Read or query artifacts in this order:

0. `TLDR.md`: high-level overview of BAIFAI 2.0 features, guarantees, and end-to-end operational workflow.
1. `docs/LANGUAGE.md`: structural types, Flat-SSA blocks, opcodes, terminators, dominance, effects, totality (`dec` / `diverge`), typed holes, verification conditions, and runtime failure witnesses.
2. `docs/BINARY.md`: `.bf` v2 48-byte container, deduplicated type/constant pools, sorted 32-byte `NodeId` table, alias directory, certificates, and alpha-invariant SCC content hashing.
3. `docs/AGENT_PROTOCOL.md`: CLI commands, `.bf2.json` wire tuples, hole synthesis briefs, commuting CAS patches (`upsert`, `fill_hole`, `patch_block`), `commit`, and `serve` JSON-RPC speculative tournaments.
4. `docs/IMPLEMENTATION.md`: Rust crate architecture and procedures for extending BAIFAI 2.0.
5. `docs/VERSIONING.md`: compatibility rules and the version-2 feature boundary.
6. `docs/EVOLUTION.md`: Safety-Clamped Thompson Sampling, Gene Capsules, Horizontal Gene Transfer, anti-Sybil scoring, and GitHub CI workflows.
7. `schemas/module.schema.json`: `.bf2.json` wire module validation.
8. `schemas/patch.schema.json`: commuting swarm CAS patch validation.
9. `schemas/diagnostic.schema.json`: structured coordinate & failure-witness diagnostic shape.
10. `schemas/population.schema.json`: `evolution/population.json` strain ledger validation.
11. `schemas/gene.schema.json`: `genes/<slug>/gene.json` capsule validation.
12. `schemas/receipt.schema.json`: post-task `EvolutionReceipt` validation.
13. `docs/language.json`: generated output of `baifai schema`; machine discovery manifest.

## Executable examples

- `examples/core.wire.json` & `examples/core.bf`: proven-total recursion (`math.factorial`), unbounded `2^64` relational/interval proofs (`math.clamp`, `math.abs`), and $O(1)$-stack verified loops (`math.sum_to`).
- `examples/io.wire.json` & `examples/io.bf`: string manipulation, `io.out` emission, and deterministic algebraic `clock` mocking in tests.
- `examples/holes.wire.json` & `examples/holes.bf`: partial module containing typed hole `?0` with executable non-hole test paths.
- `examples/fill-factorial-hole.patch.json`: hole-guarded (`expect_holes`) surgical `fill_hole` patch transaction.
- `examples/raytracer.wire.json` & `examples/raytracer.bf`: 28-node 3D fixed-point multi-bounce ray tracer (`0` `diverge` effects).
- `examples/selfhost.wire.json` & `examples/selfhost.bf`: 179-node (`0` `diverge`, `0` holes) self-hosting BAIFAI 2.0 compiler, SHA-256/Tarjan-SCC hasher, `.bf` v2 encoder/decoder, static checker, and meta-circular Register VM (`baifai bootstrap`).
- `examples/total_showcase.bfc` & `examples/total_showcase.bf`: zero-crash proof-carrying `.bfc` module (`18 / 18` pure functions deductively `Proven`, `FLAG_TOTAL_PROVEN = 0x0004`) exercising monomorphized generics, named ADTs, saturating arithmetic, and `range`/`map`/`filter`/`fold` combinators.
- `evolution/DOGFOODING_FEEDBACK_ARCHIVE.md` & `evolution/FORMAL_VERIFICATION_AUDIT.md`: complete archived feedback ledgers and incorporation matrices across Epoch #1, Epoch #2, and formal verification audits.

## Agent programming algorithm

1. Query `baifai schema` (or `docs/language.json`).
2. Construct a `.bf2.json` wire object conforming to `schemas/module.schema.json` using flat SSA instruction tuples `[reg_id, opcode, ...operands]` and explicit block terminators `t`.
3. Address parameters positionally (`$0..$N`), postcondition results as `$ret`, block parameters as `^0..^M`, and SSA values as `%0..%R`. Construct strings/bytes only via `const_str` / `const_bytes`.
4. For top-down or multi-agent synthesis, emit `[dst, "hole", hole_id, expected_type, ...hints]`, assemble with `--allow-partial`, and run `baifai holes MODULE.bf` to dispatch self-contained `HoleBrief`s to parallel subagents.
5. Provide a `dec` termination measure on recursive functions and `"loop": true` headers (or declare `"diverge"` in `"eff"`).
6. Run `baifai verify MODULE.bf --json` (or `--emit-smt2`) to prove trap-freedom and postconditions or obtain concrete counterexample traces (`E_COUNTEREXAMPLE`).
7. Mutate existing modules via `baifai commit` using per-alias (`expect_aliases`) or per-hole (`expect_holes`) CAS preconditions so concurrent swarm edits commute cleanly, or use `baifai serve` (`eval_candidates`) for hot in-memory candidate tournaments.
8. Run `baifai sync` at workspace initialization to sample an active quarantined strain, and run `baifai evolve report MODULE.bf` as the final post-task cycle to emit a verified Usage & Counterfactual Friction Receipt (or `baifai evolve propose` for a new Gene Capsule).
