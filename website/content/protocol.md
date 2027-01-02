The CLI reads `.bfc`, `.bfp` (`!bf2p`), `.bf2.json` and `.bf`. Use `--json` for structured results or `--pretty` for indented JSON. `--ai-brief` on `check`, `build-total` and `run` returns a compact digest. Compare it with a trusted pin and inspect the actual verification result.

## Command reference

| Command | Purpose |
| --- | --- |
| `schema` | Print the full manifest, `--compact` discovery index (`<500` tokens) or `--guide <profile>` starter guide. |
| `bootstrap` and `self-build` | Verify the three-stage self-hosting fixed point or compile source with the guest BAIFAI compiler (`compiler.bf`). |
| `assemble` | Lower and compile compact, `!bf2p` or JSON source through the guest compiler to a checked `.bf` binary. |
| `build-total` | Compile with the guest and require strict totality under the stated preconditions (`FLAG_TOTAL_PROVEN`). |
| `bindgen` | Lower a verified `.bf` module to `js` (JS/Wasm), freestanding `c11`, `go` or `wgsl` host bindings. |
| `app-build` | Build an interactive application bundle. |
| `baifai part FILE.bfc NAME ...` | Read related declarations once. Return edits with the shared header to `baifai put FILE.bfc`. |
| `inspect` and `compact` | Recover `.bf2.json`, editable `--source` (`type_pool`) or `--compact` `.bfc` wire. |
| `check` | Check types, effects and dominance. Use `--strict-total` to re-verify deductive totality on any `.bf` binary. |
| `verify` | Request proofs and counterexamples. Use `--require-proven` to reject bounded-only passes. |
| `run` and `trace` | Execute tests on the deterministic Register VM or capture a pure execution trace for one target. |
| `graph`, `query` and `holes` | Inspect content-addressed dependencies, affected tests or typed-hole synthesis briefs. |
| `patch`, `commit` and `serve` | Apply commuting CAS transactions, run atomic verify+test commits or start the JSON-RPC synthesis daemon. |
| `sync` and `evolve` | Sample verified strains, replay signed receipts, audit quarantine gates or compare paired token benchmarks. |

Use `baifai --help` to list all commands or `baifai commit --help` for the arguments to a specific command.

## Guarded transactions

A [patch](/schemas/patch.schema.json) can require a particular `base_program_id`, expected alias bindings in `expect_aliases`, or outstanding holes in `expect_holes`. Prefer the narrowest precondition that captures what the change depends on. A stale precondition should prompt the caller to inspect the current module and regenerate the edit.

Supported edits include `upsert`, `upsert_batch`, `fill_hole`, `patch_block`, `set_alias` and `remove_alias`. An edit can affect its callers. Check dependency footprints before combining two transactions.

```sh
baifai query examples/core.bf math.clamp --json
baifai graph examples/core.bf --json
```

## In-memory evaluation

Send one JSON request per line to `baifai serve` with a unique ID. Pin the trusted lowercase SHA-256 of the module bytes with `require_artifact` on `load`. Check the reply ID, `ok`, workspace and `program_id` before sending `run`. Each run rechecks the snapshot with fresh state, limits and permissions. Check both `ok` and `result.success`.

Never queue work across a replacement. A rejected, parsed replacement preserves edits but blocks execution with `E_STALE`. Save first. Start over on a failed load, a missing or invalid reply or any change to inputs or authority. [Request details](https://github.com/tommac/baifai/blob/v2.4.0/docs/AGENT_PROTOCOL.md#repeated-execution).

After a successful load, fork a trial workspace.

```json
{"id":2,"method":"fork","params":{"from":"main","to":"trial"}}
```

Review the ranking and test evidence from `eval_candidates` before applying a change. [Fill a typed hole](/agents/#apply-a-guarded-change).
