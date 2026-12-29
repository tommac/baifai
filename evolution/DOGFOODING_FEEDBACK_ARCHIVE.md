# BAIFAI 2.0 — Complete Dogfooding & Self-Hosting Evolution Feedback Archive

This ledger permanently archives the complete post-task feedback, empirical telemetry, counterfactual friction witnesses, and incorporation status across BAIFAI 2.0's closed-loop engineering epochs. All machine-verifiable receipts referenced below carry RFC 8032 Ed25519 voter signatures verified by `baifai evolve quarantine` and `python3 verify_baifai_paper.py`.

---

## 1. Summary Reconciliation (`13 / 13` Proposals Accounted & Incorporated)

Machine-clustered backlog: [`evolution/feedback_backlog.json`](feedback_backlog.json)

| # | Proposal Slug | Source Epoch | Category | Lifecycle Status | Incorporation Target |
|---:|---|---:|---|---|---|
| 1 | `wire.type_aliases` | Epoch #1 (Ray Tracer) | `token_boilerplate` | `active_gene` | [`genes/wire.type_aliases/gene.json`](../genes/wire.type_aliases/gene.json) (`gene-cc1d7ffc2c97be54`) + native `.bfc` `type Name = ...` |
| 2 | `tactic.tuple_bound_sampling` | Epoch #1 (Ray Tracer) | `verifier_fuzzer_starvation` | `active_gene` | [`genes/tactic.tuple_bound_sampling/gene.json`](../genes/tactic.tuple_bound_sampling/gene.json) (`gene-2c71dc113497bad8`) |
| 3 | `core.verified_contract_elision` | Epoch #1 (Ray Tracer) | `perf_bottleneck` | `integrated_core` | Separate `contract_steps` budget + `--trust-verified-contracts` in [`src/vm.rs`](https://github.com/tommac/baifai/blob/v2.2.0/src/vm.rs) |
| 4 | `core.cfg_cycle_backedge_check` | Epoch #1 (Ray Tracer) | `false_positive_static_check` | `integrated_core` | Hecht–Ullman dominator back-edge reducibility check in [`src/check.rs`](https://github.com/tommac/baifai/blob/v2.2.0/src/check.rs) |
| 5 | `wire.tuple_unpack` | Epoch #1 (Ray Tracer) | `ssa_ergonomics` | `active_gene` | [`genes/wire.tuple_unpack/gene.json`](../genes/wire.tuple_unpack/gene.json) (`gene-5c4ac9f8fc406f55`) |
| 6 | `tactic.tuple_scalarize` | Epoch #1 (Ray Tracer) | `verifier_false_unproven` | `active_gene` | [`genes/tactic.tuple_scalarize/gene.json`](../genes/tactic.tuple_scalarize/gene.json) (`gene-fbf93adbdf6010cb`) + generalized `tactic.adt_scalarize` |
| 7 | `prelude.fixed_point` | Epoch #1 (Ray Tracer) | `token_boilerplate` | `active_gene` | [`genes/prelude.fixed_point/gene.json`](../genes/prelude.fixed_point/gene.json) (`gene-dd07a1a709fbfe70`, `3/3` `Proven`) |
| 8 | `ir_v2_1.i128_mul_shr_and_det_f64` | Epoch #1 (Ray Tracer) | `ir_v2_1_numeric_intrinsics` | `queued_next_ir_version` (+ `.bfc` intrinsic) | Total limb-decomposed `(mul_shr a b k)` & `(mul_shr_q12 a b)` incorporated in [`src/compact.rs`](https://github.com/tommac/baifai/blob/v2.2.0/src/compact.rs); native `.bf` v3 `f64` opcode queued to preserve `.bf` v2 binary stability |
| 9 | `ir_v2_1.binary_emit_bytes_and_i64_to_str` | Epoch #1 (Ray Tracer) | `ir_v2_1_io_and_formatting` | `queued_next_ir_version` (+ `.bfc` intrinsics) | Total deductively `Proven` `(i64_to_str x)` & `(u8_list_to_bytes xs)` incorporated in [`src/compact.rs`](https://github.com/tommac/baifai/blob/v2.2.0/src/compact.rs); raw `io.write_bytes` opcode queued for `.bf` v3 |
| 10 | `core.persistent_cow_list` | Epoch #2 (Self-Host) | `perf_bottleneck` | `integrated_core` | 256-way copy-on-write persistent chunked list (`Rc<Vec<Rc<Vec<RuntimeValue>>>>`) in [`src/vm.rs`](https://github.com/tommac/baifai/blob/v2.2.0/src/vm.rs) |
| 11 | `wire.compact_bfc` | Epoch #2 (Self-Host) | `token_boilerplate` | `integrated_core` | Prefix S-expression `.bfc` wire assembler/disassembler (`baifai compact`) in [`src/compact.rs`](https://github.com/tommac/baifai/blob/v2.2.0/src/compact.rs) (`-94.0%` vs V1, `-69.6%` vs `.bf2.json`) |
| 12 | `wire.generics_adts_combinators` | Epoch #2 (Self-Host) | `ssa_ergonomics` | `integrated_core` | Parametric generics `fn f [T]`, `adt Name [T]`, saturating ops, & total `range`/`map`/`filter`/`fold` in [`src/compact.rs`](https://github.com/tommac/baifai/blob/v2.2.0/src/compact.rs) |
| 13 | `core.total_proof_gate` | Epoch #2 (Self-Host) | `totality_and_safety_gate` | `integrated_core` | Zero-Crash Proof-Carrying Total Mode (`baifai build-total` / `--strict-total`, `FLAG_TOTAL_PROVEN = 0x0004`) in [`src/verify.rs`](https://github.com/tommac/baifai/blob/v2.2.0/src/verify.rs) & [`src/binary.rs`](https://github.com/tommac/baifai/blob/v2.2.0/src/binary.rs) |

