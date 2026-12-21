"""Small, deliberately closed AArch64 backend for inspected BAIFAI kernel IR."""
import json
from pathlib import Path
import re
import sys


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def lower(module):
    require(module["ir_version"] == 2, "bad IR version")
    nodes = {n["bind"]: n for n in module["declarations"]}
    require(len(nodes) == len(module["declarations"]) <= 32, "duplicate or excessive declarations")
    require(nodes["tick"]["in"] == ["i64", "i64"], "tick ABI")
    lines = [".text", ".global bf_tick"]
    emit = lines.append
    dependencies = {}
    for name, fn in nodes.items():
        require(re.fullmatch(r"[a-z][a-z0-9_]*", name), "invalid symbol")
        require(fn["k"] == "fn" and not fn["eff"] and fn["out"] == "i64"
                and len(fn["in"]) <= 4 and set(fn["in"]) <= {"i64"}
                and not ({"pre", "post", "dec"} & fn.keys()), "unsupported signature or contract")
        block, = fn["body"]["b"]
        require(set(block) == {"i", "p", "t"} and not block["p"]
                and len(block["i"]) <= 128, "expected one straight-line block")
        dependencies[name] = set()
        argc = len(fn["in"])
        frame = (8 * (1 + argc + len(block["i"])) + 15) & ~15
        emit(f"bf_{name}:")
        emit(f"    sub sp, sp, #{frame}")
        emit("    str x30, [sp]")
        slots = {}
        for index in range(argc):
            slots[f"${index}"] = 8 * (index + 1)
            emit(f"    str x{index}, [sp, #{8 * (index + 1)}]")

        def load(operand, reg):
            if type(operand) is int and -(1 << 63) <= operand < (1 << 63):
                u = operand & ((1 << 64) - 1)
                emit(f"    movz x{reg}, #{u & 0xffff}")
                for shift in (16, 32, 48):
                    chunk = (u >> shift) & 0xffff
                    if chunk:
                        emit(f"    movk x{reg}, #{chunk}, lsl #{shift}")
            elif isinstance(operand, str) and operand in slots:
                emit(f"    ldr x{reg}, [sp, #{slots[operand]}]")
            else:
                raise ValueError(f"unsupported operand {operand!r}")

        for dst, op, *args in block["i"]:
            require(dst == len(slots) - argc, "expected canonical SSA order")
            if op == "call":
                target = args[0].removeprefix("@")
                require(target in nodes and len(args)-1 == len(nodes[target]["in"]), "bad call")
                dependencies[name].add(target)
                for index, arg in enumerate(args[1:]):
                    load(arg, index)
                emit(f"    bl bf_{target}")
                emit("    mov x9, x0")
            elif op == "sel":
                cond, yes, no = args
                load(cond, 9)
                load(yes, 10)
                load(no, 11)
                emit("    cmp x9, #0")
                emit("    csel x9, x10, x11, ne")
            else:
                left, right = args
                load(left, 9)
                load(right, 10)
                if op in ("eq", "ne"):
                    emit("    cmp x9, x10")
                    emit(f"    cset x9, {op}")
                else:
                    insn = {
                        "bit_and": "and",
                        "bit_or": "orr",
                        "bit_xor": "eor",
                        "shl": "lsl",
                        "ushr": "lsr",
                        "shr": "asr",
                    }.get(op)
                    require(insn, f"unsupported opcode {op}")
                    emit(f"    {insn} x9, x9, x10")
            offset = 8 * (len(slots) + 1)
            slots[f"%{dst}"] = offset
            emit(f"    str x9, [sp, #{offset}]")
        term, value = block["t"]
        require(term == "ret", "return required")
        load(value, 0)
        emit("    ldr x30, [sp]")
        emit(f"    add sp, sp, #{frame}")
        emit("    ret")

    # Every call chain must be finite. The limits above bound stack use to 34 KiB.
    done = set()
    while len(done) < len(nodes):
        leaves = {n for n, deps in dependencies.items() if deps <= done} - done
        require(leaves, "recursion unsupported")
        done.update(leaves)
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    print(lower(json.loads(Path(sys.argv[1]).read_text())), end="")
