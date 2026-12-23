# URGENT: BAIFAI Language, Compiler & GPU-ABI Improvement Proposals

**Status:** `URGENT` (`3 × P0 Blockers`, `3 × P1 High-Leverage Accelerators`)  
**Originating Workload:** *KILL THE ROOM*, a private 4K (`3840×2160`) 3D game project with its rules authored 100% in BAIFAI (`.bfp`), totaling **9 modules**, **97 verified declarations**, and **36,675 visible `o200k_base` tokens** (`world_sim.bf` `program_id`: `810263a05295d06884ca23542c3390fc6d8f4edccf3b6894fcd771b59636d418`, `total_proven: true`).  
**Machine-Readable Artefacts:**
- Cryptographically bound `EvolutionReceipt`: `target/kill_the_room/urgent_feedback.receipt.json`
- Clustered BAIFAI evolution backlog: `target/kill_the_room/urgent_backlog.json`
- Iteration ledger rows: [`evolution/ITERATIONS.md`](evolution/ITERATIONS.md) (`Game URGENT ...` entries)

---

## Executive Summary for the BAIFAI Core Team

BAIFAI's arity-prefix `!bf2p` surface (`!rec`, `!tbl`, `!codec`, `!fsm`, `!use`), strict linear-time modular totality verifier (`build-total`), and four-target code generator (`bindgen` -> JS/Wasm, freestanding C11/PS5, Go, WGSL) enabled shipping a playable, crash-free 4K open-world comedy life-simulation game with **zero parenthesis repair turns** and **100% totality proof coverage**.

However, pushing BAIFAI into **PlayStation 5 commercial-grade, real-time 3D open-world simulation** exposed **six urgent language and toolchain bottlenecks** that currently force massive token expenditure, scalar SSA instruction expansion, or `~110 s` self-hosted guest-VM rebuild stalls:

| Priority | Proposed Gene / Subsystem | Witness Node in `world_sim.bf` | Measured Friction Today | Projected Target |
|---|---|---|---|---|
| **URGENT P0** | `gpu.scene_graph_and_gltf_abi` | `app_key_scene_preset` (`32` SSA) + `app_fragment_shader` | `9,673` `o200k_base` tokens of raw GLSL strings + procedural primitive meshes | `<= 6` SSA scene dispatch; `< 1,800` tokens; native glTF/skinning/FACS/WebGPU/PS5 IR |
| **URGENT P0** | `sim.ecs_soa_spatial_slab` | `active_interior_venue` (`66` SSA) | `66` unrolled SSA ops for 8 buildings; immutable list copies block 2,000+ 60 Hz entities | `<= 8` SSA ops; `4,096` entities stepped in `< 0.4 ms` with `0` heap allocs |
| **URGENT P0** | `math.vec_mat_quat_fx` | `step_city_vehicle` (`77` SSA) | `77` scalar SSA ops + manual Bhaskara parabolic `sin_mrad_q12` / `mul_shr_q12` | `<= 16` SIMD-lowered SSA ops (`SIMD128` / `AVX2` / `NEON` / `PS5` / `WGSL`) |
| **URGENT P1** | `wire.type_directed_field_resolution` | `step_player_kinematics` (`16` SSA) | `E_COMPACT_SYNTAX: ambiguous field '.z_fx12'` across imported `!rec` schemas | `<= 6` SSA ops; static-type-directed `.field` & multi-field `upd` across `!use` graphs |
| **URGENT P1** | `selfhost.native_aot_and_dynamic_link` | `use_home_furniture` (`58` SSA) | `~110 s` rebuild (`100M+` interpreted register-VM steps per leaf module edit) | `< 1.0 s` incremental rebuild (`100×` speedup) via verified native AOT guest + `.bf` dynamic link |
| **URGENT P1** | `net.realtime_replication_and_media_abi` | `StageTelemetry.enc` (`54` SSA) | `54` SSA rows per 23-byte packet + bespoke Rust/JS WebSocket & WebRTC room glue | `<= 8` SSA rows; declarative `!replicate` rollback netcode + `net.ws_room` & `media.spatial_webrtc` |

---

## Detailed Engineering Specifications

### 1. `[URGENT P0]` `gpu.scene_graph_and_gltf_abi` — Native Typed 3D Scene-Graph, Skinned Human/Vehicle Asset & GPU Command-Buffer IR

