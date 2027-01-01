# BAIFAI 2.0 — Agent & Swarm Control Protocol

## 1. CLI Commands

```text
baifai schema [--compact] [--pretty] [--json]
baifai schema --guide NAME [--source] [--pretty] [--json]
baifai assemble WIRE.(bf2.json|bfc) OUT.bf [--allow-partial] [--verify] [--strict-total] [--json]
baifai build-total WIRE.(bfc|bf2.json) OUT.bf [--guard EFFECT=ID]... [--json]
baifai compact MODULE.bf [--json]
baifai check MODULE.bf [--strict-total [--guard EFFECT=ID]...] [--json]
baifai inspect MODULE.bf [--compact|--source|--json]
baifai holes MODULE.bf [--json]
baifai verify MODULE.bf [--emit-smt2] [--smt-solver BIN] [--max-cases N]
                        [--require-proven] [--write-certs] [--json]
baifai faults MODULE.bf [--limit N] [--proof] [--max-steps N] [--json]
baifai run MODULE.bf [--allow-io] [--allow-partial] [--json [--trace]]
                     [--max-steps N] [--max-depth N]
baifai trace MODULE.bf TEST_TARGET [--allow-io] [--allow-partial]
baifai query MODULE.bf ALIAS_OR_HASH [--json]
baifai graph MODULE.bf [--json]
baifai part FILE.bfc... [WHAT]... [--json]
baifai put FILE.bfc [--drop NAME]... [--json] < NEW
baifai put FILE.bfc [NAME] OLD NEW... [--json]
baifai patch BASE.bf PATCH.json OUT.bf [--allow-partial] [--json]
baifai commit BASE.bf PATCH.json OUT.bf [--verify] [--require-proven]
                                        [--edit-entry NAME] [--require-base SHA256]
                                        [--require-policy SHA256]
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

`baifai schema --guide first --source` emits a complete program. Add `--json` for `success`, `profile`, `format` and `source`. Write the decoded source exactly, including its final newline, to a file ending in `.` followed by the format. Use `build-total` for a verdict. Source rendering requires a known profile and cannot be combined with `--compact`. Without `--source`, `first` keeps the original trial prompt, whose last word is a hint outside the program.

Use [self-build](SELF_HOSTING.md) to compile core flat SSA. Use `assemble` for the whole frontend, including `.bfc` or active gene extensions. `compact` prints a module as `.bfc` and reads that text again: a name or a program that `.bfc` can't write is refused with `E_SOURCE_IDENTITY`. `inspect --source` exports editable JSON with shared types and named calls. It reassembles the source to check program identity before returning it. What only a patch or an older version can leave in a module stands in it too, such as a block that no jump reaches or a name with a blank, and `assemble` refuses that: take it out first. Ambiguous recursive bindings can prevent recovery. Verification certificates and the total flag are omitted. Re-run the gate after editing.

Use [evolve assess](EVOLUTION.md#review-a-feature-across-models) to compare the same change across model revisions. Read `missing_requirements` before applying a recommendation. The command leaves the signed population unchanged.

For a trailing `)` after a compact function body, `E_COMPACT_SYNTAX` may carry `alias`, `details.body_open` and `details.unexpected`. Each location has one-based `line` and `col`, which counts characters, and a zero-based UTF-8 `byte` offset. Use the byte offset for edits. An optional `details.repair` binds `source_sha256`, `byte` and `delete` to the exact rejected bytes including line endings. Discard the suggestion if the digest or expected byte differs. The [local repair command](AGENT_FORMS.md#repair-one-extra-closing-parenthesis) rebuilds and checks the candidate.

### What a reply says besides its result

These stand in a reply only when there is something to say. The reply in words says the same:

- `assumed` names each `op` of the module and of its imports: only a machine does it, so its promise is taken for granted. `total_proven` is then `false`. It also stands in the replies of `patch` and `commit`, and the text of a reply says "proven if N operations keep their promises".
- `unread` names parameters that nothing reads, for example `fee.$1`, and as `fee.$ret` a postcondition that never speaks of the result. That is allowed, but often a slip. Of two functions with the same content each is named. It also stands in the replies of `patch` and `commit`, of `serve` (`load`, `assemble`, `patch` and each candidate) and of `self-build`, and in `app-build` for each module.
- `uncalled` names generic functions that nothing calls. They aren't part of the module, so nothing has checked them.
- `replaced` names functions of the source that have the name of one that `!use "lib.bf" *` brings. Every call means the own function. `self-build` and `app-build` name both, too.
- `not_run` names tests that the strict gate left out, because they reach the outside without a mock for it. `faults` leaves such tests out and names them, too. A test that only prints runs with `run --allow-io`. Files, the clock, random numbers and the network always need `mocks`.
- `guarded` lists the functions and tests that the strict gate let perform an effect because a `--guard` names them, each with `effect`, `node_id` and `alias`.
- `skipped` names the functions that `verify`, also as `assemble --verify` and `commit --verify`, doesn't look at: those with effects and those with holes. They have no verdict. `check --strict-total` looks at functions with effects. With `--require-proven` such a function is refused by name (`E_UNPROVEN`), like one that is only `bounded_pass`, and so is a module without any function (`E_EMPTY_MODULE`).
- `; tested, not proven: f` in the words of `assemble --verify` and `commit --verify` names the functions that have passed samples but have no proof. With `--json` their certificate has `"status": "bounded_pass"`. A function that a front end adds, such as `__comb.map...` for the step of a `map`, is never refuted alone, because the values that break it may be ones that no caller gives. It is `bounded_pass` then, and `E_TOTAL_UNPROVEN` for the strict gate. Its callers and the tests still run it with their own values.
- `judged` stands in the reply of a strict gate that refuses a module of 20 functions or more: `{"functions": 1019, "proven": 673, "refused": 131, "waiting": 212, "undecided": ["tcp.pump"]}`. `refused` have a fault or a gap of their own, which a diagnostic names. `waiting` lack only the proof of one that they call. `undecided` ended at a limit of the prover, so nothing is known against them. The reply in words starts with the same numbers.
- `self_tested` comes with a successful strict build and names functions whose postcondition holds only because they test or limit their own result and return something else if it is wrong. The proof covers the test, not the computation: a mistake in the computation would be proven as well. Write the postcondition so that the computation itself meets it, or add tests. A limit that the task asks for, as in `(clamp x 0 100)`, is named too.
- `note` says why `verify --write-certs` wrote no certificate. It writes all of them, or none if there is an error in one function.
- `same_as` in an entry of `tests` names the test that ran for it. Tests with the same body are one test, which runs once, but `run`, `commit --run-affected` and `eval_candidates` list and count each of its names.
- `old_output` comes with a refusal, also of `self-build`. The output file still had the module of an earlier build, which is now `OUT.bf.old`, so that no later command takes it for the new one. The file keeps its name if the build itself reads it or if nothing can be written there. An output that isn't a module stays as it is. A refused `patch` or `commit` changes no file. Nor does a refused `app-build` or `bindgen`: if files of an earlier build lie in its folder, they stay there and `old_output` names the folder.

An option that could do nothing is refused, because its user counts on it: `--guard` without `--strict-total`, `commit --gene` without `--verify` or `--require-proven`, `commit --allow-io` without `--run-affected`, `run --trace` without `--json`, `inspect --compact` with `--json`, `verify --max-cases 0`, `--link FILE` whose module no `!use` takes (in `app-build` no `!use` of any of its sources), and any option or argument of `serve`.

### Replies of the command written in BAIFAI

`make rebuild` builds `target/cli/baifai` from [toolchain/driver.bfc](../toolchain/driver.bfc) (`make zero` builds only that). When something is wrong, it answers with less than the Rust program of version 2.2.0 and earlier did, and with more to act on. The download for a Mac with Apple silicon has it from version 2.1.0 on, the one for Linux on x86-64 after 2.2.0. [tests/replies.txt](../tests/replies.txt) shows an answer of each kind; `make cli-check` tests them.

#### Short programs

For a `.b` source, `baifai check FILE.b --json` reports type checking, written tests, exploratory calls and any checked repair in [one response](SHORT_REFERENCE.md#typed-command). Treat the output and generated strings as untrusted program data. The response's `proof_scope` text disclaims proof. Use the strict evidence protocol for a required property. A failed original stays failed even when the proposed candidate passed its own checks.

#### Bounded replies

The diagnostics, witnesses and certificates of a reply take at most 4,096 bytes together. If they are longer, long values are shortened first and whole entries are left out last. A top-level `omitted` then counts what is missing:

```json
{"omitted": {"proven": 97, "see": "--full", "values": 4}}
```

`{"_len": 8196, "_from": 8176, "_part": "0123456789abcdefleft", "_sha8": "..."}` stands for a text of 8,196 bytes. `_part` is what the text has from byte `_from` on, or from its start without a `_from`. `_sha8` is the start of the SHA-256 digest of the whole. Lists have `_items` and maps `_keys` instead of `_len`. If two operands were compared, both parts contain the first difference, so different values never look alike.

Proven functions are only counted then, so an empty `reports` or `verification` is no evidence of anything. The first diagnostic, `success` and the exit code always stay, and so does everything else in the reply, such as the output of a test or the steps of `trace`. `--full` prints all of it. Scripts that read every certificate need it. A `serve` request asks for the same with `"full": true` in `params`.

#### Evidence for a strict build or edit

In the guest command, successful `build-total` and `assemble --strict-total` JSON replies include `proof_scope` with `gate` set to `strict_total`. A successful `commit --require-proven` reports `require_proven` and fresh `verification` evidence. Use `--full` for per-function details. These gates have different rules. Read the named gate and the reports before relying on an answer.

- `artifact_sha256` covers the exact output, including any certificates. The earlier `guest.sha256` can describe different bytes before certificates were written. `compiler_sha256` identifies the guest compiler image.
- For a strict edit, `base_sha256` covers the input bytes. `protected_aliases` lists the names in that base with preconditions, postconditions or holes. Check the base digest against the operator's copy and compare the artifact digest with the bytes to be run.
- `vm_refinement` and `native_refinement` are both `unproven`. The report describes one run. It cannot authorize execution, authenticate a saved certificate or prove the runtime correct.

To change an implementation, supply a trusted base, keep the tests outside the patch and require `commit --require-proven`. `E_CHANGED_GOAL` names the first protected alias that disappeared or changed its signature, declared effects, precondition, postcondition or a dependency of either contract. Structural comparison also refuses equivalent rewrites and stronger contracts. A separate decision by the operator can establish a new base. A caller that supplies its own replacement base or uses ordinary `patch`, `commit --verify` or a fresh build can change the requirements.

#### Pin a requirement outside the workspace

The guest command accepts `--require-proven --edit-entry NAME` together with exactly one of the pins below. The caller must supply the pin through a trusted invocation, independently of the patch and the workspace. Compare the output digest before using the bytes.

1. Use `--require-base SHA256` for the first edit. It checks the approved file byte for byte, including certificates. A mismatch returns `E_BASE_MISMATCH`. An empty transaction with `{"operations":[]}` can enroll an already satisfactory base.
2. For subsequent edits use `--require-policy SHA256` with the `proof_scope.policy_sha256` returned by that successful invocation. The same requirement can apply to several different implementations. If an exact predecessor matters too, the caller must separately compare `base_sha256` with the preceding `artifact_sha256`.

Version 2 covers pure modules and one named editable entry with a postcondition. Its digest binds the entry name, all protected declarations including contract dependencies, the tests, fixed test limits, and every name of a function that a test or a contract reaches without going through the entry's name, with the code that it means. Tests refer to the selected entry symbolically. Other calls in tests use content IDs, so changing a wrapper that calls the selected entry can also require approval. Both named tests and anonymous test bodies are checked. Adding a protected declaration or a test requires a new approval. Additional implementation code is allowed when the requirements are unchanged. Test helpers and contract helpers are frozen through their content identities.

Pinned commits enable the strict proof tactics, require every function to be proven and run all tests without I/O. The command rejects `--allow-io` and `--allow-partial`. A successful `proof_scope` includes `pin` (`base` or `policy`), `edit_entry`, `policy_sha256` and `policy` with `version`, `effects`, `tests`, `max_steps` (100,000) and `max_depth` (1,000). These are VM test limits. They say nothing about the cost of a later deployment.

**What a passed test says about a name.** A caller keeps the code that it was built with, and a test shows which code ran, not which name that code has. So under a pin no edit can part the two:

- `preserve_old_callers: true` is refused with `E_POLICY_CALLERS`, in every operation.
- A name that the approved tests or contracts reach goes on meaning the code that they reach. A name that they reach only through the entry may change with it if the tests then run its new code and no longer the old one. Otherwise the answer is `E_CHANGED_NAMES` with the name in `alias`. This also covers `set_alias`, `remove_alias` and functions that share one code.
- Names that the tests reach without the entry belong to the policy digest. A base in which an edit without a pin has moved one is refused with `E_POLICY_MISMATCH`, also for an empty transaction. Names that are reached only through the entry are compared with the base of the edit at hand, so for them every edit needs a pin, or compare `base_sha256` with the preceding `artifact_sha256`.
- If a test reaches the entry through another function, no changed entry can keep that test, and the message of `E_CHANGED_TESTS` says so. Select the function that the test calls. It needs a postcondition.

Version 1, in 2.3.0 and before, checked none of this: the tests could pass on the old code while the name already meant new code, and the reply only showed the old function in `unread`. Its digests no longer match. Enroll the approved base again with `--require-base`.

On `E_CHANGED_TESTS` restore the original oracles. On `E_POLICY_MISMATCH` retrieve the operator's policy and approved requirements. `E_POLICY_ENTRY`, `E_POLICY_EFFECT` and `E_POLICY_ASSUMED` (an `op`, whose promise is assumed and not proven) mark unsupported inputs. A caller can still omit these options, so an operator requiring a pinned decision must reject replies with missing or incompatible fields. Pin the command and compiler independently. Every verdict remains scoped to that verifier and its semantics.

#### Why a function is not proven

`E_TOTAL_UNPROVEN`, or `E_TOTAL_UNPROVEN_EFFECT_FN` for a function with effects, names the first check that the prover could not show in `details.obligation`, for example `overflow`, `zero divisor`, `index`, `postcondition`, `measure descent` or `path budget`. `coord` is the instruction. `message` has the expression, the range that the prover knows for it and where that range comes from. Treat `details.fix` as advice. When it starts with `proven with`, the prover tried that change and accepted the function. A proof of the changed function can still leave the requested behavior open. Preserve required inputs, results and tests while changing the implementation.

```json
{"alias": "f", "code": "E_TOTAL_UNPROVEN", "coord": {"block": 0, "op": "mul", "reg": 1, "region": "body"}, "details": {"fix": "(smul (str_len $0) 3)", "obligation": "overflow"}, "message": "may overflow: (str_len $0) is 0..2^62-1, a length", "severity": "error"}
```

`MIN` and `MAX` are the limits of a signed 64-bit integer, and `2^62-1` is [the limit of every length](LANGUAGE.md#6-two-tier-formal-verification-baifai-verify). An unproven shared generated helper reports each affected written caller at its own call site. Other callers waiting for a proof are counted once in `details.callers_blocked` on the first diagnostic for this cause. Of the functions without a proof only the first 100 are examined, each after those that it calls. The other ones have neither a diagnostic nor a place in `callers_blocked`; `omitted.unexamined` counts them. `--full` examines all, which can double the time that a large module takes.

#### Crashes of the compiler

`E_INTERNAL` with exit code 101 means that the compiler itself failed, for example because `--max-depth` was raised so far that endless recursion in a program under test fills the stack. It says nothing about the program. The message ends with the fault. The daemon answers the request with this error, keeps its workspaces and goes on. A fault while the command reads its input or prints its answer still ends it with code 3 and one line on standard error.

A program that needs [more memory than allowed](SELF_HOSTING.md#driver-options) gets `E_RESOURCE` with exit code 1 instead, with the limit in `details`. The daemon answers such a request with this error and goes on. The daemon of the Rust program of version 2.2.0 and earlier ended there, and workspaces that weren't saved were lost. A file that can't be written gives `E_IO` with exit code 1 and the reason, never a success; the daemon's workspaces are then as they were before the request.

#### Pieces of source: `part` and `put`

To read and change a `.bfc` file, no command has to print all of it. `part` shows the declarations that are asked for, what they use, and who uses them, also in the files beside it. `put` takes changed ones back. Both work on the text, so the file doesn't have to compile. Only the command written in BAIFAI has them.

```text
$ baifai part t.bfc twice
;; part twice 88b47ef4
fn twice(I)->I:
  (@add $0 $0)
