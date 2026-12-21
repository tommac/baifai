# BAIFAI OS for Raspberry Pi 3B

A freestanding single-core agent executive. The firmware loads `kernel8.img` directly at 0x80000. No Linux, C library, display or shell is needed. The scheduling policy, tagged messages, page ownership, worker verifier and executor, recovery, transaction logic, replacement policy and native instruction encoder are BAIFAI. A small assembly layer handles boot, memory, timer and serial registers.

**Qualification** — The image has run under AArch64 CPU emulation with simulated peripherals. Physical firmware, UART routing, caches and power-loss behavior need board qualification. Use an isolated Pi 3 Model B and a dedicated spare boot card. This experimental image accepts unauthenticated local serial traffic. Keep the port physically private.

## Experimental release

[Download the Pi 3B prerelease and checksums](https://github.com/tommac/baifai/releases/tag/os-pi3-2026-12-21). The ZIP contains the kernel, configuration, guest build and proof records, unsigned evolution feedback and these instructions. Raspberry Pi firmware is separate. To reproduce this release, check out the tag `os-pi3-2026-12-21` in a clean copy of the language repository before building.

## Build and test

New builds include the MIT license in the ZIP. This changes the archive checksum. Use the tagged source above to reproduce the original published ZIP.

From the repository root, use Rust with Cargo, Clang's AArch64 assembler, Make and Python 3.9+. The Rust toolchain must include LLD and objcopy.

```sh
make os
make os-vm
python3 -m venv target/os-env
target/os-env/bin/python -m pip install unicorn==2.1.4
make os-check ARM_PYTHON=target/os-env/bin/python
```

`make os` rebuilds the compiler with BAIFAI twice and checks signed evolution evidence. The host lowers compact source, the rebuilt BAIFAI compiler assembles the core and the verifier requires every kernel function to pass the strict totality gate. The host backend restricts the target to pure, acyclic, single-block integer functions. Clang assembles the independent reference. A guest-built test checks every instruction produced by the BAIFAI emitter against the linked bytes. The boot assembly, lowering and hardware remain outside the proof.

The build writes `target/os/kernel8.img`, `proof.json`, `build.json`, an unsigned `draft.json` and a `local-backlog.json` of language proposals. The standard evolution receipt rechecks with its own tactics and can classify strict proofs as bounded. Compare the two reports separately. No signature, submission or change to the population occurs. The distribution archive is `target/baifai-os-pi3.zip`. Its entries have fixed metadata so you can compare the complete archive with the published SHA-256 digest. The emulator report is a separate release asset produced by `make os-check`.

`make os-vm` exercises the same lifecycle and 896 portable cases without a board. `make os-check` adds a full CPU boot, two damaged-image boots, all 256 worker encodings, 256 access checks and 513 two-phase journal commits across counter rollovers. Emulator JIT permissions may be needed.

## How the running kernel rebuilds

The boot image contains the BAIFAI policy lowered to a **target-specific** stream of operation records, plus a reference native kernel. Each record specifies a checked instruction form and operands. On core 0, BAIFAI `emit` encodes each instruction, resolves relative calls and assembles the entire position-independent kernel in RAM at 0x100000. The loader requires equality with the reference before any branch into the new bank. The first regenerated emitter builds a second copy at 0x140000. The loader checks that copy too and executes its dispatcher. A zero instruction or a mismatch prints `F` and parks. This check detects translation errors relative to the reference. It has no independent root of trust against replacement of the entire boot image.

This is native reassembly on the target from pre-lowered records. Full BAIFAI source parsing, general compiler self-build, proof generation, linking and packaging still run on the development host. The boot shim is outside the regenerated kernel.

## Work cycle

A four-way scheduler chooses ingress, worker, storage or egress. This version has a single mailbox, one in-flight job and a four-bit ownership map. The slot holds a byte and sequence with a two-bit tag. Service order is cooperative. A failed worker restores its fallback and retries before commit. The storage service updates a pair of keys, value and last sequence, in one two-slot checksummed RAM journal at 0x180000. It stages the inactive slot with its valid flag clear, commits and reads back before answering. Duplicate or out-of-order operations do not execute. A missing commit retries once (R). A second failure or lost prior sequence releases the slot and returns D. This gives in-session recovery with atomic aligned stores. Cold boot clears the journal. There is no SD filesystem, physical page allocator, process isolation, Ethernet or IP stack.

Worker programs contain two four-bit operations. Zero skips, one increments, two adds two and three explicitly fails. The verifier rejects all other operations. Each worker processes one byte, wraps modulo 256 and has no direct hardware access. A proposed program must be legal, match the required input-plus-two function for all 256 byte values, and use fewer active operations. The running kernel retains the previous program for recovery. A smaller active operation count is a cost proxy. It does not demonstrate a speedup in the branchless executor. Changes are volatile and limited to the worker slot.

## Hardware setup

1. Prepare a separate FAT boot partition with matched official Raspberry Pi firmware including `bootcode.bin`, `start.elf`, `fixup.dat`, `bcm2710-rpi-3-b.dtb` and `overlays/disable-bt.dtbo`. Firmware is not bundled.
2. Copy the archive's `kernel8.img` and `config.txt` as files in the root of that partition. Never write the kernel file over a whole disk.
3. With power disconnected, use a **3.3 V TTL** serial adapter. Connect GPIO14 TX (pin 8) to RX, GPIO15 RX (pin 10) to TX and ground (pin 6) to ground. Leave adapter power disconnected. Use 115200 baud, 8N1, without flow control. Power the Pi normally.
4. Expect the following startup bytes, then the board waits for framed input.

```text
BAIFAI OS 3B
SQ!WCAA-+QWCABN
```

`S` signals successful reassembly. `Q!WCAA` queues a job, handles a deliberately failing worker, retries, commits and acknowledges with payload A. `-` rejects invalid code. `+` installs the fused program 0x02 in place of 0x11. The next job returns B. `N` denies raw transmit access.

## Serial protocol

Send bytes `BA kind seq data xor` in hexadecimal. The checksum is the XOR of kind, sequence and data, excluding the start byte. Allow each response to finish. This is an error check without authentication or encryption.

| Kind | Request | Response |
|---|---|---|
| 1 | Job, next sequence modulo 256, byte input | `QWCA` followed by one raw result byte. `D` rejects wrong sequence. |
| 2 | Propose worker byte in data, sequence ignored | `+` installed, `-` rejected. The boot winner already costs one operation. |
| 3 | Request a one-shot right, sequence ignored | Right 1 returns `Y` and the low byte of the hardware timer. Other requests return `N`. |

Malformed kinds and checksums return `?`. The first job after startup is sequence 3. Send `BA 01 03 FF FD` and expect `51 57 43 41 01`. Traffic should be paced. The UART has a finite FIFO and a stalled transmitter can lose output.
