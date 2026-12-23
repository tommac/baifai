"""Execute the freestanding binary. Simulate Pi MMIO and observe RAM, PCs and UART."""
import hashlib
import json
import os
from pathlib import Path
import pty
import select
import struct
import sys
import termios
from threading import Event
from concurrent.futures import ThreadPoolExecutor

from unicorn import (Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE,
                     UC_HOOK_BLOCK, UC_HOOK_CODE)
from unicorn.arm64_const import (UC_ARM64_REG_X0, UC_ARM64_REG_X21, UC_ARM64_REG_X26, UC_ARM64_REG_PC,
                                UC_ARM64_REG_SP, UC_ARM64_REG_LR)

ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "bench/os"))
from oracle import cases
import console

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


def machine_at_reset():
    cpu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    cpu.mem_map(0x70000, END - 0x70000)
    cpu.mem_write(BASE, IMAGE)
    cpu.mem_map(GPIO, 0x2000)
    cpu.mem_map(TIMER - 4, 0x1000)
    # Only the shim, validated native BAIFAI and its two completed banks may run.
    # Reject execution in the banner, literal pool, data records, stack or journal.
    active = set()

    def block(cpu, address, size, data):
        end = address + size
        if BASE <= address and end <= SYMS["banner"]:
            return
        if SYMS["kernel_begin"] <= address and end <= SYMS["kernel_end"]:
            return
        for bank in (FIRST, SECOND):
            if bank <= address and end <= bank + len(KERNEL):
                if bank not in active:
                    require(cpu.mem_read(bank, len(KERNEL)) == KERNEL, "executed an incomplete bank")
                    active.add(bank)
                return
        raise RuntimeError(f"execution outside native code at {address:x}")

    def code_write(cpu, access, addr, size, value, data):
        for bank in (FIRST, SECOND):
            if bank <= addr and addr + size <= bank + len(KERNEL):
                require(bank not in active, "changed an executing bank")
                return
        raise RuntimeError(f"write outside native banks at {addr:x}")

    cpu.hook_add(UC_HOOK_BLOCK, block)
    cpu.hook_add(UC_HOOK_MEM_WRITE, code_write, begin=BASE, end=STORE-1)
    return cpu


def boot(corrupt=None):
    cpu = machine_at_reset()
    if corrupt == "opcode":
        cpu.mem_write(SYMS["ops_begin"], bytes(4))
    elif corrupt == "operand":
        # A legal frame-size change must also fail, via the byte comparison.
        addr = SYMS["ops_begin"]
        cpu.mem_write(addr, bytes([cpu.mem_read(addr, 1)[0] ^ 16]))
    # A bad checksum, duplicate, two rejected selectors, timer and a job with byte wrap.
    query = frame(4, 0, 0)
    # An overrun mid-frame and a truncated frame must both allow resync.
    rx = [0, 186, 1, 0x800, 186, 1, None, *query, *b"\xba\x01\x03\x02\x01",
          *frame(1, 2, 7), *frame(2, 0, 3), *frame(2, 0, 32), *frame(3, 0, 1),
          *frame(1, 3, 255), *query]
    expected = b"F" if corrupt else BANNER + b"Q!WCAA-+QWCABNI\x03?D--Y\x00QWCA\x01I\x04"
    stream, writes, executed = bytearray(), [], set()
    sample = []
    elapsed, busy, resume = 0, False, None

    def read(cpu, access, addr, size, value, data):
        nonlocal elapsed, busy, resume
        if addr == TIMER:
            if stream.endswith(b"Y"):
                sample.append(elapsed & 255)
            cpu.mem_write(addr, struct.pack("<I", (0xffff0000 + elapsed) & 0xffffffff))
            elapsed += 500
        elif addr == UART + 0x18:
            busy = not busy
            if rx and rx[0] is None:
                if resume is None:
                    require(cpu.reg_read(UC_ARM64_REG_X26) == (2 << 32) + 1, "lost short frame")
                    resume = elapsed + 110000
                if elapsed >= resume:
                    require(65536 < elapsed and resume - 110000 < 65536, "missed timer rollover")
                    require(cpu.reg_read(UC_ARM64_REG_X26) == 0, "idle did not expire prefix")
                    rx.pop(0)
            empty = not rx or rx[0] is None
            cpu.mem_write(addr, struct.pack("<I", (16 if empty else 0) | (32 if busy else 0)))
        elif addr == UART:
            require(rx, "RX FIFO underflow")
            cpu.mem_write(addr, struct.pack("<I", rx.pop(0)))

    def write(cpu, access, addr, size, value, data):
        if addr == STORE:
            writes.append(value & MASK)
        elif addr == UART:
            require(not busy, "TX FIFO overrun")
            if not stream:
                def word(location):
                    return int.from_bytes(cpu.mem_read(location, 4), "little")
                require(word(GPIO+4) & 0x3f000 == 0x24000, "GPIO14/15 not set to ALT0")
                require([word(UART+i) for i in (0x24, 0x28, 0x2c, 0x30)] == [26, 3, 112, 769],
                        "PL011 not configured for 48 MHz, 115200 8N1 TX and RX")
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
    require((state >> 16) & 0xffffff == 0x020102, "upgrade or retained fallback mismatch")
    require((state >> 40) & 0xcf == 0, "mailbox or allocated page leaked")
    require(len(writes) == 7 and writes[0] == 0, "unexpected journal operation")
    require([call(cpu, "readpair", n) for n in writes] == [0, 0, 321, 321, 578, 578, 769],
            "a staged write became visible or a committed pair was lost")
    require(len(sample) == 1, "missing timer sample")
    return cpu, stream.replace(b"Y\x00", b"Y" + bytes(sample)).decode("latin-1")


