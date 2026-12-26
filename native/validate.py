"""Translation validation for linked BAIFAI AArch64 integer functions.

The decoder does not import a backend, assembler, or instruction record table.
Each accepted sequence reads immutable, initialized frame slots, calculates one
symbolic result, then writes a fresh slot. Equality with the typed SSA row lets
us name this result %i in all subsequent rows. Calls use the same argument and
result convention, with induction over the checked acyclic dependency graph.
This checks all inputs under the instruction meanings below, with an aligned,
private stack and executable immutable code. It does not check boot or MMIO.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys


def require(test, message):
    if not test:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def source_functions(module):
    """Type-check the closed subset. Booleans have canonical word values 0/1."""
    require(set(module) <= {"ir_version", "name", "declarations", "aliases"} and
            type(module["ir_version"]) is int and module["ir_version"] == 2, "expected IR v2")
    decls = module["declarations"]
    nodes = {fn["bind"]: fn for fn in decls}
    aliases = module.get("aliases", {})
    require(0 < len(nodes) == len(decls) <= 64 and isinstance(aliases, dict)
            and not nodes.keys() & aliases.keys(), "bad declaration or alias table")
    symbols = {name: name for name in nodes}
    for alias, target in aliases.items():
        require(target.startswith("@") and target[1:] in nodes, "unknown alias target")
        symbols[alias] = target[1:]
    for name in symbols:
        require(name != "self" and re.fullmatch("[a-z][a-z0-9_]*", name), "invalid symbol")
    for name, fn in nodes.items():
        require(set(fn) == {"bind", "k", "eff", "in", "out", "body"} and fn["k"] == "fn"
                and fn["eff"] == [] and fn["out"] == "i64" and len(fn["in"]) <= 4
                and fn["in"] == ["i64"] * len(fn["in"]), f"{name}: unsupported signature")
    return nodes, symbols


def source_rows(fn, nodes, symbols):
    require(set(fn["body"]) == {"b"}, "unsupported region")
    block, = fn["body"]["b"]
    require(set(block) == {"p", "i", "t"} and block["p"] == [] and len(block["i"]) <= 160,
            "expected one bounded straight-line block")
    types = {f"${i}": "i64" for i in range(len(fn["in"]))}

    def operand(value):
        if type(value) is bool:
            return "bool", int(value)
        if type(value) is int:
            require(-(1 << 63) <= value < (1 << 63), "out-of-range literal")
            return "i64", value % (1 << 64)
        require(isinstance(value, str) and value in types, f"unknown SSA operand {value!r}")
        return types[value], value

    rows = []
    for i, (dst, op, *args) in enumerate(block["i"]):
        require(type(dst) is int and dst == i, "noncanonical destination")
        if op == "call":
            symbol, *args = args
            require(symbol.startswith("@") and symbol[1:] in symbols, "unknown call target")
            target = symbols[symbol[1:]]
        values = [operand(arg) for arg in args]
        kinds = [kind for kind, _ in values]
        terms = tuple(value for _, value in values)
        if op == "call":
            require(kinds == nodes[target]["in"], "bad arguments")
            terms = (target, *terms)
            result = "i64"
        elif op == "sel":
            require(len(kinds) == 3 and kinds[0] == "bool" and kinds[1] == kinds[2], "bad sel")
            result = kinds[1]
        elif op in ("eq", "ne"):
            require(len(kinds) == 2 and kinds[0] == kinds[1], "bad equality")
            result = "bool"
        else:
            require(kinds == ["i64", "i64"], "expected two i64 operands")
            if op in ("lt", "le", "gt", "ge"):
                result = "bool"
            else:
                require(op in ("wadd", "wsub", "wmul", "bit_and", "bit_or", "bit_xor",
                               "shl", "shr", "ushr"), f"unsupported operation {op}")
                result = "i64"
        types[f"%{i}"] = result
        rows.append((op, *terms))
    term, value = block["t"]
    kind, term_value = operand(value)
    require(term == "ret" and kind == "i64", "expected i64 return")
    return [*rows, ("ret", term_value)]


# Exact 64-bit forms with Rd=Rn=x9, Rm=x10. Shift amounts use the low
# six bits and ADD/SUB/MUL compute the low 64 bits without overflow traps.
BINARY = {
    0x8A0A0129: "bit_and", 0xAA0A0129: "bit_or", 0xCA0A0129: "bit_xor",
    0x8B0A0129: "wadd", 0xCB0A0129: "wsub", 0x9B0A7D29: "wmul",
    0x9ACA2129: "shl", 0x9ACA2929: "shr", 0x9ACA2529: "ushr",
}
# CSET is CSINC X9,XZR,XZR,<inverse condition>. CMP X9,X10 uses signed
# conditions N!=V (LT), Z||N!=V (LE), !Z&&N==V (GT), N==V (GE).
COMPARE = {
    0x9A9F17E9: "eq", 0x9A9F07E9: "ne", 0x9A9FA7E9: "lt",
    0x9A9FC7E9: "le", 0x9A9FD7E9: "gt", 0x9A9FB7E9: "ge",
}


class Decoder:
    def __init__(self, code, start, end, entries):
        self.code, self.pc, self.end = code, start, end
        self.entries = entries
        self.slots = {}

    def peek(self):
        require(self.pc < self.end, "truncated function")
        return struct.unpack_from("<I", self.code, self.pc)[0]

    def take(self):
        word = self.peek()
        self.pc += 4
        return word

    def expect(self, value):
        require(self.peek() == value, f"byte {self.pc}: expected 0x{value:08x}, got 0x{self.peek():08x}")
        self.take()

    def store(self, reg, name):
        # Slot 0 is reserved for the link register. The caller's frame lies
        # strictly above every local slot. AAPCS64 requires SP aligned to 16.
        slot = 1 + len(self.slots)
        require(8 * slot < self.frame, "store outside frame")
        self.expect(0xF90003E0 | slot << 10 | reg)
        self.slots[slot] = name

    def load(self, reg):
        word = self.take()
        if word & 0xFFC003FF == 0xF94003E0 | reg:  # LDR Xt,[SP,#imm12*8]
            slot = (word >> 10) & 4095
            require(slot in self.slots, "read of unwritten or reserved stack slot")
            return self.slots[slot]
        require(word & 0xFFE0001F == 0xD2800000 | reg, f"expected materialization into x{reg}")
        # MOVZ clears all other bits. MOVK replaces exactly one halfword.
        value = (word >> 5) & 65535
        while self.peek() & 0xFF80001F == 0xF2800000 | reg:
            word = self.take()
            shift = ((word >> 21) & 3) * 16
            value = (value & ~(65535 << shift)) | (((word >> 5) & 65535) << shift)
        return value

    def operation(self):
        if self.peek() >> 26 != 0b100101 and self.peek() & 31 == 9:
            left, right = self.load(9), self.load(10)
            if self.peek() in BINARY:
                return BINARY[self.take()], left, right
            if self.peek() == 0xEB0A013F:  # CMP X9,X10
                self.take()
                require(self.peek() in COMPARE, "unrecognized signed comparison")
                return COMPARE[self.take()], left, right
            other = self.load(11)
            self.expect(0xF100013F)  # CMP X9,#0
            self.expect(0x9A8B1149)  # CSEL X9,X10,X11,NE
            return "sel", left, right, other

        args = []
        # BL stores PC+4 in x30. Nothing is live across a call except immutable
        # stack slots including the saved return address. Do not read any caller
        # scratch registers after BL until they have been initialized again.
        while self.peek() >> 26 != 0b100101:
            require(len(args) < 4, "too many native arguments")
            args.append(self.load(len(args)))
        delta = self.peek() & 0x3ffffff
        if delta & 0x2000000:
            delta -= 0x4000000
        target = self.pc + 4 * delta
        require(target in self.entries, "BL must target an exact function entry")
        self.take()
        self.expect(0xAA0003E9)  # MOV X9,X0
        return "call", self.entries[target], *args

    def check(self, argc, rows):
        prologue = self.take()
        require(prologue & 0xFFC003FF == 0xD10003FF, "expected SUB SP,SP,#imm12")
        self.frame = (prologue >> 10) & 4095
        require(self.frame > 0 and self.frame % 16 == 0, "bad frame alignment or size")
        self.expect(0xF90003FE)  # STR X30,[SP]
        for i in range(argc):
            self.store(i, f"${i}")
        for i, expected in enumerate(rows[:-1]):
            actual = self.operation()
            require(actual == expected, f"%{i}: decoded {actual}, expected {expected}")
            self.store(9, f"%{i}")
        require(("ret", self.load(0)) == rows[-1], "wrong return value")
        self.expect(0xF94003FE)  # LDR X30,[SP]
        self.expect(0x910003FF | self.frame << 10)  # ADD SP,SP,#imm12
        self.expect(0xD65F03C0)  # RET X30
        require(self.pc == self.end, "extra bytes after return")
        return self.frame


def validate(module: dict, code: bytes, offsets: dict[str, int]) -> dict:
    """Check raw linked text, covering every byte. Offsets are relative to code[0]."""
    try:
        nodes, symbols = source_functions(module)
        require(len(code) % 4 == 0 and set(offsets) == set(symbols), "incomplete exports or text")
        for name, addr in offsets.items():
            require(type(addr) is int and 0 <= addr < len(code) and addr % 4 == 0,
                    f"invalid offset for {name}")
            require(addr == offsets[symbols[name]], f"alias {name} points at wrong entry")
        entries = {offsets[n]: n for n in nodes}
        require(len(entries) == len(nodes) and 0 in entries, "duplicate or missing entry")
        starts = sorted(entries)
        calls, functions = {}, {}
        for start, end in zip(starts, starts[1:] + [len(code)]):
            name = entries[start]
            fn = nodes[name]
            try:
                rows = source_rows(fn, nodes, symbols)
                frame = Decoder(code, start, end, entries).check(len(fn["in"]), rows)
            except ValueError as exc:
                raise ValueError(f"{name}: {exc}") from exc
            calls[name] = {row[1] for row in rows if row[0] == "call"}
            functions[name] = dict(offset=start, words=(end - start) // 4, frame_bytes=frame,
                                   ssa_rows=len(rows)-1)
        # Validate every component, even functions unreachable from the boot entry.
        depth = {}
        while len(depth) < len(nodes):
            ready = [n for n in nodes if n not in depth and calls[n] <= depth.keys()]
            require(ready, "recursive calls cannot be certified")
            for name in ready:
                depth[name] = functions[name]["frame_bytes"] + max(
                    (depth[n] for n in calls[name]), default=0)
                functions[name]["stack_bytes"] = depth[name]
        require(max(depth.values()) <= 60 * 1024, "insufficient Pi stack headroom")
        return dict(verified=True, scope="straight-line i64/bool AArch64 functions",
                    text_sha256=digest(code), words=len(code) // 4, exports=dict(offsets),
                    functions=functions, max_stack_bytes=max(depth.values()))
    except (TypeError, KeyError, IndexError, AttributeError, struct.error) as exc:
        raise ValueError(f"malformed module, text or offsets: {exc}") from exc


def linked_text(elf, image, base=0x80000):
    """Locate the function range using an unstripped ELF64 and match raw image bytes."""
    def section_bytes(s):
        pos, size = s[4:6]
        require(pos + size <= len(elf), "truncated ELF section")
        return elf[pos:pos+size]

    require(len(elf) >= 64, "truncated ELF header")
    hdr = struct.unpack_from("<16sHHIQQQIHHHHHH", elf)
    require(hdr[0][:7] == b"\x7fELF\x02\x01\x01" and hdr[1:4] == (2, 183, 1)
            and hdr[11] == 64, "expected linked little-endian AArch64 ELF64")
    off, count = hdr[6], hdr[12]
    require(count > 0 and off + count * 64 <= len(elf), "bad ELF section table")
    sections = list(struct.iter_unpack("<IIQQQQIIQQ", elf[off:off+count*64]))
    # Reconstruct objcopy's raw image from non-overlapping allocated sections.
    code_sections, loaded = [], []
    for idx, section in enumerate(sections):
        kind, flags, address, _, size = section[1:6]
        if not (flags & 2 and size):  # SHF_ALLOC
            continue
        require(kind == 1, "unexpected allocated ELF section")
        loaded.append((address-base, section_bytes(section)))
        if flags & 4:  # SHF_EXECINSTR
            require(not flags & 1, "writable executable text")
            code_sections.append(idx)
    require(len(code_sections) == 1, "expected one executable section")
    last = 0
    for start, data in sorted(loaded):
        end = start + len(data)
        require(last <= start and end <= len(image) and not any(image[last:start])
                and image[start:end] == data, "ELF and raw image differ")
        last = end
    require(last == len(image), "trailing raw image data")
    text_idx = code_sections[0]
    text = sections[text_idx]
    tables = [s for s in sections if s[1] == 2]
    require(len(tables) == 1, "expected one ELF symbol table")
    table = tables[0]
    require(table[9] == 24 and table[5] % 24 == 0 and table[6] < count
            and sections[table[6]][1] == 3, "bad symbol table")
    strings = section_bytes(sections[table[6]])
    symbols, exports = {}, {}
    for pos, _, _, section, addr, _ in struct.iter_unpack("<IBBHQQ", section_bytes(table)):
        stop = strings.find(b"\0", pos)
        require(stop >= pos, "bad symbol name")
        name = strings[pos:stop].decode("ascii")
        if name.startswith("bf_") or name in ("kernel_begin", "kernel_end"):
            require(section == text_idx and name not in symbols, "invalid or duplicate text symbol")
            symbols[name] = addr
            if name.startswith("bf_"):
                exports[name[3:]] = addr
    require(exports, "missing BAIFAI symbols")
    first = symbols.get("kernel_begin", min(exports.values()))
    end = symbols.get("kernel_end", text[3] + text[5])
    require(text[3] <= first < end <= text[3] + text[5] and first % 4 == 0,
            "invalid BAIFAI text range")
    return image[first-base:end-base], {name: addr-first for name, addr in exports.items()}, first


def guest_digest(binary, proof):
    """build-total appends certificates after the original guest payload."""
    guest = proof["guest"]
    require(proof["success"] is True and proof["total_proven"] is True
            and guest["success"] is True and guest["cross_checked"] is True
            and guest["partial"] is False and proof["program_id"] == guest["program_id"]
            and len(proof["verification"]) == guest["nodes"]
            and all(v["certificate"]["status"] == "proven" for v in proof["verification"]),
            "missing guest build or strict totality evidence")
    size = guest["bf_bytes"]
    require(type(size) is int and 48 < size < len(binary)
            and binary[:12] == b"BAIFAI\0\x02\x06\0\0\0"
            and struct.unpack_from("<I", binary, 12)[0] == len(binary) - 48
            and hashlib.sha256(binary[48:]).digest() == binary[16:48], "bad total module header")
    payload = binary[48:size]
    header = binary[:8] + struct.pack("<II", 0, len(payload)) + hashlib.sha256(payload).digest()
    recovered = digest(header + payload)
    require(recovered == guest["sha256"], "guest output digest mismatch")
    return recovered


def verify_build(directory, host, compiler):
    """Re-inspect the checked guest binary. Never accept a sidecar IR as evidence."""
    bf = directory / "kernel.bf"
    data = bf.read_bytes()
    proof = json.loads((directory / "proof.json").read_text())
    raw_digest = guest_digest(data, proof)
    require(digest(compiler.read_bytes()) == proof["guest"]["compiler_sha256"],
            "guest compiler digest mismatch")
    checked = json.loads(subprocess.check_output(
        [host, "check", bf, "--strict-total", "--no-cache", "--json"]))
    require(checked["success"] is True and checked["program_id"] == proof["program_id"]
            and checked["nodes"] == proof["guest"]["nodes"], "guest program identity mismatch")
    module = json.loads(subprocess.check_output([host, "inspect", bf, "--source", "--no-cache"]))
    require(data == bf.read_bytes(), "guest binary changed during validation")
    image = (directory / "kernel8.img").read_bytes()
    elf = (directory / "kernel.elf").read_bytes()
    code, offsets, first = linked_text(elf, image)
    result = validate(module, code, offsets)
    result.update(text_address=first, image_sha256=digest(image), elf_sha256=digest(elf),
                  program_id=checked["program_id"], guest_sha256=raw_digest,
                  compiler_sha256=proof["guest"]["compiler_sha256"], total_module_sha256=digest(data))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Pi image build directory")
    parser.add_argument("--host", type=Path,
                        default=next((p for p in (Path("target/cli/baifai"),) if p.exists()), Path("target/release/baifai")))
    parser.add_argument("--compiler", type=Path, default=Path("target/baifai/rebuilt.bf"))
    args = parser.parse_args()
    try:
        print(json.dumps(verify_build(args.directory, args.host, args.compiler), indent=2))
    except (ValueError, OSError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"native verification failed: {exc}")
