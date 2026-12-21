"""Execute the freestanding binary. Simulate Pi MMIO and observe RAM, PCs and UART."""
import hashlib
import json
from pathlib import Path
import struct
import sys

from unicorn import (Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE,
                     UC_HOOK_CODE)
from unicorn.arm64_const import (UC_ARM64_REG_X0, UC_ARM64_REG_X21, UC_ARM64_REG_PC,
                                UC_ARM64_REG_SP, UC_ARM64_REG_LR)

ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "bench/os"))
from oracle import cases

OUT = ROOT / "target/os"
IMAGE = (OUT / "kernel8.img").read_bytes()
BASE, FIRST, SECOND, STORE, END = 0x80000, 0x100000, 0x140000, 0x180000, 0x190000
UART, TIMER, GPIO = 0x3F201000, 0x3F003004, 0x3F200000
SYMS = {p[-1]: int(p[0], 16) for line in (OUT / "kernel.map").read_text().splitlines()
        if len(p := line.split()) == 5 and p[0] != "VMA"}
KERNEL = IMAGE[SYMS["kernel_begin"]-BASE:SYMS["kernel_end"]-BASE]
BANNER = b"BAIFAI OS 3B\r\nS"
MASK = (1 << 64)-1


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def frame(k, seq, d):
    return bytes((186, k, seq, d, k ^ seq ^ d))


def boot(corrupt=None):
    cpu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    cpu.mem_map(0x70000, END - 0x70000)
    cpu.mem_write(BASE, IMAGE)
    if corrupt == "opcode":
        cpu.mem_write(SYMS["ops_begin"], bytes(4))
    elif corrupt == "operand":
        # A legal frame-size change must also fail, via the byte comparison.
        addr = SYMS["ops_begin"]
        cpu.mem_write(addr, bytes([cpu.mem_read(addr, 1)[0] ^ 16]))
    cpu.mem_map(GPIO, 0x2000)
    cpu.mem_map(TIMER - 4, 0x1000)
    # One damaged checksum, a duplicate, a misbehaving candidate, a valid but
    # equally costly program, a permission request and a real job with byte wrap.
    rx = bytearray(b"\xba\x01\x03\x02\x01" + frame(1, 2, 7) + frame(2, 0, 3) +
                   frame(2, 0, 32) + frame(3, 0, 1) + frame(1, 3, 255))
    expected = b"F" if corrupt else BANNER + b"Q!WCAA-+QWCABN?D--Y\x00QWCA\x01"
    stream, writes, executed = bytearray(), [], set()
    sample = []
    elapsed, busy = 0, False

    def read(cpu, access, addr, size, value, data):
        nonlocal elapsed, busy
        if addr == TIMER:
            if stream.endswith(b"Y"):
                sample.append(elapsed & 255)
            cpu.mem_write(addr, struct.pack("<I", (0xfffffe00 + elapsed) & 0xffffffff))
            elapsed += 500
        elif addr == UART + 0x18:
            busy = not busy
            cpu.mem_write(addr, struct.pack("<I", (0 if rx else 16) | (32 if busy else 0)))
        elif addr == UART:
            require(rx, "RX FIFO underflow")
            cpu.mem_write(addr, struct.pack("<I", rx.pop(0)))

    def write(cpu, access, addr, size, value, data):
        if addr == STORE:
            writes.append(value & MASK)
        elif addr == UART:
            require(not busy, "TX FIFO overrun")
            if stream.endswith(b"Y"):
                require(sample == [value], "granted timer sample unavailable")
                stream.append(0)
            else:
                stream.append(value)
            if len(stream) >= len(expected) or not expected.startswith(stream):
                cpu.emu_stop()

    def observe(cpu, address, size, data):
        executed.add(address)

    for addr in [FIRST + SYMS["bf_emit"] - SYMS["kernel_begin"],
                 SECOND + SYMS["bf_step"] - SYMS["kernel_begin"]]:
        cpu.hook_add(UC_HOOK_CODE, observe, begin=addr, end=addr)
    cpu.hook_add(UC_HOOK_MEM_READ, read, begin=TIMER, end=UART+0x18)
    cpu.hook_add(UC_HOOK_MEM_WRITE, write, begin=UART, end=UART)
    cpu.hook_add(UC_HOOK_MEM_WRITE, write, begin=STORE, end=STORE)
    cpu.emu_start(BASE, END, count=6000000)
    require(stream == expected, f"PC {cpu.reg_read(UC_ARM64_REG_PC):x}, trace {stream!r}")
    if corrupt:
        require(not executed and not writes, "damaged code ran")
        return
    require(len(executed) == 2 and not rx, "missing rebuilt execution or unread input")
    for addr in [FIRST, SECOND]:
        require(cpu.mem_read(addr, len(KERNEL)) == KERNEL, f"rebuilt bytes differ at {addr:x}")
    state = cpu.reg_read(UC_ARM64_REG_X21)
    require((state >> 16) & 0xffffff == 0x021102, "upgrade or retained fallback mismatch")
    require((state >> 40) & 0xcf == 0, "mailbox or allocated page leaked")
    require(len(writes) == 7 and writes[0] == 0, "unexpected journal operation")
    require([call(cpu, "readpair", n) for n in writes] == [0, 0, 321, 321, 578, 578, 769],
            "a staged write became visible or a committed pair was lost")
    require(len(sample) == 1, "missing timer sample")
    return cpu, stream.replace(b"Y\x00", b"Y" + bytes(sample)).decode("latin-1")