---

## 2. Epoch #1 Feedback Report — 28-Node 3D Fixed-Point Multi-Bounce Ray Tracer

- **Artifacts:** [`examples/raytracer.wire.json`](../examples/raytracer.wire.json), [`examples/raytracer.bf`](../examples/raytracer.bf), [`paper/figures/baifai_raytracer_render.png`](../paper/figures/baifai_raytracer_render.png)
- **Signed Receipts:**
  - [`epochs/epoch-001/receipts/raytracer_baseline.receipt.json`](epochs/epoch-001/receipts/raytracer_baseline.receipt.json)
  - [`epochs/epoch-001/receipts/raytracer_tuple_scalarize.receipt.json`](epochs/epoch-001/receipts/raytracer_tuple_scalarize.receipt.json)
  - [`epochs/epoch-001/receipts/raytracer_tuple_bound_sampling.receipt.json`](epochs/epoch-001/receipts/raytracer_tuple_bound_sampling.receipt.json)

### 2.1 Measured Session Telemetry

| Metric | Value | Observation |
|---|---:|---|
| **Nodes Authored** | `28` (`25` `fn`, `3` `test`) | `.bf` binary size: `11,453` bytes (`3.09x` compression vs `35,435`-byte compact `.bf2.json`) |
| **JSON Syntax / Nesting Errors** | **`0`** | Zero brace or tuple-nesting mistakes on first assembly pass |
| **Static Check Repair Turns** | **`1`** (`4` diagnostics batched) | All 4 initial CFG/arity issues localized in one pass with exact `alias#body/bN` coordinates |
| **Verification Lift (Epoch #1)** | `4 -> 10` `PROVEN` (`0` `REFUTED`) | `tactic.tuple_scalarize` lifted deductive proofs `+150%`; `tactic.tuple_bound_sampling` cured `0/64` fuzzer starvation and exposed a real multi-bounce ray-horizon defect |
| **`240x160` RGB Frame VM Steps** | `376,758,857` | Deterministic execution with `0` `diverge` effects |

### 2.2 Detailed Bottlenecks Identified & Resolutions

1. **Repeated Structural Compound Types (`wire.type_aliases`):** `Option<Hit>` had to be repeated 16 times inline in `.bf2.json`. *Incorporated* via `wire.type_aliases` (`"types": {"OptHit": ...}`, `"&OptHit"`) and first-class `type` / `adt` declarations in `.bfc`.
2. **Rejection-Sampling Starvation on Nested Tuple Preconditions (`tactic.tuple_bound_sampling`):** Unconstrained 64-bit sampling of `Vec3` parameters had probability $(2^{19}/2^{64})^6 \approx 2^{-270}$ of satisfying `vec3.in_bounds`, producing `0/64` tested cases on `rt.trace_ray`. *Incorporated* via `tactic.tuple_bound_sampling`, which extracts field bounds across validator calls, immediately reaching `64/64` admissible cases and catching an actual secondary-ray horizon overflow before runtime.
3. **Inner-Loop Contract Re-Evaluation Overhead (`core.verified_contract_elision`):** Runtime `pre` checks on `vec3.*` accounted for `>55%` of total VM steps. *Incorporated* in [`src/vm.rs`](https://github.com/tommac/baifai/blob/v2.2.0/src/vm.rs) by billing pure contract checks to a separate `contract_steps` counter and eliding redundant `pre` checks on deductively `Proven` callees under `--trust-verified-contracts`.
4. **Lexical Block-Index False Positives (`core.cfg_cycle_backedge_check`):** Placing an early-return sink `b1` before `b2` triggered `E_UNSTRUCTURED_LOOP` on `b2 -> b1` under naive `dst_idx <= src_idx`. *Incorporated* in [`src/check.rs`](https://github.com/tommac/baifai/blob/v2.2.0/src/check.rs) via exact Hecht–Ullman dominator back-edge detection.
5. **Repetitive Tuple Projections & Unit-Payload Match Trampolines (`wire.tuple_unpack`):** *Incorporated* via multi-destination `[[0, 1, 2], "unp", "$0"]` and payload-discarding `["drop", target_block]` lowering.
6. **Product-Type Blindness in Tier-1B DBM Prover (`tactic.tuple_scalarize` / `tactic.adt_scalarize`):** *Incorporated* via SSA product scalarization (`4 -> 10` `Proven` functions on `raytracer.bf`) and generalized multi-block path-guarded Sum/ADT scalarization (`18/18` `Proven` on `total_showcase.bf`).
7. **Wide Fixed-Point `(a * b) >> k` Dynamic Range (`mul_shr` / `mul_shr_q12`):** Computing `(a * b) >> 12` directly in 64-bit `i64` restricted operands to $\pm 2^{30}$. *Incorporated* in `.bfc` ([`src/compact.rs`](https://github.com/tommac/baifai/blob/v2.2.0/src/compact.rs)) as total, deductively `Proven` limb-decomposed `(mul_shr a b k)` and `(mul_shr_q12 a b)` over pure `.bf` v2 opcodes (widening exact Q51.12 non-overflowing range to $\pm 2^{36}$ while saturating safely across all $2^{64}$ inputs); native IEEE-754 `f64` binary opcodes remain queued for `IR_VERSION = 3`.
8. **Decimal Formatting & Raw Byte-Buffer Packing (`i64_to_str` / `u8_list_to_bytes`):** *Incorporated* in `.bfc` ([`src/compact.rs`](https://github.com/tommac/baifai/blob/v2.2.0/src/compact.rs)) as total, deductively `Proven` 19-digit structural-fold `(i64_to_str x)` and 256-byte-LUT `(u8_list_to_bytes xs)` combinators over pure `.bf` v2 opcodes; raw binary stdout `io.write_bytes` remains queued for `IR_VERSION = 3`.

---

## 3. Epoch #2 Feedback Report — 179-Node Self-Hosting Compiler/VM & Zero-Crash `.bfc`

- **Artifacts:** [`examples/selfhost.wire.json`](../examples/selfhost.wire.json), [`examples/selfhost.bf`](../examples/selfhost.bf), [`examples/total_showcase.bfc`](../examples/total_showcase.bfc), [`examples/total_showcase.bf`](../examples/total_showcase.bf)
- **Signed Receipts:**
  - [`epochs/epoch-002/receipts/selfhost_bootstrap.receipt.json`](epochs/epoch-002/receipts/selfhost_bootstrap.receipt.json)
  - [`epochs/epoch-002/receipts/total_showcase_bfc.receipt.json`](epochs/epoch-002/receipts/total_showcase_bfc.receipt.json)

### 3.1 Measured Session Telemetry

| Metric | Value | Observation |
|---|---:|---|
| **Self-Hosting Toolchain Nodes** | `179` (`180` aliases, `0` `diverge`, `0` holes) | `169,121` `.bf` bytes vs `960,968` `.bf2.json` bytes (`5.68x` binary compression) |
| **Fixed-Point Bootstrap** | `Stage2 == Stage1` bit-for-bit | `143,098,200` VM steps; `SHA-256 = be62f1b7813237ee...` |
| **`.bfc` Token Reduction** | `-94.0%` vs V1 JSON; `-69.6%` vs `.bf2.json` | Full `raytracer.bf` disassembles to `5,218` `.bfc` tokens vs `17,155` `.bf2.json` tokens with bit-identical `.bf` roundtrip |
| **Zero-Crash Proof Showcase** | `18 / 18` pure `fn` deductively `Proven` | `FLAG_TOTAL_PROVEN = 0x0004` embedded in `.bf` header and verified on load |

### 3.2 Detailed Bottlenecks Identified & Incorporated

1. **$O(N^2)$ Arena Append Bottleneck During Self-Compilation (`core.persistent_cow_list`):** Building a 35,000+ token AST arena with flat `Vec` cloning required quadratic copying during `Stage-1 -> Stage-2` self-compilation. *Incorporated* in [`src/vm.rs`](https://github.com/tommac/baifai/blob/v2.2.0/src/vm.rs) via a 256-element persistent copy-on-write chunked vector (`PersistentList`), preserving 100% value semantics while making `list_push` and `list_set` $O(N / 256)$.
2. **JSON Punctuation Overhead at 179-Node Scale (`wire.compact_bfc`):** Even flat `.bf2.json` spends ~62% of bytes on JSON quotes, commas, and colons across a 960 KB compiler wire file. *Incorporated* in [`src/compact.rs`](https://github.com/tommac/baifai/blob/v2.2.0/src/compact.rs) via the `.bfc` prefix S-expression compact wire format (`baifai assemble *.bfc`, `baifai compact *.bf`, `baifai inspect --compact`), achieving lossless bit-identical `.bf` roundtrip.
3. **Monomorphic Boilerplate Across AST/Type Tables (`wire.generics_adts_combinators`):** Writing separate option/result unwrappers and index-decremented `while` loops across 179 compiler functions created avoidable instruction repetition. *Incorporated* in [`src/compact.rs`](https://github.com/tommac/baifai/blob/v2.2.0/src/compact.rs) via monomorphized generic functions (`fn name [T ...]`), named algebraic data types (`adt Name [T ...]`), saturating arithmetic (`sadd`, `ssub`, `smul`, `sdiv_or`, `smod_or`, `clamp`), and structural-induction-proven collection combinators (`range`, `map`, `filter`, `fold`).
4. **Enforcing Deductive Zero-Crash Compilation (`core.total_proof_gate`):** Standard `baifai verify` permitted `BoundedPass` functions alongside `Proven` ones unless manually inspected. *Incorporated* via `baifai build-total` / `baifai verify --strict-total` ([`src/verify.rs`](https://github.com/tommac/baifai/blob/v2.2.0/src/verify.rs), [`src/binary.rs`](https://github.com/tommac/baifai/blob/v2.2.0/src/binary.rs)), rejecting any module with holes, `diverge`, reachable traps, or un-`Proven` pure functions and stamping `FLAG_TOTAL_PROVEN = 0x0004` into the 48-byte `.bf` header.
