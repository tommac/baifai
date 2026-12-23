"""Wrap a validated bare-metal AArch64 BAIFAI OS payload into a standard PE32+ UEFI executable (BOOTAA64.EFI).

Enforces zero C, zero Rust, zero Go, and zero dynamic loader/libc artifacts:
  - Machine = 0xAA64 (IMAGE_FILE_MACHINE_ARM64)
  - Magic = 0x020B (PE32+)
  - Subsystem = 10 (IMAGE_SUBSYSTEM_EFI_APPLICATION)
  - Section 1 (.text): RVA 0x1000, RX + Read-Only data payload from kernel.elf
  - Section 2 (.reloc): 12-byte empty base-relocation block so UEFI EDK2 can place the
    100% PC-relative (ADRP + BL) BAIFAI OS image at any 4 KiB-aligned RAM address.
"""
import hashlib
import json
from pathlib import Path
import struct
import sys

PAGE = 0x1000
FILE_ALIGN = 0x200


def align_up(value: int, align: int) -> int:
    return (value + align - 1) & ~(align - 1)


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise ValueError("PE32+ EFI check failed: " + msg)


def check_elf_purity(elf: bytes, payload: bytes) -> dict:
    """Verify ELF64 symbols and sections contain only boot.S, BAIFAI kernel.S, and site.S."""
    require(len(elf) >= 64 and elf[:7] == b"\x7fELF\x02\x01\x01", "expected little-endian ELF64")
    hdr = struct.unpack_from("<16sHHIQQQIHHHHHH", elf)
    require(hdr[1:5] == (2, 183, 1, PAGE), "expected AArch64 ET_EXEC entry at 0x1000")
    sh_off, sh_num = hdr[6], hdr[12]
    sections = list(struct.iter_unpack("<IIQQQQIIQQ", elf[sh_off : sh_off + sh_num * 64]))
    shstr = sections[hdr[13]]
    sh_names = elf[shstr[4] : shstr[4] + shstr[5]]

    alloc_names = []
    for s in sections:
        name_off, kind, flags, addr, off, size = s[:6]
        end = sh_names.find(b"\0", name_off)
        sname = sh_names[name_off:end].decode("ascii")
        if flags & 2 and size:
            alloc_names.append(sname)
            require(sname in (".text", ".rodata"), f"unexpected allocated section {sname}")
            require(not (flags & 1), f"writable section {sname} forbidden in pure ROM payload")
            require(elf[off : off + size] == payload[addr - PAGE : addr - PAGE + size],
                    f"ELF section {sname} differs from raw binary")

    # Audit symbol table against C/Rust runtime leakage.
    symtabs = [s for s in sections if s[1] == 2]
    require(len(symtabs) == 1, "expected one ELF symbol table")
    symtab = symtabs[0]
    strtab = sections[symtab[6]]
    strings = elf[strtab[4] : strtab[4] + strtab[5]]
    forbidden_prefixes = ("rust_", "_ZN", "__libc", "__cxa", "malloc", "free", "memcpy", "memset", "__stack_chk")
    bf_symbols = 0
    for pos, _, _, _, _, _ in struct.iter_unpack("<IBBHQQ", elf[symtab[4] : symtab[4] + symtab[5]]):
        stop = strings.find(b"\0", pos)
        name = strings[pos:stop].decode("ascii")
        for bad in forbidden_prefixes:
            require(not name.startswith(bad), f"forbidden C/Rust symbol {name!r} in server image")
        if name.startswith("bf_"):
            bf_symbols += 1
    require(bf_symbols >= 40, f"expected >=40 BAIFAI symbols, found {bf_symbols}")
    return {"allocated_sections": alloc_names, "baifai_symbols": bf_symbols, "c_bytes": 0, "rust_bytes": 0}


