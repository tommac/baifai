"""Optional A64 instruction decoder cross-check using the local Unicorn emulator."""
import itertools
import operator

from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM
from unicorn.arm64_const import (UC_ARM64_REG_SP, UC_ARM64_REG_LR, UC_ARM64_REG_PC,
                                UC_ARM64_REG_X0, UC_ARM64_REG_X1)

from test_validate import text, ARGS, RETURN
from validate import BINARY, COMPARE

MASK = (1 << 64) - 1


def reference(op, a, b):
    ops = {"wadd": operator.add, "wsub": operator.sub, "wmul": operator.mul,
           "bit_and": operator.and_, "bit_or": operator.or_, "bit_xor": operator.xor,
           "shr": lambda x, y: x >> (y & 63), "ushr": lambda x, y: (x & MASK) >> (y & 63),
           "shl": lambda x, y: x << (y & 63), "lt": operator.lt, "le": operator.le,
           "gt": operator.gt, "ge": operator.ge, "eq": operator.eq, "ne": operator.ne}
    value = ops[op](a, b)
    if type(value) is bool:
        value = a if value else b
    return value & MASK


def check():
    values = [0, 1, -1, -2, 31, 63, 64, 65, 127, 255, -(1 << 63), (1 << 63) - 1]
    count = 0
    for word, op in {**BINARY, **COMPARE}.items():
        if word in BINARY:
            code = ARGS + text(word) + RETURN
        else:
            code = text(0xD100C3FF) + ARGS[4:] + text(
                0xEB0A013F, word, 0xF9000FE9, 0xF9400FE9, 0xF94007EA, 0xF9400BEB, 0xF100013F,
                0x9A8B1149, 0xF90013E9, 0xF94013E0, 0xF94003FE, 0x9100C3FF, 0xD65F03C0)
        cpu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        cpu.mem_map(0x70000, 0x20000)
        cpu.mem_write(0x80000, code)
        for a, b in itertools.product(values, values):
            cpu.reg_write(UC_ARM64_REG_SP, 0x80000)
            cpu.reg_write(UC_ARM64_REG_LR, 0x81000)
            cpu.reg_write(UC_ARM64_REG_X0, a & MASK)
            cpu.reg_write(UC_ARM64_REG_X1, b & MASK)
            cpu.emu_start(0x80000, 0x81000, count=30)
            got = cpu.reg_read(UC_ARM64_REG_X0)
            want = reference(op, a, b)
            if got != want or cpu.reg_read(UC_ARM64_REG_SP) != 0x80000 or cpu.reg_read(UC_ARM64_REG_PC) != 0x81000:
                raise RuntimeError((op, a, b, got, want))
            count += 1
    print(count, "emulated arithmetic and comparison vectors agreed")


if __name__ == "__main__":
    check()
