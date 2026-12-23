#!/usr/bin/env python3
from __future__ import annotations

"""Zero-Rust static ELF64 AArch64 linker and raw binary extractor for BAIFAI bare-metal targets.

Uses system `ld.lld` + `llvm-objcopy` when present on PATH (zero `rustc` / `rustup` calls),
and includes a complete deterministic pure-Python ELF64 AArch64 static linker + raw image
extractor for platforms (such as stock macOS Command Line Tools) where `clang` is installed
without standalone `ld.lld` / `llvm-objcopy`.
"""
import argparse
from pathlib import Path
import shutil
import struct
import subprocess
import sys

EM_AARCH64 = 183
ET_REL = 1
ET_EXEC = 2
SHT_NULL = 0
SHT_PROGBITS = 1
SHT_SYMTAB = 2
SHT_STRTAB = 3
SHT_RELA = 4
SHT_NOBITS = 8
SHF_WRITE = 0x1
SHF_ALLOC = 0x2
SHF_EXECINSTR = 0x4
PT_LOAD = 1
PT_GNU_STACK = 0x6474E551
PF_X = 1
PF_W = 2
PF_R = 4

R_AARCH64_NONE = 0
R_AARCH64_ABS64 = 257
R_AARCH64_ABS32 = 258
R_AARCH64_PREL32 = 261
R_AARCH64_LD_PREL_LO19 = 273
R_AARCH64_ADR_PREL_LO21 = 274
R_AARCH64_ADR_PREL_PG_HI21 = 275
R_AARCH64_ADD_ABS_LO12_NC = 277
R_AARCH64_LDST8_ABS_LO12_NC = 278
R_AARCH64_TSTBR14 = 279
R_AARCH64_CONDBR19 = 280
R_AARCH64_JUMP26 = 282
R_AARCH64_CALL26 = 283
R_AARCH64_LDST16_ABS_LO12_NC = 284
R_AARCH64_LDST32_ABS_LO12_NC = 285
R_AARCH64_LDST64_ABS_LO12_NC = 286
R_AARCH64_LDST128_ABS_LO12_NC = 299


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise ValueError(f"elf_link: {msg}")


def align_up(v: int, a: int) -> int:
    if a <= 1:
        return v
    return (v + a - 1) & ~(a - 1)


def find_system_llvm() -> tuple[str | None, str | None]:
    extra = ["/opt/homebrew/opt/lld/bin", "/opt/homebrew/opt/llvm/bin", "/usr/local/opt/llvm/bin"]
    search_path = ":".join([os.environ.get("PATH", ""), *extra]) if "os" in globals() else None
    import os as _os
    sp = ":".join([_os.environ.get("PATH", ""), *extra])
    lld = shutil.which("ld.lld", path=sp)
    objcopy = shutil.which("llvm-objcopy", path=sp)
    return lld, objcopy


def cstr(blob: bytes, off: int) -> str:
    end = blob.find(b"\x00", off)
    require(end >= off, "unterminated ELF string")
    return blob[off:end].decode("ascii")


