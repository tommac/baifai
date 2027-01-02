# BAIFAI — Versioning and Release Boundary

## Version 2.4.0

The optional `require_artifact` field on guest `serve` requests advances the CLI minor version. It checks the SHA-256 of the exact module bytes in `load`, `run` and `call_export`. For each replacement, wait for a matching successful reply before continuing. After a failed replacement, the old workspace remains available for inspection and saving. Execution requires a successful replacement. See the [session rules](AGENT_PROTOCOL.md#repeated-execution).

Grouped inspections and deferred native scans require no source changes. The language, binary encoding and guest compiler pin stay unchanged. Recheck proofs on their exact artifacts.

## Version 2.3.3

The verifier checks additional loop, recursive call and result obligations. Re-run strict checks on the exact bytes. The release retains the v3 guest and the 2.3.2 VM. The guarded compiler and its separate result proofs are regression targets. They do not authorize replacing the pinned compiler. See [self-proof checks](VERIFICATION.md#self-proof-checks).

## Version 2.3.2

The guest VM runs [tail calls](LANGUAGE.md#tail-calls) without growing the machine stack per call. Logical depth and step limits still apply. Native backends follow longer return paths and preserve traps in recursive measures. The WebAssembly backend supports cross-function tail transfers with its existing contract policy.

## Version 2.3.1

Recheck results from 2.3.0 in both affected workflows.

- **In the short form a wrong test could count as passed.** `baifai FILE.b` took `? f() == False` as right when `f()` is true. `baifai check` took wrong results as right in programs that share lists, change a default value, take something out in the middle of a chained comparison, compare with `is`, or fail in two places. Run both, `baifai FILE.b` and `baifai check FILE.b`, and don't compare with `True` or `False`. Write `? f()` or `? not f()`.
- **A pinned edit could report a test as passed that ran the old code.** With `preserve_old_callers`, a moved alias or two functions of the same code, a tested name could get other code under the unchanged policy. In replies of 2.3.0 a function under `unread` after such an edit is a sign of it. Recheck from the independently approved base on 2.3.1.

### Migration

- The policy of a pinned edit has version 2, which also binds the names that the tests reach. Digests of version 1 answer `E_POLICY_MISMATCH`: start a fresh enrollment with `--require-base` and the externally retained digest of the approved base. Never enroll from a candidate or retry unpinned. New answers are `E_CHANGED_NAMES` and `E_POLICY_CALLERS`.
- `baifai check` refuses some programs of the short form that it took before: default values that are changed or handed on, and `is` between lists, maps or values of different types. They run without types.
- `re.compile` reports a wrong pattern as Python does, as `re.error`.

## Version 2.3.0

- The command written in Rust is gone from this repository, with its source and tests. Its last version, 2.2.0, is the second command of the checks that compare two: `make cross` builds it from the tag outside the repository. [What went with it](SELF_HOSTING.md#what-went-with-the-rust-command) lists what the BAIFAI command can't do.
- On Linux on x86-64, the download has the command written in BAIFAI. The next release excludes Intel Macs and Linux on ARM64, because BAIFAI has no backend for them. Version 2.2.0 is their last.
- A build of BAIFAI starts from the command and the backend of the last release (`make start`), on a Mac with Apple silicon.

### New commands and guarantees

- Strict guest edits preserve existing requirements. For pure edits use `commit --require-proven --edit-entry NAME` with the [operator's external pin](AGENT_PROTOCOL.md#pin-a-requirement-outside-the-workspace) to protect the base and tests across versions. Strict replies include `proof_scope`.
- Checks can reuse facts about immutable inputs across a return. The [verification plan](VERIFICATION.md) distinguishes these proofs from tests of the interpreter and native backend.
- The command is written in BAIFAI on both supported targets. The candidate targets Apple silicon and Linux x86-64. Agents can use `part`, `put` and file-specific `guide` on both. For migrations from a Rust command see [self-hosting](SELF_HOSTING.md).

The optional flags and reply fields change the CLI minor version. The language and binary format keep their existing versions. Old proofs do not supply a new external pin.

## Version 2.2.0

- Mistakes that earlier versions passed over in silence are refused, by both commands and with the same messages ([guide](GUIDE.md)): results that nobody uses, declarations behind a `;`, doubled clauses and fields, names that already have a meaning, a measure `~` on a function that doesn't call itself. A source that relied on one of these needs a change.
- A function is no longer called proven when one that it calls has a postcondition without a proof. `verify --gene tactic.tuple_scalarize` and the request `eval_candidates` of `serve` did so. `build-total` and `check --strict-total` were not affected.
- `--guard EFFECT=ID` names the function that may perform an effect by its content ID; `EFFECT=@name` is refused. `native` gives a program only the effects named with `--allow`.
- A refused build moves the old module to `OUT.bf.old`.
- `foldi` is new, a fold whose step also gets the position. `mul_shr` and `mul_shr_round` are exact between factors of different sign.
- On a Mac with Apple silicon, `part` and `put` show and replace single declarations of a `.bfc` file.
- `evolve score`, `recombine` and `status` of the command written in BAIFAI refuse a population whose digest or signature is wrong.
- In the source: the [short form](SHORT.md) no longer differs from Python without a word when a loop changes its list, one list stands in two places, a key is missing or a function sets a name that stands outside as well, and functions in Dripstone's `scan` treat a single name the same way with one parameter and with several.

The `.bf` encoding and the language version `2.0.0` stay the same. `NodeId`s stay the same too, except those of programs that use `mul_shr` or `mul_shr_round`. Earlier versions refuse a program that uses `foldi`.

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
- **Minor (`2.Y.0`):** Backward-compatible CLI/daemon methods, optional JSON fields, and additional Tier-1/Tier-2 proof tactics without invalidating existing `.bf` v2 modules. An instruction or effect added under an unused tag, such as `fs.write`, belongs here: existing modules keep their bytes and `NodeId`s, and an older reader rejects a module that uses the new tag. A word of the source language can go here too, once its removal is [decided](EVOLUTION.md#what-gets-built) in an earlier release: modules built from it stay valid.
- **Major (`3.0.0`):** Changes to `.bf` container layout, opcode tag assignments, or `NodeId` hashing algorithms.
