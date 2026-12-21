# Saving a failure and testing a repair

Use the same public function alias and signature in both versions. After the
usual guest compiler bootstrap and rebuild, compile each source with the guest.
Give each failed run a fresh, private archive path. A refutation makes
`verify` exit unsuccessfully even when it saves the archive.

```sh
b=target/release/baifai
guest=target/baifai/rebuilt.bf
$b self-build before.bf2.json target/before.bf --compiler "$guest" --cross-check
$b verify target/before.bf --no-cache --save-failures target/cases-v1.json --json

$b self-build after.bf2.json target/after.bf --compiler "$guest" --cross-check
$b replay-failures target/after.bf target/cases-v1.json --json
```

For later language versions, rebuild the candidate with that version and replay
the **same** archive. Keep the original module and inputs private. The archive
may contain literal input data and postconditions. It is unsigned local test
data and never enters voting or proof results.

## What the commands check

- Only fresh, concretely reproducible refutations produce a file. Resource
  exhaustion is excluded. Successful runs leave prior evidence untouched.
  Saving refuses to overwrite an existing file.
- Each version 1 case records the source program and function IDs, alias, input
  and result types, entry postcondition, failure code and location, original and
  minimized inputs and trial count. A deterministic greedy search spends up to
  256 candidate trials per failure. It reduces integer magnitude, clears booleans,
  deletes sequence chunks and descends through compound values. Every accepted
  reduction must reproduce the original failure code at the same function and
  instruction coordinate. The search can stop short of a global minimum.
- Replay checks the candidate afresh. It resolves an exact alias, or the exact
  original node ID when no alias existed. Signature or entry postcondition
  changes, empty archives, unsupported versions and invalid arguments fail
  closed. The pure VM enforces contracts with 250,000 steps and depth 128 per
  evaluation, matching the default verifier search.
- The command returns success only when every original and minimized input
  returns normally. Identical inputs execute once. The JSON distinguishes
  `returned`, `same_code`, `different_failure`, `pre_rejected` and
  `inconclusive` (resource limit). A passing replay establishes only those
  concrete executions. Keep independent expected-output tests for correctness.

Run `cargo test --locked --release --test failures` to exercise the workflow
on guest-built examples, including precondition changes and a deleted
postcondition.

## Compiler regression

`make rebuild` automatically runs the [type arena case](../evolution/regressions/type-arena.json) against the second guest generation. This manually constructed one-row arena points back to itself. The original and minimized inputs are identical and no reduction trials were needed. In the prior compiler, calling the internal `wire.parse_type` function directly raised `E_DEC_NOT_DECREASING`. The new guest returns normally. The Rust regression additionally checks that the returned value carries an `E_WIRE` error. This case does not establish that a public JSON document could create the same arena.

Replay and reduction use a 128 MiB logical heap budget per evaluation and forbid output. A budget failure is inconclusive. See [execution limits](COMPILER_SAFETY.md#execution-budgets).