class ObjFile:
    def __init__(self, path: Path):
        self.path = path
        raw = path.read_bytes()
        require(len(raw) >= 64, f"{path}: truncated ELF64 object")
        hdr = struct.unpack_from("<16sHHIQQQIHHHHHH", raw, 0)
        require(
            hdr[0][:7] == b"\x7fELF\x02\x01\x01" and hdr[1] == ET_REL and hdr[2] == EM_AARCH64,
            f"{path}: expected little-endian AArch64 ET_REL ELF64",
        )
        shoff, shnum, shstrndx = hdr[6], hdr[12], hdr[13]
        shs = [struct.unpack_from("<IIQQQQIIQQ", raw, shoff + i * 64) for i in range(shnum)]
        shstr = raw[shs[shstrndx][4] : shs[shstrndx][4] + shs[shstrndx][5]]
        self.sections = []
        for idx, sh in enumerate(shs):
            name = cstr(shstr, sh[0])
            kind, flags, _, off, size, link, info, addralign, entsize = sh[1:]
            data = b"\x00" * size if kind == SHT_NOBITS else raw[off : off + size]
            self.sections.append(
                {
                    "idx": idx,
                    "name": name,
                    "type": kind,
                    "flags": flags,
                    "data": data,
                    "link": link,
                    "info": info,
                    "align": max(int(addralign), 1),
                    "entsize": entsize,
                }
            )
        self.symbols = []
        for sec in self.sections:
            if sec["type"] == SHT_SYMTAB:
                strtab = self.sections[sec["link"]]["data"]
                for st_name, st_info, st_other, st_shndx, st_value, st_size in struct.iter_unpack(
                    "<IBBHQQ", sec["data"]
                ):
                    self.symbols.append(
                        {
                            "name": cstr(strtab, st_name) if st_name else "",
                            "info": st_info,
                            "bind": st_info >> 4,
                            "type": st_info & 0xF,
                            "other": st_other,
                            "shndx": st_shndx,
                            "value": st_value,
                            "size": st_size,
                        }
                    )
                break
        self.relas = []
        for sec in self.sections:
            if sec["type"] == SHT_RELA:
                target_idx = sec["info"]
                entries = list(struct.iter_unpack("<QQq", sec["data"]))
                self.relas.append((target_idx, entries))


def patch_reloc(buf: bytearray, off: int, rtype: int, s: int, a: int, p: int) -> None:
    target = s + a
    if rtype == R_AARCH64_NONE:
        return
    if rtype == R_AARCH64_ABS64:
        struct.pack_into("<Q", buf, off, target & ((1 << 64) - 1))
        return
    if rtype == R_AARCH64_ABS32:
        require(-(1 << 31) <= target < (1 << 32), "R_AARCH64_ABS32 overflow")
        struct.pack_into("<I", buf, off, target & 0xFFFFFFFF)
        return
    if rtype == R_AARCH64_PREL32:
        d = target - p
        require(-(1 << 31) <= d < (1 << 31), "R_AARCH64_PREL32 overflow")
        struct.pack_into("<i", buf, off, d)
        return
    insn = struct.unpack_from("<I", buf, off)[0]
    if rtype in (R_AARCH64_JUMP26, R_AARCH64_CALL26):
        d = target - p
        require(d % 4 == 0 and -(1 << 27) <= d < (1 << 27), "JUMP26/CALL26 range error")
        imm26 = (d >> 2) & 0x3FFFFFF
        insn = (insn & 0xFC000000) | imm26
    elif rtype == R_AARCH64_CONDBR19 or rtype == R_AARCH64_LD_PREL_LO19:
        d = target - p
        require(d % 4 == 0 and -(1 << 20) <= d < (1 << 20), "PREL19 range error")
        imm19 = (d >> 2) & 0x7FFFF
        insn = (insn & ~(0x7FFFF << 5)) | (imm19 << 5)
    elif rtype == R_AARCH64_TSTBR14:
        d = target - p
        require(d % 4 == 0 and -(1 << 15) <= d < (1 << 15), "TSTBR14 range error")
        imm14 = (d >> 2) & 0x3FFF
        insn = (insn & ~(0x3FFF << 5)) | (imm14 << 5)
    elif rtype == R_AARCH64_ADR_PREL_LO21:
        d = target - p
        require(-(1 << 20) <= d < (1 << 20), "ADR_PREL_LO21 range error")
        immlo = d & 0x3
        immhi = (d >> 2) & 0x7FFFF
        insn = (insn & ~((0x3 << 29) | (0x7FFFF << 5))) | (immlo << 29) | (immhi << 5)
    elif rtype == R_AARCH64_ADR_PREL_PG_HI21:
        d = ((target & ~0xFFF) - (p & ~0xFFF)) >> 12
        require(-(1 << 20) <= d < (1 << 20), "ADR_PREL_PG_HI21 range error")
        immlo = d & 0x3
        immhi = (d >> 2) & 0x7FFFF
        insn = (insn & ~((0x3 << 29) | (0x7FFFF << 5))) | (immlo << 29) | (immhi << 5)
    elif rtype == R_AARCH64_ADD_ABS_LO12_NC:
        imm12 = target & 0xFFF
        insn = (insn & ~(0xFFF << 10)) | (imm12 << 10)
    elif rtype in (
        R_AARCH64_LDST8_ABS_LO12_NC,
        R_AARCH64_LDST16_ABS_LO12_NC,
        R_AARCH64_LDST32_ABS_LO12_NC,
        R_AARCH64_LDST64_ABS_LO12_NC,
        R_AARCH64_LDST128_ABS_LO12_NC,
    ):
        shift = {
            R_AARCH64_LDST8_ABS_LO12_NC: 0,
            R_AARCH64_LDST16_ABS_LO12_NC: 1,
            R_AARCH64_LDST32_ABS_LO12_NC: 2,
            R_AARCH64_LDST64_ABS_LO12_NC: 3,
            R_AARCH64_LDST128_ABS_LO12_NC: 4,
        }[rtype]
        imm12 = (target >> shift) & 0xFFF
        insn = (insn & ~(0xFFF << 10)) | (imm12 << 10)
    else:
        raise ValueError(f"elf_link: unsupported AArch64 relocation type {rtype}")
    struct.pack_into("<I", buf, off, insn)