;; uses
; adds
fn add(I I)->I:(+ $0 $1)
;; twice is used by nothing here; tested by t1
```

`WHAT` is a name (`twice`, `@twice`, a type, a test), the name of a linked module (`m.bf`), a line (`:120`), a passage (`:120-160`) or any other text. A text shows the declarations that say it, or only a list of its lines if there are many; `/TEXT` always gives the list. Several files and several `WHAT` in one call share what they use. Without `WHAT` the answer is a list of all names with their lines. Of a declaration above 12,000 bytes only the outer lines are shown, and its passages are cut nowhere.

Lines that start with `;; ` come from the command and aren't in the file. Under `;; part NAMES HEX` and `;; put NAMES HEX` these declarations are complete. The eight digits stand for their text.

`put FILE.bfc` reads whole declarations from standard input. A name that the file already has is replaced, but only if the line `;; part ...` or `;; put ...` that it was shown under comes along and the file still says the same. Otherwise the answer shows how it reads now. Other names are new and go behind the declaration that is given before them. Declarations that come back unchanged are ignored, and `--drop NAME` takes one out. `put FILE.bfc [NAME] OLD NEW...` changes a text that stands exactly once in the declaration `NAME` or in the file.

It is all or nothing. What `put` isn't given stays as it is, byte for byte. A change is refused with `E_PUT` if it would make the rest of the file mean something else, for example because a new name hides one from a linked module. Closing brackets too many at the end of a declaration are left out, and the answer says so. The file stays locked from reading to writing, so several agents can `put` into one file at the same time.

## 2. Dependency-Footprint-Commuting CAS Transactions (`patch` & `commit`)

Transactions conform to `schemas/patch.schema.json`. Agents SHOULD guard edits with fine-grained preconditions:

- `"expect_aliases": {"math.clamp": "<64-hex-or-null>"}` — verifies only the targeted alias binding (`E_CAS_MISMATCH`).
- `"expect_holes": [{"target": "math.factorial_sketch", "hole_id": 0}]` — verifies `?0` is still unfilled.
- `"base_program_id"` — optional strict guard for the whole module: all 64 digits of its id, as `check --json` gives them. `null` is refused, because it would guard nothing.

**What an operation changes besides its target.** A caller names a function by its id, so a function that changes needs new callers. An operation therefore builds everything that calls a replaced function again, together with the declarations it gives, and what calls that. The result is what compiling the edited text would give. Functions that call each other in a circle are built again as a whole, and an edit that closes such a circle needs a `dec` or `diverge` as in any build. So two transactions $T_1, T_2$ commute when their **transitive caller footprints** $\mathcal{F}(T) = \mathrm{Targets}(T) \cup \mathrm{Ancestors}(\mathrm{Targets}(T))$, and what they assert in `expect_aliases` and `expect_holes`, are disjoint. With `"preserve_old_callers": true` an operation leaves the callers as they are, on `#old_id`.

