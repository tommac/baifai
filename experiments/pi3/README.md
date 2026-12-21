# Raspberry Pi 3B kernel experiment

This is a small bare-metal scheduler with two periodic producers, a one-message mailbox and a consumer. All scheduling and message logic lives in [kernel.bfc](kernel.bfc). The [board layer](boot.S) handles AArch64 startup, stack setup, timer polling and serial output. Once the Pi firmware loads the image, it needs no Linux, Rust VM or C library.

**Test status** — The raw image executed in an AArch64 CPU emulator with simulated GPIO, PL011 and timer registers. Physical board startup, firmware, clocks, voltage levels and pin routing still need verification. This is a single-core cooperative executive. There is no preemption, address-space isolation, filesystem, networking or shell. Tasks are bounded state transitions sharing a stack.

## Run the experiment

Run from the BAIFAI repository root with Cargo, the Rust toolchain's LLD and objcopy, Clang with an AArch64 assembler, and Python 3.9+. The build outputs land under `target/pi3/`. The optional CPU test uses Unicorn and may need permission to run JIT-compiled code.

```sh
sh experiments/pi3/build.sh
python3 -m venv target/pi3/venv
target/pi3/venv/bin/python -m pip install unicorn==2.1.4
target/pi3/venv/bin/python experiments/pi3/check.py
```

For the self-hosted route, first run `make` in the repository root, then `sh experiments/pi3/build.sh --self-hosted`. After the host lowers compact syntax, the BAIFAI compiler builds the core program. The script requires exact agreement with the host assembler and sends the guest's inspected output to the ARM64 backend.

The build runs the strict totality gate, extracts the checked core SSA from the resulting binary and translates that IR into ARM64 assembly. [lower.py](lower.py) accepts one straight-line block per pure function with integer arguments, integer return, bitwise operations, equality, selection and acyclic direct calls. It rejects unsupported forms. This is an experimental backend for this subset. The gate covers the BAIFAI functions. It does not prove the native translation, drivers or hardware correct.

The full test compares the ARM64 entry at image offset 4 and the normal BAIFAI VM against an independent queue model for all 32 encodings of the persistent state and all eight timer phases. An invalid double-occupied mailbox deterministically recovers by selecting A. The boot test starts at offset zero, simulates a busy serial port and a wrapping 32-bit clock, and checks the first 32 ticks and the configured register values.

## Hardware test on a spare card

Target a **Raspberry Pi 3 Model B** with BCM2837 and 64-bit-capable firmware. This image assumes the Pi 3 peripheral base and the firmware's standard AArch64 load address of `0x80000`. Other boards, especially Pi 4 and 5, require their own board support.

1. Use a dedicated FAT boot partition with a matching set of official [Raspberry Pi firmware boot files](https://github.com/raspberrypi/firmware/tree/master/boot), including `bootcode.bin`, `start.elf`, `fixup.dat`, `bcm2710-rpi-3-b.dtb` and `overlays/disable-bt.dtbo`. Keep the original SD card separate. The experiment bundle includes only the new kernel, configuration and documentation.
2. Copy the built `kernel8.img` and `config.txt` into the root of that spare boot partition. The image is a **kernel file** that the firmware loads directly. Do not flash it over an SD card or replace a working system's configuration.
3. With power disconnected, connect Pi GPIO14 TX (header pin 8) to a **3.3 V TTL** serial adapter's RX and ground (pin 6) to adapter ground. Leave adapter power disconnected. Use 115200 baud, 8N1, no flow control. Power the Pi normally. The prototype has no HDMI output.
4. Expect the banner followed by four characters per second.

```text
BAIFAI Pi 3
aAbBaA..bBaAaA..aAbBaA..bBaAaA..
```

A becomes ready every four ticks and B every eight. A simultaneous release alternates the first producer. Lowercase means send, uppercase means receive and a dot means idle. The 32-bit microsecond clock wraps about every 72 minutes. The wait loop uses a signed modular difference.

## A larger benchmark

Give each model the same language-neutral input event stream and require an exact output trace. Keep the board interface and grader fixed. Charge tokens for orientation, code generation, diagnostics, repairs and edits. Score the portable task logic independently of hardware setup.

1. Add dynamic tasks with bounded queues, deadlines, cancellation and explicit overload behavior.
2. Add a small persistent journal. Inject a power loss at each write boundary and compare the recovered state with the committed state.
3. Add a watchdog, restart a failed worker and replay the final events without duplicating an acknowledged operation.
4. Change a scheduling rule in an existing implementation. Compare tokens and regressions across models, languages and compiler revisions using fresh and retained sessions.

Reserve unseen event sequences for grading. The public 256-case check is a regression fixture. A separate board qualification run should compare the Pi's serial output with the portable trace before claiming hardware support.
