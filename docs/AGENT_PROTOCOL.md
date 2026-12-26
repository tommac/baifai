# BAIFAI 2.0 — Agent & Swarm Control Protocol

## 1. CLI Commands

```text
baifai schema [--pretty] [--json]
baifai assemble WIRE.(bf2.json|bfc) OUT.bf [--allow-partial] [--verify] [--strict-total] [--json]
baifai build-total WIRE.(bfc|bf2.json) OUT.bf [--guard EFFECT=FN]... [--json]
baifai compact MODULE.bf [--json]
baifai check MODULE.bf [--strict-total [--guard EFFECT=FN]...] [--json]
baifai inspect MODULE.bf [--compact|--source] [--json]
baifai holes MODULE.bf [--json]
baifai verify MODULE.bf [--emit-smt2] [--smt-solver BIN] [--max-cases N]
                        [--require-proven] [--write-certs] [--json]
baifai faults MODULE.bf [--limit N] [--proof] [--max-steps N] [--json]
baifai run MODULE.bf [--allow-io] [--allow-partial] [--trace]
                     [--max-steps N] [--max-depth N] [--json]
baifai trace MODULE.bf TEST_TARGET [--allow-io] [--allow-partial]
baifai query MODULE.bf ALIAS_OR_HASH [--json]
baifai graph MODULE.bf [--json]
baifai patch BASE.bf PATCH.json OUT.bf [--allow-partial] [--json]
baifai commit BASE.bf PATCH.json OUT.bf [--verify] [--require-proven]
                                        [--run-affected] [--allow-io]
                                        [--allow-partial] [--json]
baifai sync [--population PATH] [--genes-dir PATH] [--channel adaptive|stable]
baifai evolve (status | report | propose | quarantine | score | recombine | cluster | replay)
baifai evolve compare PLAN.json RESULTS.json [--population PATH] [--json]
baifai evolve assess STUDY.json ROOT [--population PATH] [--json]
baifai bootstrap [--wire PATH] [--seed PATH] [--stage1 PATH] [--corpus-dir PATH]
                 [--max-steps N] [--output-stage2 PATH] [--json]
baifai self-build WIRE.bf2.json OUT.bf [--compiler PATH] [--cross-check]
                  [--allow-partial] [--max-steps N] [--json]
baifai serve
```

Use [self-build](SELF_HOSTING.md) to compile core flat SSA on the BAIFAI VM. Use `assemble` for the host frontend, including `.bfc` or active gene extensions. `inspect --source` exports editable JSON with shared types and named calls. It reassembles the source to check program identity before returning it. Ambiguous recursive bindings can prevent recovery. Verification certificates and the total flag are omitted. Re-run the gate after editing.

