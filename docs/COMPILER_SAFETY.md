# Compiler safety and execution limits

The maintained [source](../compiler/compiler.bf2.json) has 178 pure functions and four tests.
On the [measured revision](SELF_HOSTING.md#tested-revision), the baseline built-in verifier proved five functions. With `--safe-cfg`, **all 178 functions have a deductive safety and termination proof** under the assumptions below. Both the unannotated executable and the separately generated proof-carrying binary pass the strict gate. The safety target rejects any bounded result. The baseline command remains available to reproduce earlier studies.

## Reproduce the evidence

```sh
# Offline replay of the archived claims, Python 3.9+ standard library only
python3 -B tools/check_cfg.py evolution/compiler-safety.json
python3 -B tests/check_cfg.py evolution/compiler-safety.json

# Fresh guest rebuild, byte comparison, regression and proof replay
make safety
python3 -B tools/check_cfg.py evolution/compiler-safety.json \
  --guest target/baifai/rebuilt.bf --certified target/baifai/compiler-total.bf
b=target/release/baifai
m=target/baifai/rebuilt.bf
$b verify "$m" --no-cache --builtin-only --max-cases 256 --json
$b verify "$m" --no-cache --builtin-only --safe-cfg --require-proven --max-cases 256 --json

$b check "$m" --strict-total --no-cache --json
$b check target/baifai/compiler-total.bf --strict-total --no-cache --json
```

`make verify` runs the seeded bootstrap, the safety target, release tests and OS checks. `make bootstrap` exercises the separate source-only path. The [unsigned report](../evolution/compiler-safety.json) is a reproducible record of this build. It carries no promotion authority.

## What the proof establishes

For each accepted pure function, assuming well-typed SSA and sufficient host resources, evaluation terminates without a language-level trap. This is a claim about safety. The grammar accepted, value returned, program emitted and preservation of source semantics still need separate correctness checks.

1. Recheck types, dominance and effects without cache. Clear prior certificates. Establish a fresh set of proven callees, starting empty. A caller can use a callee only after all its obligations pass. Preconditions, postconditions, loop invariants, holes, effects, unhandled arithmetic and explicit trap instructions are outside this rule.
2. Use the specified semantics of total operations. Division and remainder require a safe literal divisor or exact control flow excluding zero and the signed minimum divided by minus one. For a product divided by its multiplier, multiplication by minus one preserves the unique minimum bit pattern only for the signed minimum.
3. Identify edges returning to a dominating loop header. The graph remaining after their removal must be acyclic. Check each entry, every returning edge, the exit path and the actual decreasing operand. Counted loops preserve a nonnegative index and decrease the distance to an invariant bound. A stride of two requires even starting alignment and an even bound. Other rules cover guarded countdowns and digit extraction with enough fuel to reach a terminal value. Forwarded block parameters must agree on every incoming path.
4. Recursive index walkers use the exact measure `max(0, parent)` and an exclusive guarded edge establishing `0 <= child < parent` for the actual recursive argument. The type parser rejects malformed child links before descent. Value comparison now ranks by the left child index, avoiding a wrapping sum of two ranks.
5. Recursive JSON calls must preserve the byte buffer and satisfy `0 <= parent < child <= length`. The remaining-byte measure decreases without wrapping. Array, object and string scanners have separate decreasing counters bounded by the input length.
6. Mutually recursive functions must all use `max(0, $0)`. Every internal edge must prove strict descent on the argument being passed. Each component is accepted or rejected together. The guest interpreter checks both cross-function calls and returned loop fuel.

The [Rust verifier](../src/safe_cfg.rs) computes dominators. The [Python checker](../tools/check_cfg.py) removes graph vertices to calculate reachability and derives its own closure from the source. It checks the source hash, program ID, function bindings, report completeness and classifications. It discovers mutually recursive groups by mutual reachability. Tests weaken each recursive guard, remove fuel decrements, substitute solver labels and change report rows. A zero-case Rust test requires the identical proof set. It assumes the pinned source has been typechecked and mapped correctly, the primitive semantics are sound, and the host can supply the required memory and stack. It does not reconstruct binary identities, execute bounded cases or prove the Rust implementation correct. This replay is specific to the measured source.

After an intentional compiler change, review the source diff and new proof obligations, regenerate the guest and check the seeded and source-only fixed points. Review the new program and alias bindings against the compiled module before updating checker pins, test counts and the archived report. Ordinary `make rebuild` remains available during that process.

## Final compiler changes

The last 28 open functions consisted of nine local obligations and 19 callers. The compiler now handles graph traversal with vertex limits and explicit decreasing work counters. The internal `hash.scc_colors` helper returns a tagged error or a result instead of trapping on a missing key. Both uses in `hash.refine_scc` propagate the error. Digest processing indexes complete padded blocks and converts the ordinal to a byte offset at the point of use. Regression tests cover byte lengths on both sides of padding boundaries, nested and invalid JSON, tied recursive components and VM fuel checks.

The 172,573-byte executable is the guest fixed point. The host attaches proof metadata to a separate `target/baifai/compiler-total.bf`. Both binaries have the same program ID. The independent checker pins the unannotated guest digest, takes its executable payload and regenerates the entire certificate section from proven node bindings. It constructs a new header, length and checksum and requires exact equality with the 188,773-byte proof-carrying binary. Tests change code, counts, function IDs, solver labels and flags, including mutations with a fresh checksum. Independent reconstruction of the executable payload from source and a proof of semantic preservation remain open.

## Execution budgets

```sh
b=target/release/baifai
$b run examples/io.bf --allow-io --max-heap-bytes 1048576 --max-output-bytes 64 --json
$b self-build examples/io.wire.json target/baifai/small.bf --compiler target/baifai/rebuilt.bf \
  --cross-check --max-heap-bytes 134217728 --max-output-bytes 365 --json
```

`run`, `trace`, `native-run` and `self-build` support the byte limits in addition to step limits. The [logical allocation counter](../src/vm_budget.rs) is monotone per VM, including nested calls. It charges 32 bytes per value slot and operation-specific payload sizes before growth, including full collection costs on copy-on-write operations. Each test has its own VM. Exceeding a limit reports `E_RESOURCE` with the resource name and limit.

Output includes UTF-8 text, newlines and [raw bytes](NATIVE.md). For a build, the output limit applies to the completed binary before it is written. Ordinary runs have no default byte limits. Native output defaults to 16 MiB. Large individual values in traces and diagnostics are elided for byte-limited runs.

These counters cannot cap process RSS, elapsed time, preloaded inputs, host parsing, VM metadata or total trace and diagnostic storage. Enforce separate OS resource limits for untrusted workloads. A proven function can still exhaust a finite budget.
