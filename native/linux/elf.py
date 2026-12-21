"""Validate unstripped Linux static PIEs emitted by the freestanding linker.

Only ELF metadata participates in these checks. Public documentation may
legitimately contain any symbol name. Build provenance is a separate check.
"""
from collections import namedtuple
from pathlib import Path
import re
import struct

Segment = namedtuple("Segment", "kind flags off addr phys size mem align")
Section = namedtuple("Section", "name kind flags addr off size link info align stride")
LOAD, DYNAMIC, GNU_STACK = 1, 2, 0x6474E551
SYMTAB, STRTAB, NOBITS, DYNSYM = 2, 3, 8, 11
FLAGS_1, PIE = 0x6FFFFFFB, 0x08000000
RUNTIME = re.compile(rb"^(?:runtime[./]|internal/(?:abi|runtime)[./]|go[.:]|_cgo_|_rt0_|"
                     rb"main\.|type:|_*rust(?:c)?[._]|__(?:rg|rdl)_|_R[A-Z]|_ZN.*17h[0-9a-f]{16}E)")


def verify(path: Path, arch: str) -> None:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ValueError(f"cannot read ELF: {exc}") from exc

    def check(condition, why):
        if not condition:
            raise ValueError(f"invalid static PIE: {why}")

    def region(start, length):
        check(start + length <= len(data), "truncated file")
        return data[start:start+length]

    def table(fmt, start, count, stride):
        check(stride == struct.calcsize(fmt) and count, "table shape")
        return struct.iter_unpack(fmt, region(start, count * stride))

    header = struct.unpack("<16sHHIQQQIHHHHHH", region(0, 64))
    ident, kind, machine, version, entry, ph, sh, flags, size, ps, pn, ss, sn, names = header
    check(ident[:7] == b"\x7fELF\x02\x01\x01" and ident[7] in (0, 3)
          and version == 1 and size == 64 and kind == 3, "expected little-endian ELF64 ET_DYN")
    check(machine == {"x86_64": 62, "aarch64": 183}.get(arch) and not flags, "target")
    check(ph == 64 and pn <= 256 and sh >= ph + pn * ps and 0 < names < sn, "header tables")
    segments = [Segment(*row) for row in table("<IIQQQQQQ", ph, pn, ps)]
    sections = [Section(*row) for row in table("<IIQQQQIIQQ", sh, sn, ss)]
    check(not any(sections[0]), "null section")

    def unique(rows, key):
        found = [row for row in rows if row.kind == key]
        check(len(found) == 1, f"expected one table of type {key:#x}")
        return found[0]

    check(unique(segments, GNU_STACK).flags == 6, "expected RW non-executable stack")
    loads = []
    for p in segments:
        # No PT_INTERP, TLS or host-specific loaders.
        check(p.kind in (0, LOAD, DYNAMIC, 4, 6, 0x6474E550, GNU_STACK, 0x6474E552, 0x6474E553),
              "unsupported program header")
        check(p.off + p.size <= len(data) and p.addr + p.mem < 1 << 63, "segment range")
        check(p.flags & 3 != 3, "writable executable segment")
        if p.kind == LOAD:
            check(p.flags in (4, 5, 6) and p.mem >= p.size and p.mem, "load permissions or size")
            check(p.align >= 4096 and not p.align & (p.align-1)
                  and (p.addr-p.off) % p.align == 0, "load alignment")
            check(not loads or (loads[-1].addr + loads[-1].mem + 4095) // 4096 <= p.addr // 4096,
                  "overlapping load pages")
            loads.append(p)
    check(loads and loads[0].addr == loads[0].off == 0 and loads[0].size >= ph + pn * ps,
          "unmapped ELF or program header")
    check(any(p.flags == 5 and p.addr <= entry < p.addr + p.size for p in loads), "entry point")

    def string(strings, offset):
        check(strings.kind == STRTAB and offset < strings.size, "string table reference")
        pos = strings.off + offset
        end = data.find(b"\0", pos, strings.off + strings.size)
        check(end >= pos, "unterminated name")
        return data[pos:end]

    for s in sections:
        check(s.kind in (0, 1, SYMTAB, STRTAB, 5, 6, 7, NOBITS, DYNSYM, 0x6FFFFFF6),
              "relocation or unsupported section")
        check(s.kind == NOBITS or s.off + s.size <= len(data), "section range")
        name = string(sections[names], s.name)
        check(not name.startswith((b".go.", b".gopclntab", b".gosymtab", b".note.go",
                                   b".rust", b".plt", b".rela", b".rel.")),
              "runtime or relocation section")
        check(s.flags & 5 != 5, "writable executable section")
        if s.flags & 2 and s.size:
            check(any(p.addr <= s.addr and s.addr+s.size <= p.addr+p.mem
                      and (not s.flags & 1 or p.flags & 2) and (not s.flags & 4 or p.flags & 1)
                      and (s.kind == NOBITS or (s.addr-p.addr == s.off-p.off
                                               and s.off+s.size <= p.off+p.size))
                      for p in loads), "unmapped or incompatible section")

    # This linker profile needs only hash/string/symbol metadata, DEBUG and
    # binding flags. Reject all dependency, interpreter and relocation tags.
    dyn = unique(segments, DYNAMIC)
    section = unique(sections, 6)
    check((dyn.off, dyn.size, dyn.addr) == (section.off, section.size, section.addr)
          and section.flags & 2 and dyn.size % 16 == 0, "dynamic table layout")
    tags = {}
    for tag, value in table("<QQ", dyn.off, dyn.size // 16, section.stride):
        check(tag in (0, 4, 5, 6, 10, 11, 21, 24, 30, 0x6FFFFEF5, FLAGS_1)
              and tag not in tags and 0 not in tags, "unexpected dynamic tag")
        tags[tag] = value
    check(tags.get(0) == 0 and tags.get(21, 0) == 0 and tags.get(FLAGS_1) in (PIE, PIE | 1)
          and tags.get(30, 0) in (0, 8), "missing PIE or unsupported flags")

    for kind in (SYMTAB, DYNSYM):
        sym = unique(sections, kind)
        check(sym.size % 24 == 0 and sym.link < sn, "symbol table layout")
        names_table = sections[sym.link]
        if kind == DYNSYM:
            check(sym.size == 24 and tags.get(6) == sym.addr and tags.get(11) == 24
                  and tags.get(5) == names_table.addr and tags.get(10) == names_table.size,
                  "unexpected dynamic symbols")
        else:
            check(sym.size > 24, "missing static symbols")
        rows = table("<IBBHQQ", sym.off, sym.size // 24, sym.stride)
        check(not any(next(rows)), "null symbol")
        for offset, info, _, index, _, _ in rows:
            check(0 < index < sn or index == 0xFFF1, "unresolved symbol")
            check(info & 15 != 10 and not RUNTIME.match(string(names_table, offset)),
                  "indirect function or foreign runtime symbol")