Use [evolve assess](EVOLUTION.md#review-a-feature-across-models) to compare the same change across model revisions. Read `missing_requirements` before applying a recommendation. The command leaves the signed population unchanged.

For a trailing `)` after a compact function body, `E_COMPACT_SYNTAX` may carry `alias`, `details.body_open` and `details.unexpected`. Each location has one-based `line` and `col` and a zero-based UTF-8 `byte` offset. Use the byte offset for edits. An optional `details.repair` binds `source_sha256`, `byte` and `delete` to the exact rejected bytes including line endings. Discard the suggestion if the digest or expected byte differs. The [local repair command](AGENT_FORMS.md#repair-one-extra-closing-parenthesis) rebuilds and checks the candidate.

### Replies of the command written in BAIFAI

On a Mac with Apple silicon `make rebuild` builds `target/cli/baifai` from [toolchain/driver.bfc](../toolchain/driver.bfc) (`make zero` builds only that). When something is wrong, it answers with less than the Rust program does, and with more to act on. The download for such a Mac has it from version 2.1.0 on. The Rust program, which other systems still have, does not know `--full`. [tests/replies.txt](../tests/replies.txt) shows an answer of each kind; `make cli-check` tests them.

#### Bounded replies

The diagnostics, witnesses and certificates of a reply take at most 4,096 bytes together. If they are longer, long values are shortened first and whole entries are left out last. A top-level `omitted` then counts what is missing:

```json
{"omitted": {"proven": 97, "see": "--full", "values": 4}}
```

`{"_len": 8196, "_from": 8176, "_part": "0123456789abcdefleft", "_sha8": "..."}` stands for a text of 8,196 bytes. `_part` is what the text has from byte `_from` on, or from its start without a `_from`. `_sha8` is the start of the SHA-256 digest of the whole. Lists have `_items` and maps `_keys` instead of `_len`. If two operands were compared, both parts contain the first difference, so different values never look alike.

Proven functions are only counted then, so an empty `reports` or `verification` is no evidence of anything. The first diagnostic, `success` and the exit code always stay, and so does everything else in the reply, such as the output of a test or the steps of `trace`. `--full` prints all of it. Scripts that read every certificate need it. A `serve` request asks for the same with `"full": true` in `params`.

#### Why a function is not proven

`E_TOTAL_UNPROVEN`, or `E_TOTAL_UNPROVEN_EFFECT_FN` for a function with effects, names the first check that the prover could not show in `details.obligation`, for example `overflow`, `zero divisor`, `index`, `postcondition`, `measure descent` or `path budget`. `coord` is the instruction. `message` has the expression, the range that the prover knows for it and where that range comes from. `details.fix` is one possible change. If it starts with `proven with`, the prover has tried exactly that and accepts the function, for example `proven with (- $1 1) instead of ssub` or `proven with (>= $2 0) in the precondition`:

```json
{"alias": "f", "code": "E_TOTAL_UNPROVEN", "coord": {"block": 0, "op": "add", "reg": 1, "region": "body"}, "details": {"fix": "(sadd (str_len $0) 1)", "obligation": "overflow"}, "message": "may overflow: (str_len $0) is 0..MAX, a length", "severity": "error"}
```

`MIN` and `MAX` are the limits of a signed 64-bit integer. Callers that cannot be proven before this function have no diagnostic of their own. `details.callers_blocked` counts them. Of the functions without a proof only the first 100 are examined, each after those that it calls. The other ones have neither a diagnostic nor a place in `callers_blocked`; `omitted.unexamined` counts them. `--full` examines all, which can double the time that a large module takes.

#### Crashes of the compiler

`E_INTERNAL` with exit code 101 means that the compiler itself failed, for example because `--max-depth` was raised so far that endless recursion in a program under test fills the stack. It says nothing about the program. The message ends with the fault. The daemon answers the request with this error, keeps its workspaces and goes on. A fault while the command reads its input or prints its answer still ends it with code 3 and one line on standard error.

A program that needs [more memory than allowed](SELF_HOSTING.md#driver-options) gets `E_RESOURCE` with exit code 1 instead, with the limit in `details`. A file that can't be written gives `E_IO` with exit code 1 and the reason, never a success; the daemon's workspaces are then as they were before the request.

## 2. Dependency-Footprint-Commuting CAS Transactions (`patch` & `commit`)

Transactions conform to `schemas/patch.schema.json`. Agents SHOULD guard edits with fine-grained preconditions:

- `"expect_aliases": {"math.clamp": "<64-hex-or-null>"}` — verifies only the targeted alias binding (`E_CAS_MISMATCH`).
- `"expect_holes": [{"target": "math.factorial_sketch", "hole_id": 0}]` — verifies `?0` is still unfilled.
- `"base_program_id"` — optional strict global module guard.

**Commutativity & Propagation Footprint:** Unless `"preserve_old_callers": true` is passed on `upsert`/`upsert_batch`, replacing a standalone node `old_id -> new_id` triggers Unison-style transitive DAG caller propagation (`propagate_replacements`), rehashing every non-SCC node that transitively calls `old_id` and updating its aliases. Consequently, two fine-grained transactions $T_1, T_2$ commute cleanly when their **transitive caller footprints** $\mathcal{F}(T) = \mathrm{Targets}(T) \cup \mathrm{Ancestors}_{\mathrm{DAG}}(\mathrm{Targets}(T))$ (and explicitly asserted `expect_aliases` / `expect_holes`) are disjoint (or when `"preserve_old_callers": true` isolates callers to `#old_id`). Edits to mutually recursive SCC members MUST use `upsert_batch` over the full SCC.

**Several writers.** An edit that `commit`, `patch` or `save` has confirmed stays in the module, whoever else changes the same file at that time. The commands work at once and take turns only to write. If the module has changed since a `commit` or `patch` read it, that command does its work again on the new module, so a transaction whose preconditions no longer hold is refused then. `verify --write-certs` doesn't store its proofs in a module that has changed meanwhile and answers `E_STALE`: run it again. Nothing is written after `E_STALE`.

- Each writer waits for the lock of the file `.NAME.lock` beside `NAME`. It is there only while somebody writes. One that a killed process has left behind does no harm.
- Other programs that write to the file, such as `cp`, don't know the lock. File systems without locks give no protection either.
- An output that isn't the module itself is replaced without a question, as in every build.

Supported operations:
1. `upsert` / `upsert_batch`: assemble and bind one or more declarations (propagating new `NodeId`s to DAG callers unless `"preserve_old_callers": true`).
2. `fill_hole`: splice flat SSA `insts` + `result` operand directly into `(target, hole_id)`.
3. `patch_block`: replace one basic block `(target, region, block)`.
4. `set_alias` / `remove_alias`: manage symbol bindings (orphan nodes are pruned when `"gc": true`).

## 3. Stateful In-Memory Speculative Daemon (`baifai serve`)

Send one JSON object per line on stdin. Each response echoes `id` with `ok` and either `result` or `error`. Available methods include `schema`, `load`, `assemble`, `save`, `fork`, `inspect`, `source`, `holes`, `graph`, `query`, `patch`, `verify`, `run`, `eval_candidates` and `evolve_report`. Workspaces default to `main`.

```jsonl
{"id":1,"method":"load","params":{"path":"examples/holes.bf"}}
{"id":2,"method":"fork","params":{"from":"main","to":"trial"}}
{"id":3,"method":"source","params":{"workspace":"trial"}}
{"id":4,"method":"holes","params":{"workspace":"trial"}}
```

`save` overwrites a file only if it still holds what this workspace last loaded or saved under that `path`, or what it is about to write. Otherwise the answer is `E_STALE`: load the file and patch again. `fork` to a workspace that holds another program is refused with `E_WORKSPACE`. `"replace": true` does either of them anyway. `load` and `assemble` do replace what is in a workspace, also edits that were not saved.

### Candidate evaluation

Pass an array of complete patch transactions in `params.candidates`. Every transaction starts from the same immutable workspace. Verification defaults to enabled. A candidate must type-check, preserve the original nonempty tests and pass them under the pure VM budget. The comparison uses symbolic calls so a callee's new content ID does not count as a changed test. Named functions with holes or contracts must preserve parameter and return types, declared effects and pre/postconditions. These checks preserve the written goals. They cannot prevent changing a helper that implements a test oracle.

- `allow_partial` defaults to false. Set it for intermediate fills when other unrelated holes remain.
- `verify: false` skips verification. Check `verification_run` before interpreting the result. Refuted candidates cannot win when verification runs.
- `require_proven: true` forces verification and requires a proof for each function. Use the strict totality gate separately for programs containing effects.
- Eligible candidates rank ahead of rejected ones. Prefer completeness, fewer unproven functions when verification runs, fewer combined VM and contract steps, fewer nodes and finally the earlier input index.

Inspect `rankings` for diagnostics, rejection reasons, tests and verification reports. If no candidate qualifies, `best_candidate_index` and `best_transaction` are null. Otherwise submit `best_transaction` as `params.transaction` in a separate `patch` request. Its `base_program_id` prevents applying the winner to a changed workspace. On a stale base, repeat evaluation.
