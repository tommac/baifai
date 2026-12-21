# Opt-in native-v1 execution

The native-v1 profile adds six instructions to flat JSON function bodies. It runs on the host VM using checked, guest-compiled import functions. The v2 container, ordinary VM, compiler source, archived fixtures and proof rules stay unchanged.

## Run the example

```sh
make
make rebuild
b=target/release/baifai
$b native-build examples/native-v1.json target/demo.bf --compiler target/baifai/rebuilt.bf --json
$b native-run target/demo.bf --allow-io --out target/demo.bin --json
od -An -t x1 target/demo.bin
```

The [example](../examples/native-v1.json) returns 1099511627776 and writes five bytes `00 ff 80 81 0a`. Omit both `--out` and `--json` to send raw output to stdout. JSON mode requires `--out PATH` so the two streams never overlap. The runner buffers output until success and replaces an output file atomically. Text `emit` still appends a newline. Both forms count toward one `--max-output-bytes` limit of 16 MiB by default.

## Instruction semantics

Set `"ir_version": 2` and `"profile": "native-v1"` on the source object. An instruction uses the usual flat form `[destination, "opcode", operands...]`. The entry point defaults to `main`. Use `--entry NAME` for any zero-argument function returning `unit` or `i64`.

| Opcode | Arguments | Result |
|---|---|---|
| `f64_add`, `f64_sub`, `f64_mul`, `f64_div` | Two binary64 bit patterns carried in signed `i64` | Binary64 result bits in `i64` |
| `mul_shr_i128` | Three `i64` values, x, y and k | Exact signed 128-bit product shifted right arithmetically by k, then saturated to `i64`. A shift outside 0 through 127 raises `E_SHIFT` |
| `io.write_bytes` | One `bytes` value | `unit`. Copies exact bytes in order, including NUL and invalid UTF-8. Requires declared `io.out` and runtime `--allow-io` |

Binary64 uses integer arithmetic, gradual underflow and nearest rounding with ties to even. Every NaN result has bits `0x7ff8000000000000`. Operations preserve signed zero according to IEEE rules and produce signed infinities for overflow and nonzero division by zero. There is no dynamic rounding mode or exception flag state. For example, `1.0` has the signed integer encoding `4607182418800017408`.

## Trust boundary

The host lowers instructions to calls into the reserved `native.v1.*` namespace. The guest compiles the resulting wire, including six explicit typed holes. The host independently compares every output byte. The CLI records an attempted assembly if telemetry is active. A guest failure stops the build.

The resulting binary is deliberately partial. `native-run` rechecks the module without cached checks, validates every imported node against its full canonical declaration, rejects unrelated holes and disables proof-based contract skipping. The standard VM still fails on a reached hole. Strict totality rejects the module. The native implementation is trusted host code with differential tests. Dedicated binary opcode tags, guest interpreter execution of these operations and deductive proof support remain future work.

Run `cargo test --release --locked --lib --test native` for the arithmetic comparisons, import forgery tests, guest builds, output limits and CLI checks.
