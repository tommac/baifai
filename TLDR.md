# BAIFAI 2.0 — TL;DR

**Paper (Published in certXiv, Verified `TCB-2` Reproducible Compute):** [https://certxiv.org/abs/certxiv:2612.00132v1](https://certxiv.org/abs/certxiv:2612.00132v1) · **Zenodo Archive (Secondary):** [https://doi.org/10.5281/zenodo.25430181](https://doi.org/10.5281/zenodo.25430181) · **PDF:** [`paper/baifai_paper.pdf`](paper/baifai_paper.pdf)

BAIFAI means *By AI, For AI*. The language gives agents a binary program, a graph of typed operations and a protocol for making small edits. The [compiler](compiler/compiler.bf2.json) is itself a program in that language.

## Build

```sh
make start
make rebuild
make verify
```

This needs a Mac with Apple silicon. The first command downloads the `baifai` command and the backend of the last release and checks their digests. The second compares three compiler generations byte for byte and builds the command twice with itself. The third adds the archived first compiler as another route to the current one and runs the checks. No Rust or C compiler takes part. See the [build guide](docs/SELF_HOSTING.md).

## Program an agent

1. Query `baifai schema`. Emit flat SSA as `.bf2.json` or use the `.bfc` frontend for generic functions, recursive algebraic types, pipelines and collection operations. Both target a 65-opcode binary IR.
2. Compile core JSON with `baifai self-build`. Use `--cross-check` for byte agreement with the second assembler. Extract symbolic source with `baifai inspect MODULE.bf --source`. The shared `type_pool` eliminates repeated type trees.
3. For incomplete programs use `--allow-partial` and `baifai holes`. A reached hole records concrete register values. Submit proposed fills to `serve` through `eval_candidates`. Preserve the tests and named specifications. Apply the returned guarded transaction only if there is a winner.
4. Check diagnostics with `baifai verify`. A bounded pass covers the reported cases. Use `baifai build-total` on source or `baifai check --strict-total` on a binary for the stronger gate. Verification metadata can be regenerated from source.
5. Execute with `baifai run` under explicit capability, step and depth limits. For tracked sessions, `baifai evolve report` produces a local receipt. Replay signed evidence against the matching program before using it to assess a change.

See the [agent protocol](docs/AGENT_PROTOCOL.md), [language](docs/LANGUAGE.md), [binary format](docs/BINARY.md) and [evolution rules](docs/EVOLUTION.md).
