The CLI reads compact source (`.bfc`), flat instruction graphs (`.bf2.json`) and binary modules (`.bf`). Add `--json` to request structured results. Add `--pretty` for indented JSON.

## Command reference

| Command | Purpose |
| --- | --- |
| `schema` | Print the language manifest. |
| `assemble` | Compile compact or JSON source to a checked binary. |
| `build-total` | Compile with strict totality checks. |
| `inspect` | Recover the instruction graph or request compact syntax with `--compact`. |
| `check` | Check types, effects and dominance. Use `--strict-total` for the stricter gate. |
| `verify` | Request proofs and counterexamples. Use `--require-proven` to reject incomplete proofs. |
| `run` | Execute the module’s tests under runtime limits. |
| `trace` | Trace one test by alias or node ID. |
| `graph` and `query` | Inspect dependencies or a particular node. |
| `holes` | Extract synthesis briefs for incomplete functions. |
| `patch` and `commit` | Apply a transaction or combine it with verification and tests. |
| `serve` | Accept newline-delimited JSON requests over standard input. |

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
