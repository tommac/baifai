Tests check cases. Proofs establish claims under preconditions. Unsupported operations, resource limits and stale certificates leave claims open. Digests identify bytes. Verify origin and claim separately.

## Write a postcondition

Save [bounds.bfc](/examples/bounds.bfc). The `!` line requires a result from 0 through 100.

@BOUNDS@

## Read the result

```sh
baifai build-total bounds.bfc bounds.bf
baifai check bounds.bf --strict-total
baifai verify bounds.bf --require-proven --json
baifai run bounds.bf --allow-io
```

The test passes 127 and prints 100. The native solver proves the bounds for every input, including negative values.

| Certificate | Interpretation |
| --- | --- |
| `proven` | A supported proof or exhaustive finite check established the claim. |
| `bounded_pass` | The cases examined passed. Other inputs may behave differently. |
| `refuted` | The verifier found an input that violates the claim. Inspect the witness. |
| `claimed` | A file says so, and this run did not check it. `verdict` holds what the file says. Run `check --strict-total`. |

## Find a counterexample

Change only the postcondition’s upper bound from `100` to `99`. Save as `too-low.bfc`. Assemble without the strict gate.

```sh
baifai assemble too-low.bfc too-low.bf
baifai verify too-low.bf --json
```

Find a witness returning 100. Restore the original bound.

## Scope of a proof

[Strict builds](/docs/language/) reject holes and declared divergence and require proofs for pure functions. Callers must meet preconditions. Memory, execution limits and host permissions still apply.

## Compiler pass checks

In the [December 21 build](@CHECKS@/verification), BAIFAI Prover runs the guest compiler, repeats each pass and independently reconstructs its result.

| Pass | What must agree |
| --- | --- |
| Parser | The complete document, including types and contracts |
| Linker | Resolved calls, declaration order and register mappings |
| Static checker | Success and the identity of the unchanged program |
| Encoder | Every output byte and the program recovered by decoding |

The [December 21, 2026 records](@CHECKS@/verification/results.json) cover 152,252,152 replayed steps in seven builds. Lean separately checked behavior preservation across 270 extracted regions. The compiler in that study reproduced 171,823 bytes. Release 2.2.0 reproduces 175,630.

Proofs assume shared primitive semantics and trust extraction, the VM and host parsing. General pass correctness and full VM semantics remain open.

In 2.4.0, strict safety and termination checks cover 162 of 181 functions in the pinned download and all 182 in the guarded candidate. The candidate has 182 external result equations and two built-in postconditions. [AI review](https://github.com/tommac/baifai/blob/v2.4.0/verification/guarded-result-review.md) found 29 stronger requirements still open.

## Native ARM64 checks

The [ARM64 backend](@CHECKS@/native) accepts pure integer functions with a single block and no recursive calls. A decoder reads the linked instructions. Lean compares the resulting model with the guest program and checks that calls restore the stack pointer and return address.

| Image | Functions | ARM64 instructions | Peak stack |
| --- | --- | --- | --- |
| Pi scheduler | 6 | 476 | 400 bytes |
| BAIFAI OS | 32 | 2,670 | 1,136 bytes |

The [native results](@CHECKS@/native/results.json) include a hardware run on an ARM64 Mac. The scheduler matched all 256 guest transitions. The Pi boot tests used emulated peripherals. The proof assumes a private, aligned stack, correct instruction decoding and the modeled processor behavior. Startup code, firmware and physical Pi hardware remain outside its scope.
