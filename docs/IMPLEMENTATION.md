# BAIFAI 2.0 — Implementation and Modification Guide for Agents

## 1. Crate Architecture (`edition = "2021"`, `version = "2.0.0"`)

| Module | Responsibility |
|---|---|
| `src/ir.rs` | `NodeId`, structural `Type`, `Effect`, `Operand`, `InstOp`, `Terminator`, `Region`, `Node`, `VerificationCert`, `Module` |
| `src/hash.rs` | Alpha-canonical structural byte serialization, Tarjan SCC resolution, `NodeId` / `SccId` / `program_id` SHA-256 verification |
| `src/binary.rs` | 48-byte `.bf` v2 container, deduplicated Type/Constant pools, sorted Node/Alias sections, PID+nonce atomic file I/O |
| `src/wire.rs` | Compact `.bf2.json` flat-tuple assembler, batch SCC linker, canonical `inspect` serializer |
| `src/check.rs` | Iterative CFG dominators, structural typing, effect subsetting, `diverge`/`dec` totality enforcement, batched diagnostics with `in_scope` |
| `src/holes.rs` | `HoleBrief` extraction (`in_scope` dominating defs, `path_conditions`, `post_goal`) |
| `src/vm.rs` | Contiguous register-file VM, total string/collection ops, algebraic test mocks, `assert` decomposition, `FailureWitness`, pure `ExecutionTrace` |
| `src/verify.rs` | Tier-1A finite exhaustion, Tier-1B Difference-Bound Matrix (`i128` Zone) prover, Tier-1C SplitMix64 boundary adversary, Tier-2 portable `QF_BV` SMT-LIB 2.6 emitter/driver |
| `src/cache.rs` | Content-addressed persistent check cache with collision-safe atomic persistence |
| `src/agent.rs` | Commuting CAS `apply_patch` (`upsert`, `fill_hole`, `patch_block`), DAG caller propagation, reachability GC, `graph`, `query`, `language_schema` |
| `src/serve.rs` | Stateful JSON-RPC daemon (`DaemonState`, `fork`, `eval_candidates` tournament ranking) |
| `src/compiler.rs`, `src/main.rs` | Pipeline orchestration and CLI |

## 2. Adding an Opcode

Update atomically:
1. `InstOp` (`opcode_name`, `operands`, `remap_regs`) in `src/ir.rs`.
2. Canonical hash encoding in `src/hash.rs`.
3. Binary tag encode/decode and pool collection in `src/binary.rs`.
4. Tuple parse/serialize in `src/wire.rs`.
5. Static typing/effects and `infer_region_types` in `src/check.rs`.
6. Register VM execution and witness operands in `src/vm.rs`.
7. DBM abstract transfer and `QF_BV` SMT-LIB2 lowering in `src/verify.rs` (if pure arithmetic/logical).
8. `language_schema()` in `src/agent.rs` (`baifai schema > docs/language.json`) and conformance tests.

## 3. Release Verification Checklist

```text
cargo fmt --check
cargo test
cargo clippy --all-targets -- -D warnings
cargo build --release
```
