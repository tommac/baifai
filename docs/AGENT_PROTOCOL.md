# BAIFAI 2.0 — Agent & Swarm Control Protocol

## 1. CLI Commands

```text
baifai schema [--json]
baifai assemble WIRE.bf2.json OUT.bf [--allow-partial] [--verify] [--json]
baifai check MODULE.bf [--json]
baifai inspect MODULE.bf [--json]
baifai holes MODULE.bf [--json]
baifai verify MODULE.bf [--emit-smt2] [--smt-solver BIN] [--max-cases N]
                        [--require-proven] [--write-certs] [--json]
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
baifai evolve (status | report | propose | quarantine | score | recombine | cluster)
baifai bootstrap [--stage1 PATH] [--wire PATH] [--output-stage2 PATH] [--json]
baifai serve
```

## 2. Commuting Swarm CAS Transactions (`patch` & `commit`)

Transactions conform to `schemas/patch.schema.json`. Unlike whole-file locking, agents SHOULD guard edits with fine-grained preconditions so orthogonal swarm commits commute without `E_BASE_MISMATCH`:

- `"expect_aliases": {"math.clamp": "<64-hex-or-null>"}` — verifies only the targeted alias binding (`E_CAS_MISMATCH`).
- `"expect_holes": [{"target": "math.factorial_sketch", "hole_id": 0}]` — verifies `?0` is still unfilled.
- `"base_program_id"` — optional strict global module guard.

Supported operations:
1. `upsert` / `upsert_batch`: assemble and bind one or more declarations (propagating new `NodeId`s to DAG callers unless `"preserve_old_callers": true`).
2. `fill_hole`: splice flat SSA `insts` + `result` operand directly into `(target, hole_id)`.
3. `patch_block`: replace one basic block `(target, region, block)`.
4. `set_alias` / `remove_alias`: manage symbol bindings (orphan nodes are pruned when `"gc": true`).

## 3. Stateful In-Memory Speculative Daemon (`baifai serve`)

`baifai serve` accepts newline-delimited JSON-RPC objects `{"id": 1, "method": "...", "params": {...}}`:

- `load`, `assemble`, `save`, `fork` (`{"from": "main", "to": "branch_a"}`), `inspect`, `holes`, `graph`, `query`, `patch`, `verify`, `run`.
- **`eval_candidates`:** Accepts `{"workspace": "main", "candidates": [PatchTransaction, ...], "verify": true}` and evaluates all candidate patches in memory, ranking them by `(valid, complete, proven_functions, all_tests_passed, -total_steps)` and returning `"best_candidate_index"`.
