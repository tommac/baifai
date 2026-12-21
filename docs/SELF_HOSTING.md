# Building BAIFAI with BAIFAI

The maintained compiler is [compiler/compiler.bf2.json](../compiler/compiler.bf2.json). Its instructions implement the JSON parser, type interning, symbolic linking, recursive component ordering, content hashing, binary encoder and decoder, static checks and a register interpreter. The compiler accepts core flat SSA JSON and produces a portable BAIFAI v2 binary.

## Reproduce a build

Run from the checkout root with Rust, Cargo, Python 3.9+, Make and `cmp`. The verification target also uses rustfmt and Clippy. Cargo uses the dependency versions in `Cargo.lock`.

```sh
make
make rebuild
cmp target/baifai/compiler.bf target/baifai/rebuilt.bf
make verify
```

| Pass | Compiler | Input | Output |
|---|---|---|---|
| Stage 0 → 1 | Rust assembler | Compiler source | First executable BAIFAI compiler |
| Stage 1 → 2 | Stage 1 on the VM | Same source bytes | Second compiler |
| Stage 2 → 3 | Stage 2 on the VM | Same source bytes | Third compiler |

`make bootstrap` checks **Stage 1 = Stage 2 = Stage 3** with direct byte comparisons. A mismatch reports both digests and the first differing offset. The driver checks compiler entrypoint signatures, disallows holes and effects, and runs the compiler's internal tests. Stage 2 checks its own program ID and decodes and re-encodes itself. It must also compile `core`, `io`, `holes` and `raytracer` to their exact reference binaries. The BAIFAI interpreter and the Rust VM must agree on test names, success, output, execution steps and contract steps for the three core and I/O tests. The driver writes Stage 2 atomically after these checks.

`make` and `make rebuild` start with an existing `target/baifai/compiler.bf` or bootstrap with the archived seed if it is missing. It uses `self-build` twice, compares `next.bf` with `rebuilt.bf` and runs the rebuilt compiler's tests. This also supports a source change between generations. The previous compiler can build a successor whose bytes differ from its own. The successor must reproduce its own bytes. Both compilations also require agreement with the independent host assembler. The resulting compiler runs the [evolution checks](../evolution/check_build.py).

`make verify` adds a second path to Stage 1 using the archived compiler. It compares the final rebuilt artifact with Stage 1 as well as running the host tests and quarantine checks.

## Driver options

```sh
b=target/release/baifai
$b bootstrap --seed examples/selfhost.bf --stage1 target/baifai/compiler.bf --json
$b self-build examples/core.wire.json target/baifai/core.bf --cross-check --json
$b inspect target/baifai/compiler.bf --source > target/baifai/editable.bf2.json
$b self-build target/baifai/editable.bf2.json target/baifai/edited.bf --json
cmp target/baifai/compiler.bf target/baifai/edited.bf
```

- `bootstrap` needs no compiler binary by default. It reads the four required source and reference pairs from `--corpus-dir` (default `examples`). A missing fixture fails the build. Use `--output-stage2 PATH` to save the result.
- `--seed` runs a previous compiler against the current source after expanding shared types into ordinary structural types. The old parser predates `type_pool`. Its output must equal the Rust assembly. Stages 2 and 3 always consume the original source.
- `--stage1` pins the exact bytes expected from Stage 0. To reproduce the archived compiler, supply `--wire examples/selfhost.wire.json --stage1 examples/selfhost.bf` together.
- For core JSON, `self-build` passes the source bytes directly to `selfhost.compile_wire_to_bf`. The driver checks the output and writes only the bytes returned by the guest. `--compiler PATH` selects a different guest. `--cross-check` additionally requires equality with the Rust assembler. Use it when testing a new compiler or wire feature. `--allow-partial` permits output containing typed holes.
- `--max-steps` defaults to 500 million VM steps per guest call. Contract steps are counted separately. See [logical heap and output limits](COMPILER_SAFETY.md#execution-budgets) for additional controls.

[Guest compact](GUEST_COMPACT.md) parses the scalar subset entirely in BAIFAI. For general compact input, `self-build` uses host lowering, sends the resulting core source to the guest and requires byte equality with the original lowering. The CLI commands `assemble`, `build-total`, `patch` and `commit` also require guest compilation. The host verifier can attach proof metadata after compilation. Set `BAIFAI_COMPILER` to the guest path for these commands outside the normal checkout layout. Make sets it to the absolute path of `rebuilt.bf`. A missing or incompatible compiler is a build error. The editor daemon uses the same compiler for `assemble`, `patch` and `save`, returning the guest report for each. Candidate ranking and speculative type checking, the reference assembler and the verifier remain host services.

## Tested revision

These measurements apply to the source with SHA-256 `84546af4673d3ca2c5bc09d55eda73565f567afd689df4364dde3dc899ea2131`. Recompute them after edits with `bootstrap --seed examples/selfhost.bf --json`.

| Measurement | Value |
|---|---|
| Source, expanded for the old compiler | 888,375 bytes |
| Maintained source, 111 shared type entries | 437,408 bytes |
| Compiler | 182 nodes, 183 aliases, 0 holes, 0 declared effects |
| Executable size | 172,573 bytes |
| One self-compilation | 125,406,238 VM steps and 631,427 contract steps |
| Binary SHA-256 | `00f5274bf577c4a8f103fcbfbf82d716da7ea973d1646eec6d0ce2e0aa572e7a` |
| Program ID | `0b00e9c9f7e0a5e66421cf92c55b3639ec98bd43e016f1e76f985d7ecb2090bc` |

## Trust and proof coverage

The fixed point demonstrates reproducibility on these inputs. It cannot establish compiler correctness on all programs. Both routes execute on the Rust VM. The native host also supplies the CLI, file access, resource enforcement, static validation, full compact `.bfc` lowering, formal verification and gene management. The self-built artifact runs on a VM and does not rebuild a native Rust executable.

The baseline built-in verifier proves five of 178 functions. The opt-in control flow proof and independent source replay cover **178 of 178** with zero bounded certificates. All four tests passed. Both the ordinary and proof-carrying compiler pass the strict totality gate. The published 179-node compiler in `examples/` remains a separate historical fixture.

Use `make safety` to reproduce the [proof report, remaining obligations and limits](COMPILER_SAFETY.md). Rebuilds automatically replay the [cyclic type regression](FAILURES.md). Follow-up work includes full guest lowering, independently checked compiler correctness and [provider usage measurements](../bench/PROVIDER_USAGE.md).