def call(cpu, name, *args):
    cpu.reg_write(UC_ARM64_REG_SP, BASE)
    cpu.reg_write(UC_ARM64_REG_LR, END)
    for i, arg in enumerate(args):
        cpu.reg_write(UC_ARM64_REG_X0+i, arg & MASK)
    pc = SECOND + SYMS["bf_"+name] - SYMS["kernel_begin"]
    cpu.emu_start(pc, END, count=30000)
    require(cpu.reg_read(UC_ARM64_REG_PC) == END and cpu.reg_read(UC_ARM64_REG_SP) == BASE,
            f"{name} did not return with a balanced stack")
    return cpu.reg_read(UC_ARM64_REG_X0)


def regress(cpu):
    count = 0
    for fn, args in cases():
        require(call(cpu, fn.__name__, *args) == fn(*args), f"{fn.__name__} {args}")
        count += 1
    # Two counter rollovers. Check both sides of every possible write cut.
    store = old = 0
    for seq in range(1, 514):
        pair = (seq % 256)*256 + (seq*7 % 256)
        staged = call(cpu, "journal", store, pair, 0)
        store = call(cpu, "journal", staged, pair, 1)
        require(call(cpu, "readpair", staged) == old, "staged transaction visible")
        require(call(cpu, "readpair", store) == pair, "committed transaction missing")
        # Flip one payload bit in the newest slot.
        corrupt = store ^ (1 << (32 if seq % 2 else 0))
        require(call(cpu, "readpair", corrupt) == old, "failed checksum recovery")
        old = pair
    for pid in range(16):
        for right in range(16):
            want = pid if pid in (1, 2, 4, 8) and right == pid else 0
            require(call(cpu, "grant", pid, right) == want, "unauthorized grant")
    for code in range(256):
        a, b = divmod(code, 16)
        require(call(cpu, "legal", code) == int(max(a, b) <= 3), "invalid code accepted")
        for x in (0, 1, 127, 254, 255):
            want = 256 if max(a, b) > 2 else (x + a + b) % 256
            require(call(cpu, "execute", code, x) == want, "worker semantics mismatch")
    # Corrupt the previous record after admission. No stale commit may be issued.
    worker = (call(cpu, "initial") & ~(255 << 16)) | (17 << 16)
    prior = call(cpu, "journal", 0, 321, 1)
    request = int.from_bytes(frame(1, 2, 5)[1:], "little")
    q = call(cpu, "step", worker, request, prior, 0)
    w = call(cpu, "step", q, -1, prior, 0)
    stale = call(cpu, "step", w, -1, prior ^ (1 << 32), 0)
    require(stale & 255 == ord("D") and (stale >> 40) & 0xcf == 0, "stale commit")
    for expected in b"CRCD":
        w = call(cpu, "step", w, -1, prior, 0)
        require(w & 255 == expected, "unbounded journal retry")
    require((w >> 40) & 0x100cf == 0, "resource leak after retry")
    return count


if __name__ == "__main__":
    boot("opcode")
    boot("operand")
    machine, trace = boot()
    report = dict(image_sha256=hashlib.sha256(IMAGE).hexdigest(), image_bytes=len(IMAGE),
                  rebuilt_bytes=len(KERNEL), equal_generations=2,
                  damaged_program_rejected=True, wrong_instruction_rejected=True, primitive_cases=regress(machine),
                  journal_commits=513, rights_pairs=256, programs=256, uart=trace)
    (OUT / "emulation.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))
