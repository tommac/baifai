# BAIFAI OS for Raspberry Pi 3B

A freestanding single-core agent executive. The firmware loads `kernel8.img` directly at 0x80000. No Linux, C library, display or shell is needed. The scheduling policy, tagged messages, page ownership, fixed workers, recovery, transaction logic, replacement policy and native instruction encoder are BAIFAI. A small assembly layer handles boot, memory, timer and serial registers.

**Runtime on the Pi** — The board boots Raspberry Pi firmware, a small AArch64 hardware shim and the native BAIFAI kernel. The OS has no Rust code or Rust runtime, no BAIFAI bytecode interpreter and no worker virtual machine. The Mac uses Rust tooling, a compiler host and a test VM during development. The emulator and Python serial client also stay on the Mac. No compiler executable or guest bytecode file is installed on the card.

**Qualification** — The image has run under AArch64 CPU emulation with simulated peripherals. Physical firmware, UART routing, caches and power-loss behavior need board qualification. Use an isolated Pi 3 Model B and a dedicated spare boot card. This experimental image accepts unauthenticated local serial traffic. Keep the port physically private.

## First boot on a Pi 3 Model B

Use **`baifai-os-pi3-sd.img`** for the whole card. This local 65 MiB image includes a partition table, FAT32 filesystem, matched Raspberry Pi firmware, configuration, device tree, Bluetooth-disable overlay, licenses and BAIFAI kernel. The smaller `kernel8.img` is a file inside that filesystem. Writing it directly to a card will leave the Pi unable to boot.