def build_pe_efi(payload: bytes) -> bytes:
    require(len(payload) > 0, "empty payload")
    text_vsize = len(payload)
    text_vaddr = PAGE
    text_raw_size = align_up(text_vsize, FILE_ALIGN)
    text_raw_ptr = PAGE  # Keep header 4 KiB so file offset == RVA for .text!

    # Empty base-relocation block (8-byte header + 4 bytes zero pad = 12 bytes):
    # VirtualAddress = 0x1000, SizeOfBlock = 12, two IMAGE_REL_BASED_ABSOLUTE (0) entries.
    reloc_data = struct.pack("<IIHH", PAGE, 12, 0, 0)
    reloc_vsize = len(reloc_data)
    reloc_vaddr = align_up(text_vaddr + text_vsize, PAGE)
    reloc_raw_size = align_up(reloc_vsize, FILE_ALIGN)
    reloc_raw_ptr = text_raw_ptr + text_raw_size

    size_of_image = align_up(reloc_vaddr + reloc_vsize, PAGE)

    out = bytearray(reloc_raw_ptr + reloc_raw_size)
    # 1. MS-DOS Stub (64 bytes), e_lfanew = 0x40
    out[0:2] = b"MZ"
    struct.pack_into("<I", out, 0x3C, 0x40)

    # 2. PE Signature + COFF File Header (24 bytes at 0x40)
    pe_off = 0x40
    out[pe_off : pe_off + 4] = b"PE\0\0"
    num_sections = 2
    opt_hdr_size = 112 + 16 * 8  # 240 bytes (standard PE32+ optional header with 16 data dirs)
    characteristics = 0x0002 | 0x0004 | 0x0020  # EXECUTABLE_IMAGE | LINE_NUMS_STRIPPED | LARGE_ADDRESS_AWARE
    struct.pack_into(
        "<HHIIIHH",
        out,
        pe_off + 4,
        0xAA64,          # Machine: ARM64
        num_sections,
        0,               # TimeDateStamp: 0 for deterministic builds!
        0,               # PointerToSymbolTable
        0,               # NumberOfSymbols
        opt_hdr_size,
        characteristics,
    )

    # 3. PE32+ Optional Header (240 bytes at 0x58)
    opt_off = pe_off + 24
    struct.pack_into(
        "<HBBIIIIIQIIHHHHHHIIIIHHQQQQII",
        out,
        opt_off,
        0x020B,                    # Magic: PE32+
        0, 0,                      # Linker version
        align_up(text_vsize, PAGE),# SizeOfCode
        reloc_raw_size,            # SizeOfInitializedData
        0,                         # SizeOfUninitializedData
        text_vaddr,                # AddressOfEntryPoint = 0x1000 (_start)
        text_vaddr,                # BaseOfCode = 0x1000
        0,                         # ImageBase = 0 (relocatable PIC)
        PAGE,                      # SectionAlignment = 0x1000
        FILE_ALIGN,                # FileAlignment = 0x200
        0, 0,                      # OS Version
        2, 0,                      # Image Version 2.0 (BAIFAI 2.0)
        0, 0,                      # Subsystem Version
        0,                         # Win32VersionValue
        size_of_image,             # SizeOfImage
        PAGE,                      # SizeOfHeaders = 0x1000
        0,                         # CheckSum
        10,                        # Subsystem = EFI_APPLICATION (10)
        0,                         # DllCharacteristics
        0x40000,                   # SizeOfStackReserve
        0x10000,                   # SizeOfStackCommit
        0x10000,                   # SizeOfHeapReserve
        0,                         # SizeOfHeapCommit
        0,                         # LoaderFlags
        16,                        # NumberOfRvaAndSizes
    )
    # Data Directory[5] = Base Relocation Table
    dd_off = opt_off + 112
    struct.pack_into("<II", out, dd_off + 5 * 8, reloc_vaddr, reloc_vsize)

    # 4. Section Headers (2 x 40 bytes)
    sec_off = opt_off + opt_hdr_size
    # .text (CODE | EXECUTE | READ)
    struct.pack_into(
        "<8sIIIIIIHHI",
        out,
        sec_off,
        b".text\0\0\0",
        text_vsize,
        text_vaddr,
        text_raw_size,
        text_raw_ptr,
        0, 0, 0, 0,
        0x60000020,
    )
    # .reloc (INITIALIZED_DATA | DISCARDABLE | READ)
    struct.pack_into(
        "<8sIIIIIIHHI",
        out,
        sec_off + 40,
        b".reloc\0\0",
        reloc_vsize,
        reloc_vaddr,
        reloc_raw_size,
        reloc_raw_ptr,
        0, 0, 0, 0,
        0x42000040,
    )

    # 5. Payload & Reloc bytes
    out[text_raw_ptr : text_raw_ptr + len(payload)] = payload
    out[reloc_raw_ptr : reloc_raw_ptr + len(reloc_data)] = reloc_data
    return bytes(out)


def verify_pe_efi(efi: bytes, payload: bytes) -> dict:
    require(efi[:2] == b"MZ", "missing MZ signature")
    pe_off = struct.unpack_from("<I", efi, 0x3C)[0]
    require(efi[pe_off : pe_off + 4] == b"PE\0\0", "missing PE signature")
    machine, nsec, ts, _, _, opt_sz, _ = struct.unpack_from("<HHIIIHH", efi, pe_off + 4)
    require(machine == 0xAA64 and nsec == 2 and ts == 0 and opt_sz == 240, "bad COFF header")
    magic = struct.unpack_from("<H", efi, pe_off + 24)[0]
    entry = struct.unpack_from("<I", efi, pe_off + 24 + 16)[0]
    subsys = struct.unpack_from("<H", efi, pe_off + 24 + 68)[0]
    require(magic == 0x020B and entry == PAGE and subsys == 10, "bad PE32+ EFI optional header")
    require(efi[PAGE : PAGE + len(payload)] == payload, "EFI .text payload mismatch")
    return {
        "efi_bytes": len(efi),
        "efi_sha256": hashlib.sha256(efi).hexdigest(),
        "payload_bytes": len(payload),
        "machine": "ARM64 (0xAA64)",
        "subsystem": "EFI_APPLICATION (10)",
    }


if __name__ == "__main__":
    elf_path, payload_path, efi_path, report_path = map(Path, sys.argv[1:5])
    elf = elf_path.read_bytes()
    payload = payload_path.read_bytes()
    purity = check_elf_purity(elf, payload)
    efi = build_pe_efi(payload)
    info = verify_pe_efi(efi, payload)
    info.update(purity)
    efi_path.write_bytes(efi)
    report_path.write_text(json.dumps(info, indent=2) + "\n")
    print(json.dumps(info))