**A module with sealed types.** A patch works on the finished module, whose types no longer say what is sealed. Any operation on a module that has `__seal.table` is therefore refused with `E_SEALED`, in `patch`, `commit` and `serve`; so is a build from its printed text or JSON. Change the source and build it. A transaction without operations is taken, which enrolls the module under a policy.

**A function with several names.** Functions with the same code are one function in a module. An operation on one of its names changes only that name, and the others stay with the old code. If something calls the function, the module can't tell which of its names is meant there. The answer is then `E_PATCH` with the names and the callers: give the callers in the same `upsert_batch`, or pass `"preserve_old_callers": true`. A `target` that is an id stands for the function with all its names.

**Several writers.** An edit that `commit`, `patch` or `save` has confirmed stays in the module, whoever else changes the same file at that time. The commands work at once and take turns only to write. If the module has changed since a `commit` or `patch` read it, that command does its work again on the new module, so a transaction whose preconditions no longer hold is refused then. `verify --write-certs` doesn't store its proofs in a module that has changed meanwhile and answers `E_STALE`: run it again. Nothing is written after `E_STALE`.

- Each writer waits for the lock of the file `.NAME.lock` beside `NAME`. It is there only while somebody writes. One that a killed process has left behind does no harm.
- Other programs that write to the file, such as `cp`, don't know the lock. File systems without locks give no protection either.
- An output that isn't the module itself is replaced without a question, as in every build, but not a source. A command that writes a module refuses an output that is its own source or transaction, or that has the name of a source (`.bfc`, `.bfp`, `.b` or `.json`). `compact --out` refuses its own input and a name that ends with `.bf`. Both are `E_IO` with exit code 1, and nothing is read or written then. The own source is recognised by its path as it is written, where `./x` and `x` are the same, not through a link or an absolute path.
- An output that is a symbolic link is refused, because a new file would take the place of the link and the module it points to would stay as it was. Name that file.