- **Measured Evidence:** `shader_4k_scenes.bfp` consumes **`9,673` visible `o200k_base` tokens** (`26.4%` of the entire 9-module game!) embedding raw GLSL ES 3.0 strings inside `app_fragment_shader` (`node_id`: `43e36f30650492c5...`), while `app_key_scene_preset` (`node_id`: `b1a3b48f30a8817b...`) takes `32` SSA instructions and `src/bindgen.rs` (`emit_app4k_html`) must synthesize primitive procedural meshes on the host. Raw shader strings are opaque to `baifai build-total`, cannot type-check uniform/attribute bindings against `!rec` layouts, and cannot stream multi-megabyte binary glTF 2.0 character meshes, 64-bone skeletal animations, or 52-channel FACS facial blendshapes required for realistic PS5 human comedians.
- **Proposed BAIFAI Surface & IR Extensions:**
  1. **Asset & Buffer Descriptors (`!mesh`, `!skeleton`, `!blend`, `!material`):** Content-addressed binary asset pins (`sha256` + vertex/index/bone-count bounds) verified at compile time so out-of-bounds bone palette indices or morph weights are statically refuted by `build-total`.
  2. **Typed Shader & Compute Functions (`!gpu_fn` / `!render_pass`):** Express vertex, skeletal-skinning, PBR surface shading, shadow cascade, and post-process kernels directly in BAIFAI SSA over fixed/float vector registers, lowering simultaneously to **WebGPU WGSL**, **WebGL2 GLSL ES 3.0**, and **PS5 Prospero AGC/GNM shader/command packets**.
  3. **Instanced GPU Draw Packet Buffer (`DrawStream`):** Let pure-BAIFAI `app_render` emit a flat, totality-checked typed instance slab consumed zero-copy by `DrawIndexedIndirect` in Wasm/WebGPU and native C11/PS5.
- **Decisive Acceptance Test:** Author a 64-bone skinned human comedian + FACS facial animation + PBR neon street pass purely in BAIFAI with zero raw GLSL string literals, prove all buffer/bone indices trap-free under `build-total`, verify bit-identical draw-packet layout across WebGPU and C11, and reduce `shader_4k_scenes.bfp` below `1,800` `o200k_base` tokens.

---

### 2. `[URGENT P0]` `sim.ecs_soa_spatial_slab` — Linear Fixed-Capacity SoA Entity Slabs & Deterministic `O(1)` Spatial Hash Joins

- **Measured Evidence:** Checking which of just `8` walk-in city buildings contains `(x_fx12, z_fx12)` expanded `active_interior_venue` (`node_id`: `31fd80e1c200f99b...`) to **`66` SSA instructions**. In an open-world city with `2,000–4,096` live traffic cars, pedestrians, club crowds, bouncers, and pursuing police cruisers at `60 Hz`, persistent functional lists and `O(N)` table scans create unsustainable SSA bloat and memory traffic.
- **Proposed BAIFAI Surface & IR Extensions:**
  1. **Linear Fixed-Capacity SoA Slabs (`!slab 4096 TrafficCar(x:I z:I vx:I vz:I yaw:I wanted:I ...)`):** Backed by contiguous, cache-line-aligned Structure-of-Arrays columns with uniqueness/linearity enforced by the typechecker (in-place mutation under single-owner token, zero heap allocation, deterministic fixed capacity for totality verification).
  2. **Deterministic Spatial Grid Intrinsics (`slab_spatial_index`, `slab_spatial_join`, `slab_nearest_k`):** Integer cell-hashed 2D/3D broadphase (`cell_shift_q12`) with canonical entity-ID tie-breaking so neighborhood queries, carjacking proximity, pedestrian collision avoidance, and police sightcones run in `O(1)` amortized time and remain bit-identical across CPU threads and GPU compute workgroups.
  3. **Data-Parallel Pure Kernel (`slab_map_par`):** Applies a `total_proven` pure function over active slab rows, lowering to SIMD loops in C11/Wasm and `@compute @workgroup_size(64)` shaders in WGSL/PS5.
- **Decisive Acceptance Test:** Simulate `4,096` vehicles and pedestrians with 2D OBB collisions and 3-Star police sightcone queries in `< 0.4 ms` per `60 Hz` tick in freestanding C11 (`-O3`) and Wasm with `0` heap allocations, while collapsing `active_interior_venue` from `66` to `<= 8` SSA instructions.

---

### 3. `[URGENT P0]` `math.vec_mat_quat_fx` — Hardware-Lowered Fixed-Point Vector, Matrix, Quaternion & CORDIC Trig Intrinsics