def console_test():
    """Connect the actual host serial client to a fresh ARM boot through a PTY."""
    cpu = machine_at_reset()
    master, slave = pty.openpty()
    path = os.ttyname(slave)
    rx = bytearray()
    clock = 0

    ready = Event()

    def client():
        with console.serial_port(path) as fd:
            require(termios.tcgetattr(fd)[0] == termios.IGNBRK, "inherited UART transformations")
            ready.set()
            require(console.check(fd, boot_timeout=5) == (3, 1), "cold console")
        with console.serial_port(path) as live:
            require(console.check(live, live=True) == (4, 1), "reconnected console")
            require(console.check(live, job=186, live=True) == (5, 188), "embedded marker")

    def read(cpu, access, addr, size, value, data):
        nonlocal clock
        if addr == TIMER:
            clock += 500
            value = clock
        elif addr == UART + 0x18:
            if client_result.done():
                cpu.emu_stop()
                return
            if not rx and select.select([master], [], [], 0.001)[0]:
                rx.extend(os.read(master, 64))
            value = 0 if rx else 16
        elif addr == UART:
            value = rx.pop(0)
        else:
            return
        cpu.mem_write(addr, struct.pack("<I", value))

    def write(cpu, access, addr, size, value, data):
        os.write(master, bytes([value & 255]))

    try:
        cpu.hook_add(UC_HOOK_MEM_READ, read, begin=TIMER, end=UART+0x18)
        cpu.hook_add(UC_HOOK_MEM_WRITE, write, begin=UART, end=UART)
        inherited = termios.tcgetattr(slave)
        inherited[0] |= termios.INLCR | termios.IGNCR | termios.IXOFF | termios.PARMRK
        termios.tcsetattr(slave, termios.TCSANOW, inherited)
        with ThreadPoolExecutor(1) as pool:
            client_result = pool.submit(client)
            if not ready.wait(2):
                client_result.result(timeout=1)
                raise RuntimeError("console did not open")
            cpu.emu_start(BASE, END, count=10000000, timeout=12000000)
            client_result.result(timeout=2)
        require(termios.tcgetattr(slave)[0] == inherited[0], "serial flags not restored")
    finally:
        os.close(master)
        os.close(slave)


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
    initial = call(cpu, "initial")
    worker = (initial & ~(255 << 16)) | (1 << 16)
    for code in range(256):
        prefix = 0
        message = frame(1, 3, code)
        for size, byte in enumerate(message):
            if size:
                require(call(cpu, "receive", prefix, 186, 100000) == 1 << 32, "late marker")
                require(call(cpu, "receive", prefix, byte | 0x100, 0) == 0, "UART error")
            prefix = call(cpu, "receive", prefix, byte, 99999)
        require(prefix == (5 << 32) | int.from_bytes(message[1:], "little"), "framing")
        want = (code + 2) & 255
        require(call(cpu, "reference", code) == call(cpu, "direct", code) == want,
                "fixed native routines disagree")
        require(call(cpu, "trial", 2, code) == 1, "native trial")
        # Even forged trial success cannot install a third worker or a supplied program.
        request = int.from_bytes(frame(2, 0, code)[1:], "little")
        result = call(cpu, "step", worker, request, 0, 1)
        require(result & 255 == (43 if code == 2 else 45), "unexpected selector accepted")
        require((result >> 16) & 0xffffff == (0x020102 if code == 2 else 0x010101),
                "unexpected worker state")
        unknown = (initial | (code << 16) | (255 << 8))
        action = call(cpu, "worker", unknown)
        require(action & 255 == (87 if code in (1, 2) else 33), "unknown worker did not retry")
    # Corrupt the previous record after admission. No stale commit may be issued.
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
    console_test()
    report = dict(image_sha256=hashlib.sha256(IMAGE).hexdigest(), image_bytes=len(IMAGE),
                  rebuilt_bytes=len(KERNEL), equal_generations=2,
                  damaged_program_rejected=True, wrong_instruction_rejected=True, primitive_cases=regress(machine),
                  journal_commits=513, rights_pairs=256, native_worker_inputs=256, frame_payloads=256,
                  worker_selectors=256, native_execution_checked=True,
                  test_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  uart_setup_checked=True, serial_recovery=True, idle_rollover=True, pty_console=True,
                  console_sha256=hashlib.sha256(Path(console.__file__).read_bytes()).hexdigest(),
                  uart=trace)
    (OUT / "emulation.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))
