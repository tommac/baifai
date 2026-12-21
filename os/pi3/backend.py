"""Lower verified BAIFAI single-block functions to paired Pi 3B build inputs.

Clang assembles the initial PIC text. The native BAIFAI emitter independently
encodes the records. No opcode accepts an arbitrary machine instruction.
"""
import json
from pathlib import Path
import re
import sys

# ABI with emitter.bfc. Bits 31..26 select a form, 25..0 hold its operands.
ALU = {"bit_and": (14, "and"), "bit_or": (15, "orr"), "bit_xor": (16, "eor"),
       "wadd": (17, "add"), "wsub": (18, "sub"), "wmul": (19, "mul"),
       "shl": (20, "lsl"), "shr": (21, "asr"), "ushr": (22, "lsr")}
COND = {"eq": 0, "ne": 1, "lt": 11, "le": 13, "gt": 12, "ge": 10}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def lower(module):
    require(module["ir_version"] == 2, "bad IR version")
    nodes = {n["bind"]: n for n in module["declarations"]}
    require(1 <= len(nodes) == len(module["declarations"]) <= 64, "bad declaration count")
    aliases = module.get("aliases", {})
    require(not nodes.keys() & aliases.keys(), "duplicate symbol")
    for name in (*nodes, *aliases):
        require(re.fullmatch(r"[a-z][a-z0-9_]*", name), "invalid symbol")
    for target in aliases.values():
        require(target.startswith("@") and target[1:] in nodes, "bad alias")

    lines = ['.section .text.kernel,"ax"', '.balign 4', '.global kernel_begin, kernel_end',
             'kernel_begin:']
    records, offsets, deps, frames = [], {}, {}, {}

    def emit(op, assembly, arg=0):
        lines.append("    " + assembly)
        records.append((op, arg))

    def stack(op, reg, slot):
        # Offset in eight-byte slots, register in the low five bits.
        mnemonic = "str" if op == 3 else "ldr"
        emit(op, f"{mnemonic} x{reg}, [sp, #{8*slot}]", slot << 5 | reg)

    for name, fn in nodes.items():
        require(fn["k"] == "fn" and not fn["eff"] and fn["out"] == "i64" and
                len(fn["in"]) <= 4 and set(fn["in"]) <= {"i64"} and
                not ({"pre", "post", "dec"} & fn.keys()), f"unsupported signature: {name}")
        block, = fn["body"]["b"]
        require(set(block) == {"i", "p", "t"} and not block["p"] and len(block["i"]) <= 160,
                f"expected one bounded straight-line block: {name}")
        deps[name] = set()
        argc = len(fn["in"])
        frame = frames[name] = (8 * (1 + argc + len(block["i"])) + 15) & ~15
        for export in [name] + [a for a, t in aliases.items() if t == "@" + name]:
            offsets[export] = 4 * len(records)
            lines.extend([f".global bf_{export}", f"bf_{export}:"])
        emit(1, f"sub sp, sp, #{frame}", frame)
        stack(3, 30, 0)
        slots = {}
        for i in range(argc):
            slots[f"${i}"] = (i+1, "i64")
            stack(3, i, i+1)

        def load(value, reg, expected="i64"):
            if type(value) in (int, bool) and -(1 << 63) <= value < (1 << 63):
                kind = "bool" if type(value) is bool else "i64"
                for hw in range(4):
                    imm = value >> (16*hw) & 65535
                    if not hw or imm:
                        mnemonic = "movk" if hw else "movz"
                        emit(6 if hw else 5, f"{mnemonic} x{reg}, #{imm}, lsl #{16*hw}",
                             hw << 21 | imm << 5 | reg)
            elif isinstance(value, str) and value in slots:
                slot, kind = slots[value]
                stack(4, reg, slot)
            else:
                raise ValueError(f"{name}: invalid operand {value!r}")
            require(expected in (None, kind), f"{name}: expected {expected}, got {kind}")
            return kind

        for index, (dst, op, *args) in enumerate(block["i"]):
            require(type(dst) is int and dst == index, f"{name}: noncanonical SSA order")
            kind = "i64"
            if op == "call":
                symbol, *params = args
                require(symbol.startswith("@"), "expected symbolic call")
                target = aliases.get(symbol[1:], symbol)[1:]
                require(target in nodes and len(params) == len(nodes[target]["in"]),
                        f"{name}: invalid call {symbol}")
                deps[name].add(target)
                for reg, arg in enumerate(params):
                    load(arg, reg)
                emit(7, f"bl bf_{target}", target)
                emit(8, "mov x9, x0")
            elif op == "sel":
                cond, yes, no = args
                load(cond, 9, "bool")
                kind = load(yes, 10, None)
                load(no, 11, kind)
                emit(9, "cmp x9, #0")
                emit(10, "csel x9, x10, x11, ne")
            elif op in ALU or op in COND:
                left, right = args
                ty = load(left, 9, None if op in ("eq", "ne") else "i64")
                load(right, 10, ty)
                if op in COND:
                    kind = "bool"
                    emit(11, "cmp x9, x10")
                    emit(12, f"cset x9, {op}", COND[op])
                else:
                    code, mnemonic = ALU[op]
                    emit(code, f"{mnemonic} x9, x9, x10")
            else:
                raise ValueError(f"{name}: unsupported opcode {op}")
            slot = len(slots) + 1
            slots[f"%{dst}"] = (slot, kind)
            stack(3, 9, slot)
        term, value = block["t"]
        require(term == "ret", "return required")
        load(value, 0)
        stack(4, 30, 0)
        emit(2, f"add sp, sp, #{frame}", frame)
        emit(13, "ret")

    # Include all roots, even unreachable components. Boot reserves 64 KiB.
    depth = {}
    while len(depth) < len(nodes):
        leaves = {n for n in nodes if deps[n] <= depth.keys()} - depth.keys()
        require(leaves, "recursive kernel")
        for n in leaves:
            depth[n] = frames[n] + max((depth[d] for d in deps[n]), default=0)
    require(max(depth.values()) <= 60 * 1024, "insufficient stack headroom")
    require(len(records) < 1 << 25, "BL range exceeded")
    lines.extend(['kernel_end:', '.section .rodata.ops,"a"', '.balign 4',
                  '.global ops_begin, ops_end', 'ops_begin:'])
    for op, arg in records:
        if op == 7:
            arg = offsets[arg] // 4
        lines.append(f"    .word 0x{op << 26 | arg:08x}")
    lines.append("ops_end:")
    return "\n".join(lines) + "\n", offsets


if __name__ == "__main__":
    src, out = map(Path, sys.argv[1:])
    assembly, positions = lower(json.loads(src.read_text()))
    out.mkdir(parents=True, exist_ok=True)
    (out / "kernel.S").write_text(assembly)
    (out / "offsets.json").write_text(json.dumps(positions, indent=2) + "\n")