1. Insert a **spare microSD** into the Mac using its SD adapter. Writing the image erases the selected card. In [Raspberry Pi Imager](https://www.raspberrypi.com/software/), select Raspberry Pi 3, then **Use custom** under Operating System. Choose `baifai-os-pi3-sd.img`, confirm the destination by card capacity, skip OS customization, and let Imager write and verify. Eject the card and put it in the unpowered Pi. The rest of the card intentionally stays unused.
2. With the Pi and USB adapter unplugged, connect **only three leads** from a **3.3 V TTL** serial adapter. Use the labels on your adapter. The colors below apply to the MusRock FT232 variant with these markings. Keep both power leads disconnected and insulated. A 5 V signal or RS-232 adapter can damage the GPIO pins.

   | Pi physical pin | Pi signal | Connect to adapter |
   |---|---|---|
   | 6 | Ground | GND, black |
   | 8 | GPIO14, TX | RX, green |
   | 10 | GPIO15, RX | TX, blue |

3. Plug the USB end into the Mac. Leave red (5 V) and orange (3.3 V) disconnected. From the repository root run `python3 os/pi3/console.py`. If using the separate first-boot folder, run `python3 console.py` there. No Python packages are required. If several ports exist, specify the FT232 with `--port /dev/cu.usbserial-…` using its actual name. Close other serial programs first.
4. When the Mac says **Power on the Pi now**, connect a 5.1 V, 2.5 A micro-USB supply to the Pi. The Mac waits up to 90 seconds for the first byte at 115200 baud, 8N1, no flow control. No HDMI display, keyboard, networking or login is required. Expect the following output.

```text
Boot confirmed: BAIFAI OS 3B
SQ!WCAA-+QWCABN
PASS  sequence 3, result 1, next sequence 4
```

The test checks the boot trace, a read-only sequence query, a bad checksum, a denied request, timer access, a wraparound job and rejection of a duplicate. To test again while powered, run `python3 os/pi3/console.py --live`. This skips the boot banner and submits one more test job. To submit your own byte, run `python3 os/pi3/console.py --job 186`. The worker adds two modulo 256 and should return 188. State resets on power loss.

If the Mac reports no port, check the USB connection and run `ls /dev/cu.*`. If the test times out, try `--live` in case the startup bytes were missed. Power down before checking crossed TX/RX, common ground, the exact board model and the selected card image. An `F` in place of the banner means kernel reassembly failed. An older kernel may reject the sequence query. Use the matching card image and console together.

## Earlier experimental release

[Pi 3B prerelease and checksums](https://github.com/tommac/baifai/releases/tag/os-pi3-2026-12-21). The published ZIP predates the sequence query needed by the current console. It contains the earlier kernel and configuration, proof and build records, unsigned evolution feedback and its original instructions. It requires separate Raspberry Pi firmware. To reproduce that release, check out the tag `os-pi3-2026-12-21` in a clean copy of the language repository before building.

## Build and test

New builds include the MIT license in the ZIP. This changes the archive checksum. Use the tagged source above to reproduce the original published ZIP.

From the repository root, use Rust with Cargo, Clang's AArch64 assembler, Make and Python 3.9+. The repository's own `native/elf_link.py` links the image. CI builds and emulates the image on pull requests to `main`.

```sh
make os
make os-vm
python3 -m venv target/os-env
target/os-env/bin/python -m pip install unicorn==2.1.4
make os-check ARM_PYTHON=target/os-env/bin/python
```

`make os` rebuilds the compiler with BAIFAI twice and checks signed evolution evidence. The host lowers compact source, the rebuilt BAIFAI compiler assembles the core and the verifier requires every kernel function to pass the strict totality gate. The host backend restricts the target to pure, acyclic, single-block integer functions. Clang assembles the independent reference. A guest-built test checks every instruction produced by the BAIFAI emitter against the linked bytes. The boot assembly, lowering and hardware remain outside the proof.

The build writes `target/os/kernel8.img`, `proof.json`, `build.json`, an unsigned `draft.json` and a `local-backlog.json` of language proposals. The standard evolution receipt rechecks with its own tactics and can classify strict proofs as bounded. Compare the two reports separately. No signature, submission or change to the population occurs. The distribution archive is `target/baifai-os-pi3.zip`. Its entries have fixed metadata so you can compare the complete archive with the published SHA-256 digest. The emulator report is a separate release asset produced by `make os-check`.

`make os-vm` exercises the same lifecycle and 896 portable cases without a board. `make os-check` executes the kernel from its ARM64 entry point, skips the Pi firmware, simulates the peripherals and checks two damaged images, both native routines on all 256 inputs, all 256 selector bytes, 256 access checks and 513 two-phase journal commits across counter rollovers. It also tests UART setup, interrupted frames, timer rollover and the Mac client over a pseudo-terminal. Emulator JIT permissions may be needed.

### Build the card image

Install GNU mtools (tested with 4.0.50) and a FAT checker (macOS includes `/sbin/fsck_msdos`, Linux uses `fsck.fat`). After `make os-check` succeeds, run the following from the repository root.

```sh
python3 -B os/pi3/test_card.py
python3 -B os/pi3/card.py --fetch
(cd target && shasum -a 256 -c baifai-os-pi3-sd.img.sha256)
```

The equivalent single target is `make os-card ARM_PYTHON=target/os-env/bin/python PI3_CARD_FLAGS=--fetch`. Omit the fetch flag for subsequent offline builds. The script checks SHA-256 for each file from [Raspberry Pi firmware 1.20260915](https://github.com/raspberrypi/firmware/tree/6f0881cba8bea8ec24956a5718714730e9936ec5/boot). Use `--firmware DIR` for a local copy of that boot directory. The default cache lives under `target/pi3-firmware`. The firmware is for Raspberry Pi devices under its included terms. The script checks the guest, translation and emulation records, builds a regular file, runs a read-only filesystem check and reads back every file before publishing `target/baifai-os-pi3-sd.img`, its checksum and JSON manifest. It never writes a physical card.

## How the running kernel rebuilds

The boot image contains the BAIFAI policy lowered to a **target-specific** stream of operation records, plus a reference native kernel. Each record specifies a checked instruction form and operands. On core 0, BAIFAI `emit` encodes each instruction, resolves relative calls and assembles the entire position-independent kernel in RAM at 0x100000. The loader requires equality with the reference before any branch into the new bank. The first regenerated emitter builds a second copy at 0x140000. The loader checks that copy too and executes its dispatcher. A zero instruction or a mismatch prints `F` and parks. This check detects translation errors relative to the reference. It has no independent root of trust against replacement of the entire boot image.

The records are read-only inputs to an assembler. The CPU executes ARM64 instructions. The linker accepts only the boot and generated kernel objects as code. The build and card packager check the ELF entry point, the complete set of native functions, the bytes of the two loadable segments and the exact raw image length. The emulation test checks executed blocks against the hardware shim and validated native code ranges, compares each new bank before execution and rejects subsequent writes to an active bank. These are checks on a trusted build and the tested paths. The firmware boots a raw image without ELF page-permission enforcement.

This is native reassembly on the target from pre-lowered records. Full BAIFAI source parsing, general compiler self-build, proof generation, linking and packaging still run on the development host. The boot shim is outside the regenerated kernel.

## Work cycle

A four-way scheduler chooses ingress, worker, storage or egress. This version has a single mailbox, one in-flight job and a four-bit ownership map. The slot holds a byte and sequence with a two-bit tag. Service order is cooperative. A failed worker restores its fallback and retries before commit. The storage service updates a pair of keys, value and last sequence, in one two-slot checksummed RAM journal at 0x180000. It stages the inactive slot with its valid flag clear, commits and reads back before answering. Duplicate or out-of-order operations do not execute. A missing commit retries once (R). A second failure or lost prior sequence releases the slot and returns D. This gives in-session recovery with atomic aligned stores. Cold boot clears the journal. There is no SD filesystem, physical page allocator, process isolation, Ethernet or IP stack.

The two built-in BAIFAI functions are `reference` (increment twice with byte wrap) and `direct` (add two and wrap once). Selector 1 uses the reference result and 2 uses the direct result. The kernel checks equivalence on all 256 inputs before permitting the transition from 1 to 2. All other proposals are rejected, including the old two-nibble worker programs. Serial input can never supply a program or a call address. An invalid active selector triggers fallback and a retry. Selection is eager, so both pure functions can execute. This is a correctness exercise with no measured speedup.

## Startup trace

`S` signals successful reassembly. `Q!WCAA` queues a job, recovers from a deliberately invalid selector, retries, commits and acknowledges with payload A. `-` rejects an unknown selector. `+` selects the checked direct result in place of the reference result. The next job returns B. `N` denies raw transmit access.

## Serial protocol

Send bytes `BA kind seq data xor` in hexadecimal. The checksum is the XOR of kind, sequence and data, excluding the start byte. Allow each response to finish. This is an error check without authentication or encryption.

| Kind | Request | Response |
|---|---|---|
| 1 | Job, next sequence modulo 256, byte input | `QWCA` followed by one raw result byte. `D` rejects wrong sequence. |
| 2 | Request built-in selector 2, sequence ignored | `+` selected, `-` rejected. Boot has already selected 2. |
| 3 | Request a one-shot right, sequence ignored | Right 1 returns `Y` and the low byte of the hardware timer. Other requests return `N`. |
| 4 | Query with exactly `BA 04 00 00 04` | `I` followed by the next sequence byte. No commit or job. |

Malformed kinds and checksums return `?`. A partial frame expires after a 100 ms inter-byte gap or a UART receive error. An embedded `BA` remains valid payload data. After a lost response, pause for more than 100 ms and query the next sequence before resubmitting. The first job after startup is sequence 3. Send `BA 01 03 FF FD` and expect `51 57 43 41 01`. Traffic should be paced. The UART has a finite FIFO and a stalled transmitter can lose output.