Supported operations:
1. `upsert` / `upsert_batch`: assemble one or more declarations and bind them. A function needs its `bind`. A test may have none.
2. `fill_hole`: splice flat SSA `insts` + `result` operand directly into `(target, hole_id)`.
3. `patch_block`: replace one basic block `(target, region, block)`.
4. `set_alias` / `remove_alias`: change which function or test a name stands for. Callers keep the function they call. The `target` is a name without `@` or an id, of which `#` and the first twelve digits are enough.

The operations run in the order in which they stand, and each one sees the names as the one before it has left them. So that nothing gets lost, a transaction gives each name once and changes each block once. The second time is refused with `E_DUPLICATE`, also across `upsert`, `upsert_batch` and `set_alias`, and so is an operation that gives the name of a function that was changed before it to another one: put the change behind it. A `set_alias` whose target is a name that an earlier `set_alias` has given to something else could mean both and is refused with `E_PATCH`. To swap two names, write the id of the function that you mean as the target. A function without a name has only its callers, so changing it with `"preserve_old_callers": true` is refused too.

The first three take `"preserve_old_callers": true`. `fill_hole` and `patch_block` refuse a target that calls itself through other functions: give the whole circle with `upsert_batch`. A test that loses its last name is removed. So are functions that no name and no caller reaches any more, at the end of the transaction. `"gc": false` keeps both.