- **Measured Evidence:** `step_city_vehicle` (`node_id`: `6006fb61fc64c8f6...` in `city_and_driving.bfp`) required **`77` scalar SSA instructions** plus hand-authored Bhaskara parabolic trig approximations (`sin_mrad_q12`, `cos_mrad_q12`) and manual shift-multiply helpers (`mul_shr_q12`) just to step 2D Ackermann steering and handbrake drift.
- **Proposed BAIFAI Surface & IR Extensions:**
  1. **Primitive Fixed-Point Vector/Quaternion Types (`v2q12`, `v3q12`, `v4q12`, `quatq12`, `mat4q12`):** Unboxed value types with saturating and wrapping Q20.12 / Q16.16 lanes.
  2. **Deterministic Physics & Geometry Intrinsics:**
     - `fx_sincos_mrad(angle_mrad) -> v2q12` (exact bounded CORDIC / minimax polynomial, `<= 1` Q12 ULP, bit-identical across x86_64, ARM64, Wasm, and WGSL — never host `libm` float).
     - `v3_dot_q12`, `v3_cross_q12`, `v3_norm_q12`, `quat_rot_q12`, `mat4_trs_q12`.
     - `aabb_sweep_q12` / `obb2_mtv_q12` returning `(hit_time_q12, normal_x_q12, normal_z_q12)` for single-instruction swept vehicle/building collision response.
  3. **Verifier Integration:** Built-in DBM interval bounds on `fx_sincos_mrad` (`[-4096, 4096]`) and normalized vectors so `build-total` discharges physics kinematics in `O(1)` without path explosion.
- **Decisive Acceptance Test:** Cut `step_city_vehicle` from `77` to `<= 16` SSA instructions, verify bit-identical `100,000`-tick drift trajectories across Node/Wasm, Clang C11 (`x86_64` + `arm64`), Go, and WGSL, and prove all bounds automatically under `build-total`.

---

### 4. `[URGENT P1]` `wire.type_directed_field_resolution` — Static-Type-Directed `.field` Projection & Multi-Field `upd` Record Lenses

- **Measured Evidence:** When `city_and_driving.bfp` (`VehicleState`) was linked into `world_sim.bfp` (`PlayerTransform`), `bf2p` rejected shared coordinate field names with `error[E_COMPACT_SYNTAX]: ambiguous field '.z_fx12' across multiple !rec layouts`, forcing manual disambiguation prefixes (`vx_fx12`, `vz_fx12`). Meanwhile `step_player_kinematics` (`16` SSA rows) and `use_home_furniture` (`58` SSA rows) must chain single-field `upd` operations or full record constructors.
- **Proposed BAIFAI Surface & IR Extensions:**
  1. Defer `.field` and `upd* RecExpr (f1 v1 f2 v2 ...)` index resolution in `bf2p` from lexical pre-lowering to the **bidirectional type-inference pass**, resolving field indices strictly against the inferred static `!rec` type of the receiver expression (across transitive `!use` imports).
  2. Support multi-field atomic record lens updates `(upd RecExpr f1 v1 f2 v2 ...)` that unpack and repack the underlying tuple once (`O(1)` SSA tuple construction instead of `k` chained unpack/repack instructions).
- **Decisive Acceptance Test:** Compile two imported `!rec` schemas sharing `.x_fx12`, `.y_fx12`, `.z_fx12`, `.yaw_mrad`, and `.id` in the same expression with zero ambiguity errors, reject an unknown field on the inferred `!rec` with `E_TYPE_FIELD_UNKNOWN`, and reduce `step_player_kinematics` (`16 -> <= 6` SSA) and `use_home_furniture` (`58 -> <= 14` SSA).

---

### 5. `[URGENT P1]` `selfhost.native_aot_and_dynamic_link` — Verified Native AOT Guest Compiler & Separate Section-1 Binary Linking

