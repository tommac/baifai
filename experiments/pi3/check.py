"""Exercise the image as ARM64 code. Only the board peripherals are simulated."""
import json
from pathlib import Path
import struct
import subprocess

from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm64_const import (UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_PC,
                                UC_ARM64_REG_SP, UC_ARM64_REG_LR)

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "target/pi3"
IMAGE = (OUT / "kernel8.img").read_bytes()
BASE = 0x80000
END = 0x8F000
UART, TIMER, GPIO = 0x3F201000, 0x3F003004, 0x3F200000


def expect(condition, message):
    if not condition:
        raise RuntimeError(message)


def machine():
    cpu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    cpu.mem_map(BASE - 0x10000, 0x20000)
    cpu.mem_write(BASE, IMAGE)
    return cpu


def oracle(state, tick):
    """Independent queue model. In a corrupted two-message slot, prefer A."""
    pending = [bool(state & 256) or tick % 4 == 0, bool(state & 512) or tick % 8 == 0]
    mail = "A" if state & 1024 else "B" if state & 2048 else None
    priority = int(bool(state & 4096))
    if mail:
        action, mail = mail, None
    elif any(pending):
        if all(pending):
            winner, priority = priority, 1-priority
        else:
            winner = pending.index(True)
        pending[winner] = False
        action = "ab"[winner]
        mail = action.upper()
    else:
        action = "."
    return (pending[0]*256 + pending[1]*512 + {None:0, "A":1024, "B":2048}[mail]
            + priority*4096 + ord(action))


def check_steps():
    cpu = machine()
    checks = []
    for bits in range(32):
        for tick in range(8):
            state = (bits << 8) | 0xFF
            wanted = oracle(state, tick)
            checks.append(f"(assert (== (@tick {state} {tick}) {wanted}))")
            cpu.reg_write(UC_ARM64_REG_SP, BASE)
            cpu.reg_write(UC_ARM64_REG_LR, END)
            cpu.reg_write(UC_ARM64_REG_X0, state)
            cpu.reg_write(UC_ARM64_REG_X1, tick)
            cpu.emu_start(BASE+4, END, count=2000)
            expect(cpu.reg_read(UC_ARM64_REG_PC) == END and cpu.reg_read(UC_ARM64_REG_SP) == BASE,
                   "ARM64 call did not return with a balanced stack")
            expect(cpu.reg_read(UC_ARM64_REG_X0) == wanted, f"ARM64 mismatch at {state}, {tick}")
    source = Path(__file__).with_name("kernel.bfc").read_text()
    (OUT / "cases.bfc").write_text(source + "\ntest all_states:(do " + " ".join(checks) + ")\n")
    cli = next((p for p in (ROOT / "target/cli/baifai",) if p.exists()), ROOT / "target/release/baifai")
    guest = ROOT / "target/baifai/rebuilt.bf"
    subprocess.run([cli, "self-build", "cases.bfc", "cases.bf", "--compiler", guest,
                    "--cross-check", "--json"], cwd=OUT, check=True, stdout=subprocess.PIPE)
    result = json.loads(subprocess.check_output([cli, "run", "cases.bf", "--no-cache", "--json",
                                               "--max-steps", "1000000"], cwd=OUT))
    expect(result["success"] and [t["status"] for t in result["tests"]] == ["passed"],
           "BAIFAI VM disagreed with the queue model")
    return len(checks)


def check_boot():
    cpu = machine()
    cpu.mem_map(GPIO, 0x2000)
    cpu.mem_map(TIMER - 4, 0x1000)
    banner = b"BAIFAI Pi 3\r\n"
    stream = bytearray()
    timestamps = []
    # Cross the 32-bit hardware counter wrap on the very first wait.
    elapsed = 0
    busy = True

    def read(cpu, access, address, size, value, data):
        nonlocal elapsed, busy
        if address == TIMER:
            cpu.mem_write(address, struct.pack("<I", (0xffff0000 + elapsed) & 0xffffffff))
            elapsed += 50000
        elif address == UART + 0x18:
            cpu.mem_write(address, struct.pack("<I", 32 if busy else 0))
            busy = not busy

    def write(cpu, access, address, size, value, data):
        if address == UART:
            expect(busy, "write while the TX FIFO is full")
            stream.append(value)
            if len(stream) > len(banner):
                timestamps.append(elapsed)
            if len(timestamps) == 32:
                cpu.emu_stop()

    cpu.hook_add(UC_HOOK_MEM_READ, read, begin=TIMER, end=UART + 0x18)
    cpu.hook_add(UC_HOOK_MEM_WRITE, write, begin=UART, end=UART)
    cpu.emu_start(BASE, END, count=200000)
    expect(stream == banner + b"aAbBaA..bBaAaA.." * 2, f"unexpected serial trace {stream!r}")
    expect(timestamps == [50000 + i*250000 for i in range(32)], "timer cadence mismatch")
    word = lambda addr: int.from_bytes(cpu.mem_read(addr, 4), "little")
    expect(word(GPIO+4) & 0x3f000 == 0x24000, "wrong GPIO UART selection")
    expect([word(UART+i) for i in (0x24, 0x28, 0x2c, 0x30)] == [26, 3, 112, 769],
           "wrong serial configuration")
    return stream.decode()


if __name__ == "__main__":
    proof = json.loads((OUT / "proof.json").read_text())
    expect(proof["total_proven"] and len(proof["verification"]) == 6, "missing totality checks")
    print(json.dumps(dict(bytes=len(IMAGE), total_functions=len(proof["verification"]),
                          transitions=check_steps(), simulated_serial=check_boot())))
