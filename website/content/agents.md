Start with the [compact discovery index](/docs/discovery.json), read the full [language manifest](/docs/language.json) or fetch [llms.txt](/llms.txt) for a compact list of stable entry points. The examples below use the [published compiler](@SOURCE@) from the [installation guide](/start/).

## Discover the language

```sh
baifai schema --compact
baifai schema --guide first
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
