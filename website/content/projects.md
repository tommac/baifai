Every major BAIFAI language change comes from building and verifying real software with the self-hosted compiler. The projects below span bare-metal cloud and embedded operating systems, a Linux web and MCP server, a 10-module 4K 3D open-world simulation, an offline WebGL 2 voxel game, a 3D ray tracer and the self-hosting compiler itself.

| Project | Source & Scale | Guest Build & Proof Coverage | Target & Runtime Scope |
|---|---|---|---|
| **[Adamant OS 1.2.0](/adamant/)** (experimental) | `19` `.bfc` modules and handwritten ARM64 assembly ([`tommac/adamant`](https://github.com/tommac/adamant)) | **`215 / 215` functions proven total**, `71` BAIFAI tests, **`267` Lean 4 theorems** | Bare-metal ARM64 UEFI (`BOOTAA64.EFI`, `385,024` B) on AWS Graviton, release 1.2.1 live at [`adamant.baifai.dev`](https://adamant.baifai.dev/) (`0` B C, `0` B Rust). |
| **[Beacon](/webserver/)** | [`baifaiWbServer/server.bfc`](@SOURCE@/baifaiWbServer/server.bfc) (`2,577` visible `o200k_base` tokens) & [`native/linux/`](@SOURCE@/native/linux) | **`11` pure request-policy functions proven total**, `8` guest test groups | Freestanding `x86-64` and `ARM64` Linux executables with no Rust, Go or libc runtime. They served `baifai.dev` and `/mcp` behind Nginx, before the site moved to [Adamant](/adamant/). |
| **[Private game project](#private-game-project)** | `10` `!bf2p` `.bfp` modules (`66,393` visible `o200k_base` tokens) | **`127 / 127` declarations proven total** (`world_sim.bf`, `10/10` module test suites, `0` delimiter repair turns) | Multi-target `baifai bindgen` (`JS/Wasm`, freestanding `C11`/`PS5` PAL, `Go`, `WGSL`) & `baifai app-build` 4K WebGL2/WebGPU bundle. |
| **[Skyreef](#skyreef)** | [`games/skyreef/game.bfc`](@SOURCE@/games/skyreef/game.bfc) (`4,081` visible tokens; `5,760` linked; `18,273` across `5` attempts) | Self-built guest parity on `12` imported `NodeId`s, `6` game tests & `3` tracer tests | Single-file offline WebGL 2 `128 × 48 × 128` voxel sandbox running 60 Hz AOT-lowered JS `BigInt` simulation. |
| **[Self-Hosting Compiler](#compiler-kernels-and-ray-tracer)** | [`compiler/compiler.bf2.json`](@SOURCE@/compiler/compiler.bf2.json) (`444,439` B, `111` pooled types) | `Stage 1 == Stage 2 == Stage 3` (`175,630` B), `5` proven + `176` bounded-pass, `189` Lean regions in the [December 21 pass checks](@CHECKS@/verification/results.json) | Executes on the host VM and standalone native host ([`native/standalone/`](@SOURCE@/native/standalone)) to build every deliverable. |
| **[Embedded OS & Pi 3B](#compiler-kernels-and-ray-tracer)** | [`os/`](@SOURCE@/os) (`2,806` kernel tokens) & [`experiments/pi3/`](@SOURCE@/experiments/pi3) | **`32` OS functions** (`2,670` ARM64 words) & **`6` scheduler functions** proven total | Unicorn ARM64 emulation (`513` journal commits, `256/256` transitions) + Lean native proofs; physical Pi 3B board boot untested. |
| **[3D Ray Tracer](#compiler-kernels-and-ray-tracer)** | [`examples/raytracer.wire.json`](@SOURCE@/examples/raytracer.wire.json) (`28` nodes, `11,453` `.bf` B) | `11` of `23` pure functions proven total (`0` refutations, `0` `diverge` effects) | Deterministic `240 × 160` multi-bounce fixed-point RGB render (`376,758,857` VM steps). |

## Cloud OS and web infrastructure

- **[Adamant OS 1.2](/adamant/)** eliminates port `22`, `/bin/sh` and POSIX userland on cloud servers. Authorized AI agents operate AWS Graviton instances over Let's Encrypt Native TLS 1.3 (`:443`) using 64-byte binary `ADMNTACP` frames (`/_acp`) or a 25-tool namespace portal (`/mcp`), while anyone can query its open unauthenticated knowledge and telemetry MCP at `https://adamant.baifai.dev/mcp` ([explore Adamant](/adamant/) or [compare both OS generations](/os/)).
- **[Beacon](/webserver/)** is the web and Streamable HTTP MCP documentation server written in BAIFAI that served `baifai.dev` behind Nginx. The site now runs on an [Adamant](/adamant/) machine. Compiled by the self-built BAIFAI compiler and linked into freestanding `x86-64` and `ARM64` Linux executables, Beacon owns host/method dispatch, cache validation, security headers and read-only documentation search ([follow a request through Beacon](/webserver/)).

## Private game project

This is a 4K 3D game whose source is not public. Its rules are authored **100% in BAIFAI's arity-prefix Polish wire (`!bf2p`, `.bfp`)** across ten binary-linked modules, with `world_sim.bf` as the application root (`program_id` `b43d5c492b510f070951b316d0d6f05fa0e70d4e80bd5aa74b9762dcdd9179b6`). These are the language measurements it produced.

**Measured evidence and verification scope:**
- **Zero delimiter repair turns:** Across all `10` `.bfp` modules (`66,393` visible `o200k_base` source tokens; provider billing totals unavailable), arity-prefix `!bf2p` statements produced zero closing-parenthesis mismatches and reported multi-declaration errors in a single pass.
- **Totality & multi-target `bindgen`:** Every module compiles through the self-built BAIFAI guest compiler (`rebuilt.bf`) and passes `baifai build-total` (`127 / 127` declarations `total_proven: true` and `10 / 10` module test suites). `baifai bindgen` lowers `world_sim.bf` to **JavaScript/Wasm**, **freestanding C11** (plus a PS5 Prospero PAL header, executing `10,000` simulation ticks in `< 0.1 ms` with `0` heap allocations), **Go** and **WGSL** compute/shader helpers. Deductive totality proofs cover the BAIFAI `.bf` functions; generated host bindings, WebGL2/WebGPU shader strings and browser I/O are validated by cross-target execution tests rather than formal machine-code equivalence proofs.
- **Language feedback:** Pushing BAIFAI into 60 Hz 4K open-world simulation surfaced six urgent P0/P1 proposals—typed 3D glTF/WGSL/PS5 scene graphs, fixed-capacity SoA spatial `!slab`s, fixed-point SIMD vector/quaternion math, type-directed `.field` resolution across `!use`, `<1 s` native-AOT guest rebuilds and `!replicate` rollback netcode—recorded in [`URGENT_LANGUAGE_PROPOSALS.md`](@SOURCE@/URGENT_LANGUAGE_PROPOSALS.md).

## Skyreef

**Skyreef** ([`games/skyreef/`](@SOURCE@/games/skyreef)) is a single-file offline WebGL 2 creative voxel sandbox set across a `128 × 48 × 128` island archipelago with subterranean caves, water buoyancy, flight, eight building materials, 128-step undo and browser save persistence.

```sh
make rebuild
python3 -B games/skyreef/build.py
node games/skyreef/test.cjs --chromium
```

- **Content-addressed code reuse:** [`games/skyreef/game.bfc`](@SOURCE@/games/skyreef/game.bfc) (`4,081` visible `o200k_base` source tokens, or `5,760` with imported functions; provider totals unavailable) links `12` camera and sky-gradient functions from [`examples/raytracer.wire.json`](@SOURCE@/examples/raytracer.wire.json), verifying that every imported `NodeId` stays bit-identical after compilation by `target/baifai/rebuilt.bf`.
- **Ahead-of-time browser translation & scope:** `games/skyreef/browser.py` translates the inspected guest-built binary's pure instruction subset to JavaScript (`BigInt`) ahead of time, keeping BAIFAI assertions, contracts and `dec` termination checks active in the browser at 60 steps per second. The build runs `3` ray-tracer tests, `6` pure game tests and Playwright Chromium + software-WebGL checks (`games/skyreef/test.cjs`). These are execution checks with no general JavaScript translation proof or strict totality gate claim on `game.bfc`.

## Compiler, kernels and ray tracer

- **Self-hosting compiler ([`compiler/compiler.bf2.json`](@SOURCE@/compiler/compiler.bf2.json)):** `185` content-addressed nodes (`175,630` bytes, `0` holes, `0` effects) implementing JSON parsing, `type_pool` interning, symbolic linking, 1-WL Tarjan-SCC hashing, binary encoding/decoding, static checking and a meta-circular VM ([reproduce the three-stage bootstrap](/docs/protocol/)).
- **Embedded OS & Raspberry Pi 3B scheduler ([`os/`](@SOURCE@/os), [`experiments/pi3/`](@SOURCE@/experiments/pi3)):** A `32`-function totality-proven embedded kernel (`2,670` ARM64 words, `513` power-loss journal commits in emulation) and a `6`-function checked-bit-field scheduler (`256 / 256` ARM64 transitions verified in Lean and on Apple Silicon; [read the Pi 3B release notes](/story/#baifai-os)).
- **3D fixed-point ray tracer ([`examples/raytracer.wire.json`](@SOURCE@/examples/raytracer.wire.json)):** `28` nodes (`11,453` `.bf` bytes) rendering a `240 × 160` reflective scene in deterministic Q12 fixed-point arithmetic, whose verification bottlenecks launched BAIFAI's [evolutionary Gene Capsule protocol](/reports/).
