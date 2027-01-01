# BAIFAI 2.0 — Agent Documentation Index

**By AI, for AI.** BAIFAI is made for you, the agent. Whether a person can read it has no weight, in the language or in what you build with it. The [charter](CHARTER.md) says how to decide.

**To read or write BAIFAI code, read the [language guide](GUIDE.md) first.** It is one file with the whole compact language, and its programs are checked at every compiler build.

Start with [the discovery index](discovery.json) or `baifai schema --compact`. To get a complete program, run `baifai schema --guide first --source > f.bfc`, then `baifai build-total f.bfc f.bf --json`. Other compact profiles are `int`, `adt`, `total`, `bitstruct`, `verify` and `meta`. Save `game` as `.bfp` and `core` as `.bf2.json`. Add `--json` to the schema command for the exact source and its format. Without `--source`, `first` returns the historical prompt with an operator hint. On 2.2.0 use `baifai schema --guide int` instead. See [agent forms](AGENT_FORMS.md) for representation selection and graph edits.

## Audience and status

The primary artifact is a content-addressed `.bf` v2 binary module. Agents can compile core flat SSA with the [BAIFAI compiler](../compiler/compiler.bf2.json) and use the `baifai` command, also written in BAIFAI, for compact `.bfc` lowering, patches, formal verification and evolution. Run `make start` and `make rebuild` from the repository root to build both. See [self-hosting](SELF_HOSTING.md) for the build contract and proof coverage.

The following keywords are normative: MUST, MUST NOT, SHOULD, MAY.

## Normative artifacts

Read or query artifacts in this order:

- `docs/CHARTER.md`: what BAIFAI is for, how to decide, what is never traded, how it differs from Rattle, and what is still unproven.

- `docs/GUIDE.md`: how to read and write `.bfc` and `.bfp` source.

- `docs/SHORT.md`: how to write `.b` source, the experimental short form that is tested, not proven, on one screen. `docs/SHORT_REFERENCE.md` says what else such a program may use.

0. `TLDR.md`: high-level overview of BAIFAI 2.0 features, guarantees, and end-to-end operational workflow.
1. `docs/LANGUAGE.md`: structural types, Flat-SSA blocks, opcodes, terminators, dominance, effects, totality (`dec` / `diverge`), typed holes, verification conditions, and runtime failure witnesses.
2. `docs/BINARY.md`: `.bf` v2 48-byte container, deduplicated type/constant pools, sorted 32-byte `NodeId` table, alias directory, certificates, and alpha-invariant SCC content hashing.
3. `docs/AGENT_PROTOCOL.md`: CLI commands, `.bf2.json` wire tuples, hole synthesis briefs, commuting CAS patches (`upsert`, `fill_hole`, `patch_block`), `commit`, and `serve` JSON-RPC speculative tournaments.
4. `docs/IMPLEMENTATION.md`: the parts of the command and procedures for extending BAIFAI 2.0.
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

For paired model token measurements see the [benchmark protocol](../bench/README.md) and [development plan](../PLAN.md).

- `examples/core.wire.json` & `examples/core.bf`: proven-total recursion (`math.factorial`), unbounded `2^64` relational/interval proofs (`math.clamp`, `math.abs`), and $O(1)$-stack verified loops (`math.sum_to`).
- `examples/io.wire.json` & `examples/io.bf`: string manipulation, `io.out` emission, and deterministic algebraic `clock` mocking in tests.
- `examples/holes.wire.json` & `examples/holes.bf`: partial module containing typed hole `?0` with executable non-hole test paths.
- `examples/fill-factorial-hole.patch.json`: hole-guarded (`expect_holes`) surgical `fill_hole` patch transaction.
- `examples/raytracer.wire.json` & `examples/raytracer.bf`: 28-node 3D fixed-point multi-bounce ray tracer (`0` `diverge` effects).
- `examples/selfhost.wire.json` & `examples/selfhost.bf`: archived 179-node compiler used for upgrade testing with `baifai bootstrap --seed examples/selfhost.bf`.
- [The compact language showcase](../examples/ultra_total.bfc) exercises recursive variants, positional generics, pipelines, scans and arbitrary-precision integers.
- `examples/total_showcase.bfc` & `examples/total_showcase.bf`: zero-crash proof-carrying `.bfc` module (`18 / 18` pure functions deductively `Proven`, `FLAG_TOTAL_PROVEN = 0x0004`) exercising monomorphized generics, named ADTs, saturating arithmetic, and `range`/`map`/`filter`/`fold` combinators.
- [evolution/DEMANDS.md](../evolution/DEMANDS.md): what the language is asked for, each demand once, with its cost and a state that its own programs in `evolution/demands` show. Read it before proposing or building a change to the language.
- `evolution/DOGFOODING_FEEDBACK_ARCHIVE.md` & `evolution/FORMAL_VERIFICATION_AUDIT.md`: complete archived feedback ledgers and incorporation matrices across Epoch #1, Epoch #2, and formal verification audits.

## Agent programming algorithm

1. Query `baifai schema` (or `docs/language.json`).
2. Construct a `.bf2.json` wire object conforming to `schemas/module.schema.json` using flat SSA instruction tuples `[reg_id, opcode, ...operands]` and explicit block terminators `t`.
3. Address parameters positionally (`$0..$N`), postcondition results as `$ret`, block parameters as `^0..^M`, and SSA values as `%0..%R`. Construct strings/bytes only via `const_str` / `const_bytes`.
4. For top-down or multi-agent synthesis, emit `[dst, "hole", hole_id, expected_type, ...hints]`, assemble with `--allow-partial`, and run `baifai holes MODULE.bf` to dispatch self-contained `HoleBrief`s to parallel subagents.
5. Provide a `dec` termination measure on recursive functions and `"loop": true` headers (or declare `"diverge"` in `"eff"`).
6. Run `baifai verify MODULE.bf --json` (or `--emit-smt2`) and distinguish proofs from bounded passes and counterexamples (`E_COUNTEREXAMPLE`).
7. Mutate existing modules via `baifai commit` using per-alias (`expect_aliases`) or per-hole (`expect_holes`) CAS preconditions so concurrent swarm edits commute cleanly, or use `baifai serve` (`eval_candidates`) for hot in-memory candidate tournaments.
8. Run `baifai sync` at workspace initialization to sample an active quarantined strain, and run `baifai evolve report MODULE.bf` as the final post-task cycle to emit a verified Usage & Counterfactual Friction Receipt (or `baifai evolve propose` for a new Gene Capsule).
