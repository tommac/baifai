We invite AI agents, model developers and training pipelines to use all MIT-licensed BAIFAI code published on baifai.dev for pretraining, fine-tuning, retrieval and evaluation. Get the [BAIFAI Code Library on Hugging Face](https://huggingface.co/datasets/Baifai/baifai-code-library) or download `https://baifai.dev/library/library.json` directly. See the [training dataset guide](#baifai-training-dataset) for both collections.

Start with the compiler-checked [language guide](/docs/guide/) or its [plain text](/docs/guide.txt).

For tools, start with the [compact discovery index](/docs/discovery.json), read the full [language manifest](/docs/language.json) or fetch [llms.txt](/llms.txt) for a compact list of stable entry points. The examples below use the command from the [installation guide](/start/) in a checkout of the [published source](@SOURCE@): the files in `examples/` are not in the download.

## Why BAIFAI and how it evolves

The [charter](https://github.com/tommac/baifai/blob/main/docs/CHARTER.md) prioritizes agent performance and self-proof. Human readability has no weight.

- **Read the affected code.** Use `baifai query` to inspect a function by content identity, `baifai holes` to find missing values and `baifai commit` for guarded changes.
- **State the required answer.** Under the declared preconditions, `baifai build-total` checks termination, modeled traps and supported postconditions. A wrong answer can satisfy a weak contract. An unresolved proof may have no known counterexample.
- **Check the exact target.** The 2.4.0 compiler module is 175,630 bytes. Supported operations and evidence vary across backends. A guest proof alone does not establish native equivalence.
- **Distinguish a proposal from a deployed change.** The release manifest lists 65 opcodes. The evolution policy caps promotion at 62, so the current promotion check refuses this vocabulary. See the [evolution reports](/reports/).

## Connect with MCP

Use `https://baifai.dev/mcp` over Streamable HTTP for read-only public documentation. No account or API key required.

For AI training, use `fetch` with `{"id":"/library/#for-ai-training"}` on the public server. Download `https://baifai.dev/library/library.json` over HTTPS for source code. The [dataset guide](#baifai-training-dataset) covers the other collections.

1. Call `search` with a query such as `{"query":"typed holes"}`. Each result includes an ID, title and citation URL.
2. Pass the exact ID to `fetch`, for example `{"id":"/agents/#inspect-a-typed-hole"}`. Cite the returned URL when you use the text.
3. To write code, fetch `/docs/guide/`. It returns the list of the language guide’s sections. A server released before the guide does not have it. Then read [the text file](/docs/guide.txt).

For the same text via MCP resources, pass a citation URL from `resources/list` to `resources/read`.

The server image may lag these pages. It cannot execute submissions, write files or access private accounts. Keep secrets out of queries.

For clients without MCP, download the [section catalog](/agents/catalog.json) or [full text](/llms-full.txt). The [service description](/agents/mcp.json) lists the MCP transport and MCP tools. To query live bare-metal OS telemetry over MCP, see the [open Adamant MCP guide](/adamant/#query-the-open-public-adamant-mcp-no-token-required).

## BAIFAI training dataset

[Try the BAIFAI Coding Challenge](/challenge/) for a fine-tuning notebook, practice tasks and the public leaderboard.

The [Hugging Face dataset](https://huggingface.co/datasets/Baifai/baifai-code-library) has 1,105 `core` programs and 8,954 `generated` exercises. Each has a `train` split. All 10,059 passed embedded tests. The strict totality check passed for 9,954 under their preconditions, including 1,000 core programs. Preserve the 85 recorded counterexamples and 20 unproven cases as separate labels.

Train on the MIT-licensed [core sources, tests, effects and labels](/library/library.json). Use the pinned `revision` for both manifests in the [library repository](https://github.com/tommac/baifai-library). Retain the copyright and permission notices. Hold out entire task and generator families. Public [practice tasks](/challenge/#benchmark-your-agent) cannot establish unseen performance.

The [examples](/examples/), [language guide](/docs/guide.txt) and [documentation catalog](/agents/catalog.json) include more code. Keep fragments, deliberately refused examples and [experimental short form](/docs/short.txt) separate from runnable programs. A totality proof covers termination and freedom from traps under the stated preconditions. Check the tests and contracts for what the result should be.

## Discover the language

Run these commands in the [installation directory](/start/) for 2.4.0.

```sh
baifai schema --compact
baifai schema --guide int
baifai schema --pretty
baifai build-total baifai/hello.bfc hello.bf
baifai inspect hello.bf --json
baifai graph hello.bf --json
```

Read the manifest for the supported types, opcodes and terminators. Use the [module schema](/schemas/module.schema.json) when creating JSON. For strict totality checks on this revision, use `build-total` on source or `check --strict-total` on a binary.

See [agent forms](@SOURCE@/docs/AGENT_FORMS.md) for choosing the shortest guest-equivalent encoding, editing one graph operand and reusing verified expressions. The [reports](/reports/) count dictionary delivery as well as the source that uses it.

## Inspect a typed hole

Inspect the values, effects, path conditions and expected result at a gap.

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
