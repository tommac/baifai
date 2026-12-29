# BAIFAI 2.0: implementation and modification guide for agents

## 1. The parts

| Source | Responsibility |
|---|---|
| [compiler/compiler.bf2.json](../compiler/compiler.bf2.json) | The compiler: JSON parser, type interning, linking, component ordering, content hashing, `.bf` encoder and decoder, static checks and an interpreter |
| [toolchain/driver.bfc](../toolchain/driver.bfc) | The `baifai` command: arguments, files, replies, sessions, `serve`. It links all parts below into one module. `VERSION` is the version of the release |
| `toolchain/assembler.bfc` | The [second assembler](SELF_HOSTING.md#the-second-assembler), which has to give the compiler's bytes |
| `toolchain/compact.bfc`, `toolchain/bf2p.bfc` | The `.bfc` and `.bfp` frontends: parsing, generics, lowering to core JSON |
| `toolchain/verifier.bfc`, `toolchain/why.bfc` | Proof engine and strict totality gate; why a proof is missing and what to change |
| `toolchain/vm_host.bfc`, `toolchain/cli_core.bfc` | Interpreter with budgets, mocks and failure witnesses; patches, holes, graph and queries |
| `toolchain/evolve.bfc`, `toolchain/ed25519.bfc` | Receipts, scoring, genes and quarantine; SHA-256, SHA-512 and signatures |
| `toolchain/bindgen_app.bfc` | Host bindings and app bundles |
| `toolchain/native.bfc`, `toolchain/native_rt.bfc` | The backend that writes programs for macOS on ARM64, and their runtime |
| `toolchain/native_x86.bfc`, `toolchain/native_linux.bfc` | The same for Linux on x86-64 |
| [evolution/promote.bfc](../evolution/promote.bfc), [lineage/capture.bfc](../lineage/capture.bfc) | For a checkout only: sign the population after its checks; record what each pass of a compiler gives to the next |

## 2. Adding an opcode

Coordinate the following changes in one revision.

1. The parser, hash encoding, checker, codecs and interpreter in [the compiler source](../compiler/compiler.bf2.json).
2. `asm.ops` in `toolchain/assembler.bfc`, from the opcode's description and not from the compiler's code.
3. The frontends, if compact source needs a form for it.
4. The interpreter in `toolchain/vm_host.bfc`, with the operands that a witness shows.
5. The verifier: decoder, typing and effects, the abstract transfer and the SMT-LIB text.
6. Both backends, or a refusal in them.
7. `baifai schema > docs/language.json`, [LANGUAGE.md](LANGUAGE.md) and [GUIDE.md](GUIDE.md).
8. A program that must be accepted and one that must be refused in [proof_controls.json](../evolution/proof_controls.json). Review [compatibility](VERSIONING.md) before introducing any new binary tag.
9. `make lineage-add NOTE="..."`, because the compiler changed.

## 3. Release checklist

1. Raise `VERSION` in `toolchain/driver.bfc`.
2. Run `make rebuild`, `make verify`, `make lineage` and `make promotion-gate`. See [the build guide](SELF_HOSTING.md) for the acceptance criteria.
3. `make download download-check` for each system, and `make start-pin` if the source has come to need a newer starting program.

`python3 verify_baifai_paper.py` checks the archived evidence separately.