## 3. Stateful In-Memory Speculative Daemon (`baifai serve`)

Send one JSON object per line on stdin. Each response echoes `id` with `ok` and either `result` or `error`. A request has `id`, `method`, `params` and, if you like, `jsonrpc`. These are the methods and their parameters:

| Method | Parameters |
|---|---|
| `schema` | |
| `inspect` `source` `holes` `graph` `verify` | `workspace` |
| `load` | `path`, `workspace` |
| `assemble` | `module`, `workspace` |
| `save` | `path`, `replace`, `workspace` |
| `fork` | `from`, `to`, `replace` |
| `query` | `target`, `workspace` |
| `patch` | `transaction`, `workspace` |
| `run` | `allow_io`, `allow_partial`, `max_depth`, `max_steps`, `trace`, `workspace` |
| `call_export` | `alias` of a pure function, `args` with an `i64`, `bool`, `str` or `bytes` for each parameter, such as `[{"i64": 1}, {"str": "a"}]`, `workspace` |
| `eval_candidates` | `candidates`, `allow_partial`, `verify`, `require_proven`, `workspace` |
| `evolve_report` | `strain_id`, `submitter_id`, `assessment`, `workspace` |

Every method also takes `full`. Leave out what you don't need: `null` is refused for every parameter. A `workspace` that isn't given is `main`. Anything else in a request is refused with `E_RPC` or `E_WIRE`, so a misspelt `workspace` never falls back to `main`. A line that is no JSON, or no UTF-8, gets the answer `E_RPC_PARSE` with `"id": null`, and the daemon goes on.