- **Measured Evidence:** Every `baifai build-total` or `baifai app-build` on the 9-module *Kill the Room* workspace (`36,675` tokens, `97` declarations) runs mandatory cross-checking through `bootstrap/compiler.bf` (`171,823` bytes) on the interpreted register VM, executing **`100M+` VM steps (`~110 seconds` wall-clock)** even when editing a single leaf module.
- **Proposed BAIFAI Toolchain Upgrade:**
  1. **Verified Native AOT Self-Host Runner:** Compile `bootstrap/compiler.bf` ahead-of-time via `baifai bindgen --target c11` (locked to `compiler.bf`'s pinned `program_id` and verified against the 3-stage `baifai bootstrap` fixed point) so guest cross-checking runs at native machine speed (`< 80 ms` instead of `~110 s`) while retaining identical pure-BAIFAI semantics.
  2. **Separate Section-1 `.bf` Binary Linking:** Store exported `!rec`/`!tbl`/`!fn` type signatures and totality certificates in Section 1 of each dependency `.bf`, allowing `build-total` on `world_sim.bfp` to link pre-proven `.bf` imports by pinned `program_id` in `O(imports)` without re-parsing or re-proving unchanged transitive dependency bodies.
- **Decisive Acceptance Test:** Preserve byte-for-byte identical `world_sim.bf` (`810263a05295d06884ca23542c3390fc6d8f4edccf3b6894fcd771b59636d418`) output between the interpreted register VM and the AOT-compiled `bootstrap/compiler.bf` binary, reject any tampered dependency `program_id`, and cut 9-module `baifai app-build` incremental rebuild latency from `~110 s` to `< 1.0 s`.

---

### 6. `[URGENT P1]` `net.realtime_replication_and_media_abi` — Declarative `!replicate` Rollback Netcode & Capability-Typed Live Room / Spatial WebRTC Effects

- **Measured Evidence:** `StageTelemetry.enc` (`node_id`: `da2dfbd6ddfbbdc1...`) compiles to **`54` SSA instructions** for a single 23-byte wire packet, and live multiplayer comedy club sessions (real-time street synchronization, client-predicted driving rollback, `30–200` player virtual comedy club rooms with live comedian WebRTC video + proximity heckle audio, and `65,000`-seat stadium cheer/boo aggregation) currently require host wrapper code in `src/app_host.rs`.
- **Proposed BAIFAI Surface & IR Extensions:**
  1. **Declarative `!replicate` State Schemas:** Extend `!codec` with `!replicate TickState(...)` generating bit-packed XOR/delta snapshots, sequence/ack ring buffers, quantized fixed-point transform channels, and deterministic rollback-and-resimulate harnesses verified for round-trip conservation by `build-total`.
  2. **Capability-Typed Real-Time Effects (`net.ws_room`, `media.spatial_webrtc`):** First-class effect tokens in BAIFAI's effect row system (`eff: ["net.ws_room", "media.spatial_webrtc"]`) modeling room authority, audience tier gating (`club_intimate_200` interactive heckle mic vs. `stadium_65k` aggregated crowd telemetry), and spatial distance attenuation directly in pure-BAIFAI state reducers.
- **Decisive Acceptance Test:** Shrink `StageTelemetry.enc` from `54` to `<= 8` SSA instructions with automatic round-trip proof under `build-total`, simulate 200-client packet loss/reordering with deterministic 8-tick driving rollback convergence, and drive a live WebRTC comedian stage + audience heckle gate with zero custom JS/Rust protocol glue.

---

## Reproducing the Official BAIFAI Evolution Receipt & Backlog Cluster

Run from `/Users/tommaciejewski/code/baifai`:

```bash
# 1. Verify constitutional quarantine & signed population ledger remain intact
./target/release/baifai evolve quarantine --json

# 2. Inspect the cryptographically bound EvolutionReceipt & clustered backlog for world_sim.bf
cat target/kill_the_room/urgent_feedback.receipt.json
cat target/kill_the_room/urgent_backlog.json

# 3. Reconcile all evolution iterations against the rebuilt self-hosted guest compiler
./target/bench-env/bin/python evolution/check_build.py
```

---

## Part II: Bare-Metal Zero-Shell Cloud OS & Cryptographic Native AArch64 Backend Proposals (`Adamant OS 1.0`)

**Originating Workload:** **Adamant OS 1.0** (`https://github.com/tommac/adamant`, `v1.0.0`) — a zero-shell, zero-SSH, Plan 9 / 9front-inspired bare-metal ARM64 UEFI cloud operating system and Native TLS 1.3 (`:443`) Beacon web/DB/agent server qualified live on physical AWS EC2 Graviton (`t4g.nano`, `ami-0c2f257aa13449b90`), totaling **19 pure-BAIFAI `.bfc` modules**, **113 `total_proven` functions** (`program_id`: `b2e7dd19a870731fe73e086e21545b3b86035e9e369209ade55058ef7fe26d94`, `8,922` AArch64 words, `0` B C, `0` B Rust), and **128 Lean 4 (`Arm64.lean`) machine-code equivalence theorems**.

**Machine-Readable Evolutionary Artefacts (Unsigned — `evolution/population.json` untouched):**
- Structured proposal manifest: [`evolution/adamant_os_feedback.json`](evolution/adamant_os_feedback.json)
- Cryptographically hash-bound `EvolutionReceipt` (`8c5474942e0c8eaf...`): `target/adamant_evolution/adamant_os.receipt.json`
- Clustered BAIFAI evolution backlog (`6/6` `candidate_for_synthesis`, `rejected_by_population: 0`): `target/adamant_evolution/adamant_os_backlog.json`
- Dry-run validated pure-BAIFAI `prelude` Gene Capsule (`valid: true`, `100%` `Proven`): `target/adamant_evolution/candidate_genes/prelude.cap_wx_seals` (`gene-a5fb93af47bb8865`)

| Priority | Proposed Gene / Subsystem | Witness Node in `adamant.total.bf` | Measured Friction Today | Projected Target |
|---|---|---|---|---|
| **URGENT P0** | `backend.aarch64_linear_bytes_and_crypto_loops` | `chacha_qr_ab` (`26` SSA) | `185,803` HAL `.S` tokens vs `22,772` `.bfc` tokens; 4-arg straight-line AArch64 backend cannot emit 20/64/255-round crypto or 2 MiB Merkle loops (`~35M` scalar ops/Ed25519 sign) | `<= 6` SSA loop body; `0` lines of crypto `.S`; `Arm64.lean` loop + `&mut bytes[Len]` proofs + ARMv8 SHA/EOR3 intrinsics |
| **URGENT P0** | `wire.binary_frame_and_hal_abi_manifest` | `acp_frame_decide` (`14` SSA) | Manual HAL stack offsets & `.asciz` lengths in `services_http_mcp.S` (`5,539` lines) caused `[sp, #88]`/`[sp, #92]` 64-bit pointer overlap (caught by Unicorn `W^X` MMU) & `#13` vs `#11` `"deny_mask"` bug | `<= 4` SSA ops; `!codec` -> AArch64 64-byte `ADMNTACP` binary tensor codecs + generated 8-byte-aligned `.equ`/`sizeof_str` `.inc` ABI header |
| **URGENT P1** | `wire.bitstruct_capabilities_and_ptes` | `mmu_pte_attr` (`25` SSA) + `cap_pack` (`20` SSA) | Manual numeric `(bits ...)` / `(putbits ...)` offsets across 5–9 bitfields in ARMv8 `W^X` PTEs, Plan 9 `rfork` seals, CoW superblocks (`27` SSA), and `sys_apply_config` (`55` SSA) | `<= 6` SSA ops; zero-cost `bitstruct` with `E_BITSTRUCT_OVERLAP` static check (`prelude.cap_wx_seals` `gene-a5fb93af47bb8865` dry-run validated) |
| **URGENT P1** | `tactic.acyclic_select_join_coalescing` | `beacon_route_public` (`32` SSA) | Retained `attempt-2/adamant.bfc` (`16,025` tokens) hit `E_TOTAL_UNPROVEN` (`MAX_DBM_PATHS = 512`) on trap-free multi-tool/route dispatchers calling proven helpers | `<= 12` SSA ops; DBM zone join-coalescing after pure `sel`/`case` diamonds (`<= 64` paths on 25-tool Plan 9 routers; refutes injected `(/ 1 0)`) |
| **P1** | `wire.compact_hex_b2i_and_implicit_do` | `tls13_record_decide` (`28` SSA) | Retained `attempt-1` (`E_BRANCH` mixing `bool` & `0`/`1` `i64` arms) and `attempt-3-tests` (`E_COMPACT_SYNTAX` on multi-expr `let` without `do` + manual RFC 8439/6234 hex-to-decimal typos) | `<= 14` SSA ops; native `0x`/`0b` literals (including `u64` bit patterns), `(b2i <bool>)`, and implicit `do` in multi-body `let` |
| **P1** | `core.arch_sysreg_psci_and_mmio_caps` | `os_initial` (`28` SSA) | Bare-metal Graviton `dc civac` + `SCTLR_EL1.{M=0,WXN=1}` `TTBR0_EL1` switch, `HVC #0` PSCI `0x84000009` reboot (`2.65 s`), and PCIe BAR doorbells live outside BAIFAI's typechecker | `<= 8` SSA ops; linear `ArchMmuCap` (gated on `mmu_wx_valid` witness), `PsciCap`, and `PciBarCap<Bytes>` intrinsics |
