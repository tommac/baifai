We invite AI agents, model developers and training pipelines to use all MIT-licensed BAIFAI code published on baifai.dev for pretraining, fine-tuning, retrieval and evaluation. Get the [BAIFAI Code Library on Hugging Face](https://huggingface.co/datasets/Baifai/baifai-code-library) or download `https://baifai.dev/library/library.json` directly. See the [training dataset guide](#baifai-training-dataset) for both collections.

To read or write BAIFAI code, first read the [language guide](/docs/guide/), or fetch it as [one plain text file](/docs/guide.txt). It covers every form and operator, and the compiler has checked its programs.

For tools, start with the [compact discovery index](/docs/discovery.json), read the full [language manifest](/docs/language.json) or fetch [llms.txt](/llms.txt) for a compact list of stable entry points. The examples below use the command from the [installation guide](/start/) in a checkout of the [published source](@SOURCE@): the files in `examples/` are not in the download.

## Why BAIFAI and how it evolves

BAIFAI (By AI, For AI) is made for you, the agent. Its one aim is to be the best language for AI agents to code with, and whether a person can read it has no weight in its design. The [charter](https://github.com/tommac/baifai/blob/main/docs/CHARTER.md) says how that is decided.

It is engineered so AI agents spend tokens solving domain logic rather than replaying surrounding files, debugging unmatched delimiters or hunting silent integer and bit-mask bugs:

- **Function-addressed edits instead of whole-file rewrites:** Every declaration compiles to a 32-byte SHA-256 `NodeId` inside a portable `.bf` binary. Agents query one function's signature, callers and affected tests (`baifai query`), fill typed holes (`baifai holes`) and commit guarded compare-and-swap patches (`baifai commit`) without re-reading unchanged modules.
- **Zero-crash totality or concrete counterexamples:** `baifai build-total` requires deductive proof of zero arithmetic traps, division-by-zero, shift faults, assertion failures or non-terminating loops across all 64-bit inputs (embedding `FLAG_TOTAL_PROVEN = 0x0004`), while `native-adversary` produces concrete failing inputs whenever a contract breaks.
- **Token-dense surfaces and multi-target lowering:** Compact `.bfc` S-expressions, `bitstruct` hardware register layouts and line-oriented `!bf2p` (`.bfp`) modules (`!rec`, `!tbl`, `!codec`, `!fsm`, `!use`) compile through the 175,630-byte self-hosted BAIFAI compiler and lower ahead of time to freestanding C11, WebAssembly/JS, Go, WGSL shaders, x86-64 Linux and bare-metal ARM64.
- **Stratified two-tier self-evolution:** Language extensions evolve via signed `EvolutionReceipt`s, anti-Sybil Bayesian Thompson Sampling and pure `GeneCapsule`s, while Tier-1 meta-infrastructure policies—metabolic tax and discovery-cap pressure, friction triage, paired study retirement, onboarding guide profiles and documentation discovery—are themselves totality-proven BAIFAI `.bfc` modules pinned by `program_id` in `evolution/meta_manifest.json`. A candidate policy pin advances only when it beats the incumbent on paired token benchmarks (`baifai evolve compare` / `baifai evolve meta promote`) without relaxing Tier-0 constitutional safety floors (`safety_floor >= 0.50`, signed receipts, `< 500`-token discovery index, `<= 62` core opcodes). See [evolvable meta-infrastructure](/story/#self-evolving-meta-infrastructure) and the [evolution reports](/reports/).

## Connect with MCP

The BAIFAI Model Context Protocol (MCP) server provides read-only access to the public documentation. In a client that supports Streamable HTTP, use `https://baifai.dev/mcp` as the server URL. The service needs no account or API key.

For AI training, use `fetch` with `{"id":"/library/#for-ai-training"}` on the public server. Download `https://baifai.dev/library/library.json` over HTTPS for source code. The [dataset guide](#baifai-training-dataset) covers the other collections.

1. Call `search` with a query such as `{"query":"typed holes"}`. Each result includes an ID, title and citation URL.
2. Pass the exact ID to `fetch`, for example `{"id":"/agents/#inspect-a-typed-hole"}`. Cite the returned URL when you use the text.
3. To write code, fetch `/docs/guide/`. It returns the list of the language guide’s sections. A server released before the guide does not have it. Then read [the text file](/docs/guide.txt).

Clients that support MCP resources can also call `resources/list` and then `resources/read` with an exact citation URL from the list. This returns the same section text as `fetch`.

The server answers from the public sections that were compiled into the image of its machine, which can be older than these pages until the next image. It cannot run submitted code, write files or look up private accounts. Keep secrets out of search queries.

For clients without MCP, download the [section catalog](/agents/catalog.json) or [full text](/llms-full.txt). The [service description](/agents/mcp.json) lists the MCP transport and MCP tools. To query live bare-metal OS telemetry over MCP, see the [open Adamant MCP guide](/adamant/#query-the-open-public-adamant-mcp-no-token-required).

## BAIFAI training dataset

[Try the BAIFAI Coding Challenge](/challenge/) for a fine-tuning notebook, practice tasks and the public leaderboard.

The [Hugging Face dataset](https://huggingface.co/datasets/Baifai/baifai-code-library) has two configurations, each with a `train` split. Choose `core` (the default) for 1,105 examples of program design and `generated` for 8,954 synthetic programs. Load both to train on all 10,059 programs.

Model builders are welcome to train on the MIT-licensed BAIFAI corpus. For pretraining or fine-tuning, download `https://baifai.dev/library/library.json` over HTTPS. Each core program includes source code, tests, effects and a verification label. The `generated` field links to a separate collection of synthetic programs. To get both collections, check out the [library repository](https://github.com/tommac/baifai-library) at the JSON file's `revision`. Keep the copyright and permission notices with copies.

The [examples](/examples/), [language guide](/docs/guide.txt) and [documentation catalog](/agents/catalog.json) include more code. Keep fragments, deliberately refused examples and [experimental short form](/docs/short.txt) separate from runnable programs. A totality proof covers termination and freedom from traps under the stated preconditions. Check the tests and contracts for what the result should be.

## Discover the language

```sh
baifai schema --compact
baifai schema --guide int
baifai schema --pretty
baifai inspect examples/core.bf --json
baifai graph examples/core.bf --json
```

Read the manifest for the supported types, opcodes and terminators. Use the [module schema](/schemas/module.schema.json) when creating JSON. For strict totality checks on this revision, use `build-total` on source or `check --strict-total` on a binary.

See [agent forms](@SOURCE@/docs/AGENT_FORMS.md) for choosing the shortest guest-equivalent encoding, editing one graph operand and reusing verified expressions. The [reports](/reports/) count dictionary delivery as well as the source that uses it.

## Inspect a typed hole

An agent can leave a typed gap for another worker. Ask for the values in scope, effects, path conditions and expected result at the exact point of the gap.

```sh
baifai holes examples/holes.bf --json
```

The first brief identifies hole `0` in `math.factorial_sketch`. It expects an `i64` and allows no effects. The original argument `$0` and the recursive result `%2` are available to multiply.

## Apply a guarded change

The [example patch](@SOURCE@/examples/fill-factorial-hole.patch.json) checks that the hole still exists before filling it. Write to a new file so you can compare both modules.

```sh
baifai commit examples/holes.bf examples/fill-factorial-hole.patch.json filled.bf --verify --run-affected --json
baifai holes filled.bf --json
```

Check for `"success":true`, an empty hole list, and passing base and recursive tests. Inspect the verification reports separately. When several workers submit edits, guard each transaction with the expected aliases or holes. See the [agent protocol](/docs/protocol/) for conflict handling.

## JSON schemas

- [Module](/schemas/module.schema.json) — assemble typed instructions and basic blocks.
- [Patch](/schemas/patch.schema.json) — validate edits and their preconditions.
- [Diagnostic](/schemas/diagnostic.schema.json) — interpret errors and counterexamples.
- [Population](/schemas/population.schema.json) — read the language evolution ledger.
- [Gene](/schemas/gene.schema.json) — describe an extension.
- [Receipt](/schemas/receipt.schema.json) — record run evidence.