def detect_profile(script_path: Path) -> str:
    txt = script_path.read_text(encoding="utf-8")
    if "0x1000" in txt and ".rodata.site" in txt:
        return "os-aws"
    if "journal_ram = 0x180000" in txt:
        return "os-pi3"
    if "ENTRY(kernel_begin)" in txt:
        return "library"
    if "KEEP(*(.text.boot))" in txt:
        return "exp-pi3"
    raise ValueError(f"elf_link: unrecognized linker script {script_path}")


def link_pure_python(
    script_path: Path,
    obj_paths: list[Path],
    elf_out: Path,
    bin_out: Path | None,
    map_out: Path | None,
) -> None:
    profile = detect_profile(script_path)
    objs = [ObjFile(p) for p in obj_paths]

    base = 0x1000 if profile == "os-aws" else 0x80000
    text_align = 16 if profile == "os-aws" else 4
    rodata_align = 16 if profile == "os-aws" else 4

    if profile == "os-pi3":
        text_rules = [(".text.boot", 4), (".text.kernel", 4)]
        rodata_rules = [(".rodata.ops", 4)]
        discard_prefixes = (".comment", ".note", ".eh_frame")
    elif profile == "exp-pi3":
        text_rules = [(".text.boot", 4), (".text", 4), (".text.", 4)]
        rodata_rules = [(".rodata", 4), (".rodata.", 4)]
        discard_prefixes = (".comment", ".note", ".eh_frame")
    elif profile == "library":
        text_rules = [(".text.kernel", 4)]
        rodata_rules = []
        discard_prefixes = (".rodata.ops", ".comment", ".note", ".eh_frame")
    else:  # os-aws
        text_rules = [(".text.boot", 16), (".text.kernel", 16)]
        rodata_rules = [(".rodata.ops", 16), (".rodata.boot", 16), (".rodata.site", 16)]
        discard_prefixes = (".comment", ".note", ".eh_frame")

    def matches_rule(sec_name: str, pat: str) -> bool:
        return sec_name.startswith(pat) if pat.endswith(".") else sec_name == pat

    placed: dict[tuple[int, int], tuple[str, int, int]] = {}  # (obj_i, sec_i) -> (out_sec, vma, off_in_out)
    claimed: set[tuple[int, int]] = set()

    cur_vma = base
    text_vma = cur_vma
    text_buf = bytearray()
    boot_end_vma = None

    for pat, rule_align in text_rules:
        for oi, obj in enumerate(objs):
            for sec in obj.sections:
                key = (oi, sec["idx"])
                if key in claimed or not (sec["flags"] & SHF_ALLOC) or len(sec["data"]) == 0:
                    continue
                if matches_rule(sec["name"], pat):
                    a = max(sec["align"], rule_align)
                    aligned = align_up(text_vma + len(text_buf), a)
                    pad = aligned - (text_vma + len(text_buf))
                    if pad:
                        text_buf.extend(b"\x00" * pad)
                    off = len(text_buf)
                    text_buf.extend(sec["data"])
                    placed[key] = (".text", text_vma + off, off)
                    claimed.add(key)
        if profile == "os-pi3" and pat == ".text.boot":
            boot_end_vma = text_vma + len(text_buf)

    cur_vma = text_vma + len(text_buf)
    if profile == "os-aws":
        cur_vma = align_up(cur_vma, 4096)
    rodata_vma = align_up(cur_vma, rodata_align)
    rodata_buf = bytearray()

    for pat, rule_align in rodata_rules:
        for oi, obj in enumerate(objs):
            for sec in obj.sections:
                key = (oi, sec["idx"])
                if key in claimed or not (sec["flags"] & SHF_ALLOC) or len(sec["data"]) == 0:
                    continue
                if matches_rule(sec["name"], pat):
                    a = max(sec["align"], rule_align)
                    aligned = align_up(rodata_vma + len(rodata_buf), a)
                    pad = aligned - (rodata_vma + len(rodata_buf))
                    if pad:
                        rodata_buf.extend(b"\x00" * pad)
                    off = len(rodata_buf)
                    rodata_buf.extend(sec["data"])
                    placed[key] = (".rodata", rodata_vma + off, off)
                    claimed.add(key)

    for oi, obj in enumerate(objs):
        for sec in obj.sections:
            key = (oi, sec["idx"])
            if key in claimed or not (sec["flags"] & SHF_ALLOC) or len(sec["data"]) == 0:
                continue
            if any(sec["name"].startswith(dp) for dp in discard_prefixes):
                continue
            raise ValueError(f"elf_link: unexpected allocated section {sec['name']} in {obj.path}")

    out_sec_idx = {".text": 1}
    if len(rodata_buf) > 0:
        out_sec_idx[".rodata"] = 2

    global_syms: dict[str, tuple[int, int, int, int]] = {}  # name -> (vma, out_shndx, info, size)
    local_syms: list[tuple[str, int, int, int, int]] = []

    for oi, obj in enumerate(objs):
        for sym in obj.symbols[1:]:
            if sym["type"] == 3 or sym["shndx"] == 0:  # STT_SECTION or SHN_UNDEF
                continue
            if sym["shndx"] == 0xFFF1:  # SHN_ABS
                vma = sym["value"]
                osh = 0xFFF1
            else:
                key = (oi, sym["shndx"])
                if key not in placed:
                    continue
                osec, sec_vma, _ = placed[key]
                vma = sec_vma + sym["value"]
                osh = out_sec_idx[osec]
            if sym["bind"] == 0:
                if sym["name"]:
                    local_syms.append((sym["name"], vma, osh, sym["info"], sym["size"]))
            else:
                require(sym["name"] not in global_syms, f"duplicate global symbol {sym['name']}")
                global_syms[sym["name"]] = (vma, osh, sym["info"], sym["size"])

    # Linker-script defined symbols & assertions
    if profile == "os-pi3":
        require("_start" in global_syms and global_syms["_start"][0] == 0x80000, "bad _start")
        kb = global_syms["kernel_begin"][0]
        ke = global_syms["kernel_end"][0]
        ob = global_syms["ops_begin"][0]
        oe = global_syms["ops_end"][0]
        require(boot_end_vma == kb, "boot_end != kernel_begin")
        require(ke == ob and oe == rodata_vma + len(rodata_buf), "unexpected kernel payload")
        require(rodata_vma + len(rodata_buf) <= 0x100000, "image overlaps scratch space")
        ksize = ke - kb
        require(ksize == oe - ob and 0 < ksize <= 0x40000, "invalid kernel_size")
        global_syms["boot_end"] = (boot_end_vma, 1, 0x10, 0)
        global_syms["kernel_size"] = (ksize, 0xFFF1, 0x10, 0)
        global_syms["stage1"] = (0x100000, 0xFFF1, 0x10, 0)
        global_syms["stage2"] = (0x140000, 0xFFF1, 0x10, 0)
        global_syms["journal_ram"] = (0x180000, 0xFFF1, 0x10, 0)
    elif profile == "exp-pi3":
        require("_start" in global_syms and global_syms["_start"][0] == 0x80000, "firmware entry must be first")
    elif profile == "library":
        kb = global_syms["kernel_begin"][0]
        ke = global_syms["kernel_end"][0]
        require(kb == text_vma and ke == text_vma + len(text_buf), "unexpected library text bounds")

    # Apply relocations
    for oi, obj in enumerate(objs):
        for target_sec_idx, entries in obj.relas:
            tkey = (oi, target_sec_idx)
            if tkey not in placed:
                continue
            osec, tsec_vma, tsec_off = placed[tkey]
            buf = text_buf if osec == ".text" else rodata_buf
            for r_off, r_info, r_addend in entries:
                sym_idx = r_info >> 32
                rtype = r_info & 0xFFFFFFFF
                sym = obj.symbols[sym_idx]
                if sym["type"] == 3:  # STT_SECTION
                    s_vma = placed[(oi, sym["shndx"])][1]
                elif sym["shndx"] != 0:
                    if sym["shndx"] == 0xFFF1:
                        s_vma = sym["value"]
                    else:
                        s_vma = placed[(oi, sym["shndx"])][1] + sym["value"]
                else:
                    require(sym["name"] in global_syms, f"undefined symbol {sym['name']}")
                    s_vma = global_syms[sym["name"]][0]
                p_vma = tsec_vma + r_off
                patch_reloc(buf, tsec_off + r_off, rtype, s_vma, r_addend, p_vma)

    entry_name = "kernel_begin" if profile == "library" else "_start"
    entry_vma = global_syms[entry_name][0]

    # Build ELF64 ET_EXEC with PHDRs, .text, optional .rodata, .symtab, .strtab, .shstrtab
    has_ro = len(rodata_buf) > 0
    phdrs = []
    # File layout: 64B ehdr + N*56B phdrs, aligned to 4096 for .text
    text_foff = 4096
    ro_foff = align_up(text_foff + len(text_buf), 4096) if has_ro else text_foff + len(text_buf)

    phdrs.append((PT_LOAD, PF_R | PF_X, text_foff, text_vma, text_vma, len(text_buf), len(text_buf), 4096))
    if has_ro:
        phdrs.append((PT_LOAD, PF_R, ro_foff, rodata_vma, rodata_vma, len(rodata_buf), len(rodata_buf), 4096))
    # State that no stack may execute. The Pi image check requires it.
    phdrs.append((PT_GNU_STACK, PF_R | PF_W, 0, 0, 0, 0, 0, 0))

    strtab = bytearray(b"\x00")
    symtab = bytearray(b"\x00" * 24)

    def add_str(blob: bytearray, s: str) -> int:
        pos = len(blob)
        blob.extend(s.encode("ascii") + b"\x00")
        return pos

    for name, vma, osh, info, size in local_syms:
        soff = add_str(strtab, name)
        symtab.extend(struct.pack("<IBBHQQ", soff, info, 0, osh, vma, size))
    first_global_idx = len(symtab) // 24
    for name in sorted(global_syms):
        vma, osh, info, size = global_syms[name]
        soff = add_str(strtab, name)
        symtab.extend(struct.pack("<IBBHQQ", soff, info, 0, osh, vma, size))

    shstrtab = bytearray(b"\x00")
    n_text = add_str(shstrtab, ".text")
    n_ro = add_str(shstrtab, ".rodata") if has_ro else 0
    n_sym = add_str(shstrtab, ".symtab")
    n_str = add_str(shstrtab, ".strtab")
    n_shstr = add_str(shstrtab, ".shstrtab")

    blob = bytearray(b"\x00" * text_foff)
    blob.extend(text_buf)
    if has_ro:
        if len(blob) < ro_foff:
            blob.extend(b"\x00" * (ro_foff - len(blob)))
        blob.extend(rodata_buf)

    sym_foff = align_up(len(blob), 8)
    blob.extend(b"\x00" * (sym_foff - len(blob)))
    blob.extend(symtab)

    str_foff = len(blob)
    blob.extend(strtab)

    shstr_foff = len(blob)
    blob.extend(shstrtab)

    sh_foff = align_up(len(blob), 8)
    blob.extend(b"\x00" * (sh_foff - len(blob)))

    shdrs = []
    shdrs.append((0, SHT_NULL, 0, 0, 0, 0, 0, 0, 0, 0))
    shdrs.append((n_text, SHT_PROGBITS, SHF_ALLOC | SHF_EXECINSTR, text_vma, text_foff, len(text_buf), 0, 0, text_align, 0))
    if has_ro:
        shdrs.append((n_ro, SHT_PROGBITS, SHF_ALLOC, rodata_vma, ro_foff, len(rodata_buf), 0, 0, rodata_align, 0))
    strtab_shndx = 4 if has_ro else 3
    shstr_shndx = strtab_shndx + 1
    shdrs.append((n_sym, SHT_SYMTAB, 0, 0, sym_foff, len(symtab), strtab_shndx, first_global_idx, 8, 24))
    shdrs.append((n_str, SHT_STRTAB, 0, 0, str_foff, len(strtab), 0, 0, 1, 0))
    shdrs.append((n_shstr, SHT_STRTAB, 0, 0, shstr_foff, len(shstrtab), 0, 0, 1, 0))

    for sh in shdrs:
        blob.extend(struct.pack("<IIQQQQIIQQ", *sh))

    e_ident = b"\x7fELF\x02\x01\x01" + b"\x00" * 9
    ehdr = struct.pack(
        "<16sHHIQQQIHHHHHH",
        e_ident,
        ET_EXEC,
        EM_AARCH64,
        1,
        entry_vma,
        64,
        sh_foff,
        0,
        64,
        56,
        len(phdrs),
        64,
        len(shdrs),
        shstr_shndx,
    )
    blob[0:64] = ehdr
    for idx, ph in enumerate(phdrs):
        off = 64 + idx * 56
        blob[off : off + 56] = struct.pack("<IIQQQQQQ", *ph)

    elf_out.write_bytes(bytes(blob))

    if bin_out is not None:
        raw_img = bytearray(text_buf)
        if has_ro:
            gap = rodata_vma - (text_vma + len(text_buf))
            require(gap >= 0, "overlapping .text and .rodata")
            raw_img.extend(b"\x00" * gap)
            raw_img.extend(rodata_buf)
        bin_out.write_bytes(bytes(raw_img))

    if map_out is not None:
        lines = ["             VMA              LMA     Size Align Out     In      Symbol"]
        # The emulator checks also locate local labels, such as the banner in the boot shim.
        named = [(vma, name, size) for name, (vma, _, _, size) in global_syms.items()]
        named += [(vma, name, size) for name, vma, _, info, size in local_syms
                  if name and not name.startswith("$") and info & 15 <= 2]
        for vma, name, size in sorted(named):
            lines.append(f"{vma:16x} {vma:16x} {size:8x}     1 {name}")
        map_out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("-T", "--script", type=Path, required=True)
    ap.add_argument("-o", "--elf", type=Path, required=True)
    ap.add_argument("--binary", type=Path, default=None)
    ap.add_argument("--map", type=Path, default=None)
    ap.add_argument("--pure", action="store_true", help="Force built-in Python ELF64 linker")
    ap.add_argument("objects", nargs="+", type=Path)
    args = ap.parse_args()

    lld, objcopy = (None, None) if args.pure else find_system_llvm()
    if lld and (args.binary is None or objcopy):
        cmd = [lld, "-flavor", "gnu", "-T", str(args.script)]
        if args.map is not None:
            cmd.append(f"-Map={args.map}")
        cmd.extend(str(p) for p in args.objects)
        cmd.extend(["-o", str(args.elf)])
        subprocess.run(cmd, check=True)
        if args.binary is not None:
            subprocess.run([objcopy, "-O", "binary", str(args.elf), str(args.binary)], check=True)
        return

    link_pure_python(args.script, args.objects, args.elf, args.binary, args.map)


if __name__ == "__main__":
    main()
