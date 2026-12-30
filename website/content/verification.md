A test checks specific cases. A proof covers a stated claim under its preconditions. Treat an unsupported operation, resource limit or stale certificate as unresolved. A matching digest identifies bytes. Verify their origin and the claim separately.

## Write a postcondition

Save the [bounds example](/examples/bounds.bfc) as `bounds.bfc`. The line beginning with `!` states that the result must be between 0 and 100, inclusive.

@BOUNDS@

## Read the result

```sh
baifai build-total bounds.bfc bounds.bf
baifai check bounds.bf --strict-total
baifai verify bounds.bf --require-proven --json
baifai run bounds.bf --allow-io
```

The verifier reports `proven` for the function. The test passes 127 and prints 100. The native solver can prove the bounds for the full input type, including negative inputs.

| Certificate | Interpretation |
| --- | --- |
| `proven` | A supported proof or exhaustive finite check established the claim. |
| `bounded_pass` | The cases examined passed. Other inputs may behave differently. |
| `refuted` | The verifier found an input that violates the claim. Inspect the witness. |
| `claimed` | A file says so, and this run did not check it. `verdict` holds what the file says. Run `check --strict-total`. |

## Find a counterexample

Change the postcondition’s upper bound from `100` to `99` and leave the implementation unchanged. Save the new file as `too-low.bfc`. Assemble it without the strict gate, then ask the verifier to check it.

```sh
baifai assemble too-low.bfc too-low.bf
baifai verify too-low.bf --json
```

Look for a counterexample where the function returns 100. Restore the original bound to make the contract true again.

## Scope of a proof

A strict build rejects unresolved holes and declared divergence and requires proof for pure functions. Memory, execution limits and host permissions still apply. A caller must satisfy the function’s preconditions. For details, read the [language reference](/docs/language/).

## Compiler pass checks

The [December 21 build](@CHECKS@/verification) uses BAIFAI Prover to check each compilation individually. It runs the guest compiler as a whole and repeats its four passes separately. An independent reconstruction checks each result.

| Pass | What must agree |
| --- | --- |
| Parser | The complete document, including types and contracts |
| Linker | Resolved calls, declaration order and register mappings |
| Static checker | Success and the identity of the unchanged program |
| Encoder | Every output byte and the program recovered by decoding |

The [December 21, 2026 records](@CHECKS@/verification/results.json) cover 152,252,152 replayed steps in seven builds. Lean separately checked behavior preservation across 270 extracted regions. The compiler in that study reproduced 171,823 bytes. Release 2.2.0 reproduces 175,630.

These proofs assume the same meaning for primitive operations on each side. They rely on the extraction tools, the virtual machine and the host’s handling of compact syntax. Proving the four guest implementations correct for every input and establishing full virtual machine semantics remain open.

## Native ARM64 checks

The [ARM64 backend](@CHECKS@/native) accepts pure integer functions with a single block and no recursive calls. A decoder reads the linked instructions. Lean compares the resulting model with the guest program and checks that calls restore the stack pointer and return address.

| Image | Functions | ARM64 instructions | Peak stack |
| --- | --- | --- | --- |
| Pi scheduler | 6 | 476 | 400 bytes |
| BAIFAI OS | 32 | 2,670 | 1,136 bytes |

The [native results](@CHECKS@/native/results.json) include a hardware run on an ARM64 Mac. The scheduler matched all 256 guest transitions. The Pi boot tests used emulated peripherals. The proof assumes a private, aligned stack, correct instruction decoding and the modeled processor behavior. Startup code, firmware and physical Pi hardware remain outside its scope.
