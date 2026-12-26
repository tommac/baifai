# BAIFAI — Versioning and Release Boundary

## Version 2.1.0

- No verdict comes from outside the run. In 2.0.0 and 2.0.1 a program called `z3`, `bitwuzla` or `cvc5` on the path, a stored check (`.baifai-cache.json`) or, with `--verify-dirty`, a stored proof could make a wrong program pass as proven.
- Several processes can change one module without losing a confirmed edit ([Several writers](AGENT_PROTOCOL.md#2-dependency-footprint-commuting-cas-transactions-patch--commit)). `save` can answer `E_STALE` and `fork` `E_WORKSPACE`.
- On a Mac with Apple silicon, the download has the `baifai` command written in BAIFAI. Intel Macs and Linux keep the one written in Rust.
- That command [answers with less and says what to change](AGENT_PROTOCOL.md#replies-of-the-command-written-in-baifai). A reply that leaves something out counts it in `omitted`, and `--full` prints everything. A script that reads every certificate needs `--full`.
- That command [can't do everything yet](SELF_HOSTING.md#the-command-written-in-baifai): it has no `app-serve`, starts no external solver or other program, counts no compile steps and needs more memory for very large programs.
- The same download has the backend, `baifai/native`. The two programs [start a build from source without Rust](SELF_HOSTING.md#the-program-that-starts-a-build).
- The `holes` request of `serve` answers with a list again. Version 2.0.1 wrapped it in `Ok`.

The `.bf` encoding, the language version `2.0.0` and the `NodeId`s of existing programs stay the same.

## Version 2.0.1

- `fold`, `map`, `filter` and `scan` take `Bytes` as well as a list. Their function gets each byte as an integer from 0 to 255.
- The strict gate proves loops that halve a number or an interval, such as a binary search.
- A small file can no longer take all the memory. Types, texts and regions have [size limits](BINARY.md#size-limits), above which the answer is `E_MODULE_SIZE`. A run refuses a text of more than 256 MiB. The command ends itself with `E_RESOURCE` above 8,192 MiB, or half of the computer's memory if that is less. `BAIFAI_MAX_MEMORY` sets another number of MiB.

The `.bf` encoding, the language version `2.0.0` and the `NodeId`s of existing programs stay the same. Version 2.0.0 refuses a program that uses either of the first two. Version 2.0.1 refuses a program above a size limit, which 2.0.0 may have accepted. The 1,008 programs of the [code library](https://github.com/tommac/baifai-library) stay below the limits: 2.0.1 proves all 896 that 2.0.0 proved, with the same IDs.

## Version 2.0.0

BAIFAI `2.0.0` is a **breaking major release** (`FORMAT_VERSION = 2`, `IR_VERSION = 2`) replacing V1's nested expression AST and string-named bindings with:

- Flat Typed SSA basic blocks with block parameters (`^i`) and positional registers (`$i`, `%r`).
- Alpha-invariant 32-byte `NodeId` content addressing across standalone nodes and mutual-recursion SCCs, decoupled from mutable `aliases`.
- Structural `Bytes`, `Tuple`, `Sum` (exhaustive `match`), `List`, and deterministic `Map` types.
- First-class Typed Holes (`hole`) and `HoleBrief` synthesis extraction.
- Fine-grained capability & totality effects (`diverge`, `io.out`, `fs.read`, `fs.write`, `clock`, `rand`, `net`) with algebraic test mocks and `dec` termination variants.
- Two-Tier Formal Verification (`native-exhaustive`, `native-dbm-zone`, adversarial counterexamples, and portable `QF_BV` SMT-LIB 2.6).
- Commuting per-alias / per-hole CAS swarm patches (`fill_hole`, `patch_block`, `commit`) and the `baifai serve` speculative daemon (`eval_candidates`).

## Compatibility Rules

- **Patch (`2.0.Z`):** Defect fixes, solver/prover coverage improvements, and performance optimizations preserving `.bf` v2 binary encoding and `NodeId` hashes.
- **Minor (`2.Y.0`):** Backward-compatible CLI/daemon methods, optional JSON fields, and additional Tier-1/Tier-2 proof tactics without invalidating existing `.bf` v2 modules. An instruction or effect added under an unused tag, such as `fs.write`, belongs here: existing modules keep their bytes and `NodeId`s, and an older reader rejects a module that uses the new tag.
- **Major (`3.0.0`):** Changes to `.bf` container layout, opcode tag assignments, or `NodeId` hashing algorithms.