```jsonl
{"id":1,"method":"load","params":{"path":"examples/holes.bf"}}
{"id":2,"method":"fork","params":{"from":"main","to":"trial"}}
{"id":3,"method":"source","params":{"workspace":"trial"}}
{"id":4,"method":"holes","params":{"workspace":"trial"}}
```

`save` overwrites a file only if it still holds what this workspace last loaded or saved under that `path`, or what it is about to write. Otherwise the answer is `E_STALE`: load the file and patch again. `fork` to a workspace that holds another program is refused with `E_WORKSPACE`. `"replace": true` does either of them anyway. `load` and `assemble` do replace what is in a workspace, also edits that were not saved.

### Candidate evaluation

Pass an array of complete patch transactions in `params.candidates`. Every transaction starts from the same immutable workspace. Verification defaults to enabled. A candidate must type-check, preserve the original nonempty tests and pass them under the pure VM budget. Test calls are compared by name so they follow a changed implementation. A test helper can still change, so keep independent oracles outside the edit.

In the guest command the same protected definitions as for strict commits are compared even when `verify` is false. Contract calls include the actual content identities of their dependencies, including transitive changes. Inspect `changed_goal_alias` when `rejected` contains `changed_goal`. Candidate evaluation is advisory. Use a strict commit against the trusted base for a fresh preservation check.

- `allow_partial` defaults to false. Set it for intermediate fills when other unrelated holes remain.
- `verify: false` skips verification. Check `verification_run` before interpreting the result. Refuted candidates cannot win when verification runs.
- `require_proven: true` forces verification and requires a proof for each function. Use the strict totality gate separately for programs containing effects.
- Eligible candidates rank ahead of rejected ones. Prefer completeness, fewer unproven functions when verification runs, fewer combined VM and contract steps, fewer nodes and finally the earlier input index.

Inspect `rankings` for diagnostics, rejection reasons, tests and verification reports. If no candidate qualifies, `best_candidate_index` and `best_transaction` are null. Otherwise submit `best_transaction` as `params.transaction` in a separate `patch` request. Its `base_program_id` prevents applying the winner to a changed workspace. On a stale base, repeat evaluation.
