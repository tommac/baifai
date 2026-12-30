The CLI reads compact source (`.bfc`), arity-prefix Polish modules (`.bfp` / `!bf2p`), flat instruction graphs (`.bf2.json`) and binary modules (`.bf`). Add `--json` to request structured results, `--pretty` for indented JSON, or `--ai-brief` on `check`, `build-total` and `run` for `<40`-token digest witnesses.

## Command reference

| Command | Purpose |
| --- | --- |
| `schema` | Print the full manifest, `--compact` discovery index (`<500` tokens) or `--guide <profile>` starter guide. |
| `bootstrap` and `self-build` | Verify the three-stage self-hosting fixed point or compile source with the guest BAIFAI compiler (`compiler.bf`). |
| `assemble` | Lower and compile compact, `!bf2p` or JSON source through the guest compiler to a checked `.bf` binary. |
| `build-total` | Compile through the guest compiler under the strict totality check under the stated preconditions (`FLAG_TOTAL_PROVEN`). |
| `bindgen` | Lower a verified `.bf` module to `js` (JS/Wasm), freestanding `c11`, `go` or `wgsl` host bindings. |
| `app-build` and `app-serve` | Build a multi-module `!bf2p` / `.bfc` interactive application bundle and serve it locally. |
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

Use `baifai serve` to keep workspaces in memory. Requests are JSON objects, one per line, with an `id`, a `method` and a `params` object. For example, after loading the main workspace, create a branch for a proposed edit.

```json
{"id":1,"method":"fork","params":{"from":"main","to":"trial"}}
```

The `eval_candidates` method compares proposed transactions. Examine the returned rankings and test evidence before applying a selected change. For an end-to-end example, [fill a typed hole](/agents/#apply-a-guarded-change).
