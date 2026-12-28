# Checked AArch64 backend

Build a position-independent library of pure BAIFAI functions or check the
code embedded in the two Raspberry Pi images. The compiler and the
[pass verification tools](../verification/README.md) are prerequisites for
the full proof targets. Install Clang with AArch64 assembly support.
[elf_link.py](elf_link.py) links the images; it uses LLD and `llvm-objcopy`
where they are installed.

```sh
make native
make native NATIVE_SOURCE=path/to/library.bfc
make native-check
```

The default library source is the [Pi scheduler](../experiments/pi3/kernel.bfc).
[build.py](build.py) uses the guest compiler, strict totality and the
[Pi OS lowering](../os/pi3/backend.py). It links code without firmware or
embedded emitter data and checks every byte before publishing
`target/native/library-<source SHA-256>/functions.bin`. Use the digest in
`verified.json` to identify the exact PIC library. Each exported function is at
its byte offset in `offsets.json`. Call at an aligned executable base plus
that offset using AAPCS64. The library has no startup code. Never boot it
as a Pi kernel.

## What passes

The accepted profile consists of up to 64 pure, acyclic, single-block
functions with zero to four i64 arguments and one i64 return. Each has at most
160 SSA rows. It supports signed comparisons, equality, selection, bitwise
operations, masked shifts, wrapping add/subtract/multiply, Boolean temporaries,
aliases and direct calls. Checked overflow, general control flow, recursion,
contracts, effects and memory operations outside the generated stack frame
are excluded. The maximum nested frame footprint is 60 KiB.

The ordinary Pi builds run [the independent decoder](validate.py), writing
`translation.json`. It rechecks strict totality, reconstructs the guest digest
before certificate attachment, compares the ELF sections with the raw image,
and decodes loads, constants, stack slots, instructions, branches and returns.
It rejects extra text in the function range and validates every component,
including unreachable functions.

`make native-check` additionally checks the fresh guest pass evidence against
each image and runs [the Lean model](Arm64.lean) on the decoded functions.
[prove.py](prove.py) writes a self-contained `Checked.lean` and a `native.json`
report under each of `target/pi3` and `target/os`. The per-function theorems
compare source rows with decoded stack loads and immediate halfwords.
`checked_program` proves the same result and restoration of SP and LR for
every entry, argument list and modeled call depth. The model checks signed
condition flags including overflow, low-six-bit shift counts and arithmetic
modulo 2^64. It assumes an aligned private stack, immutable executable text,
correct extraction of instruction templates and the stated ISA semantics.
The Python decoder, board assembly, peripherals and firmware are outside Lean.

## Reproduction and equipment

| Build | Functions | A64 words | Peak stack bytes | Lean claims |
|---|---:|---:|---:|---:|
| Scheduler | 6 | 476 | 400 | 21 |
| OS | 32 | 2,670 | 1,136 | 47 |

The default library ran directly on an ARM64 Mac. The guest VM agreed on
all 256 scheduler transitions. On an ARM64 development host, run the direct
test after `make native`. It uses Clang to link the exact checked code bytes
into a small local test harness and checks the returned values in the VM.

```sh
python3 -B native/hardware.py
python3 -B native/test_validate.py
# Optional CPU emulation with Unicorn 2.1.4
python3 -B native/verify_vectors.py
python3 -B experiments/pi3/check.py
python3 -B os/pi3/check.py
```

The mutation tests include flipping each of 384 bits in a whole add function.
The emulator additionally agreed on 2,160 instruction cases and ran both boot
paths with simulated peripherals. A physical Pi was not tested.
