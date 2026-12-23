"""Enforce the Pi boot image boundary in the build and just before packaging."""
import hashlib
import struct

# Every BAIFAI function is native and separately checked by native/validate.py.
# Changes to the target surface require an explicit review of this list.
FUNCTIONS = frozenset("""
    accept ack action cas checksum demo direct emit frame grant initial journal
    latest packet pages pending pick prepare readpair receive recover reference
    release_slot replace step transmit trial txn upgrade valid worker
""".split())
BASE = 0x80000


def check_image(elf, image, translation):
    def require(condition, reason):
        if not condition:
            raise ValueError("Pi native image: " + reason)

    def digest(data):
        return hashlib.sha256(data).hexdigest()

    require(translation["verified"] and translation["functions"].keys() == FUNCTIONS
            and translation["exports"].keys() == FUNCTIONS, "unreviewed target functions")
    require(len(elf) >= 64, "short ELF")
    header = struct.unpack_from("<16sHHIQQQIHHHHHH", elf)
    require(header[0][:7] == b"\x7fELF\x02\x01\x01" and header[1:5] == (2, 183, 1, BASE),
            "wrong AArch64 entry")
    ph, stride, count = header[5], header[9], header[10]
    require(stride == 56 and count == 3 and ph + stride * count <= len(elf), "unexpected headers")
    # The Pi loads the raw file. Match every byte back to one of two segments.
    boot = translation["text_address"] - BASE
    size = translation["words"] * 4
    end = boot + size
    require(0 < boot < 4096 and size > 0 and len(image) == end + size, "extra payload or bad size")
    for i, (kind, flags, addr, length) in enumerate((
            (1, 5, BASE, end), (1, 4, BASE + end, size), (0x6474e551, 6, 0, 0))):
        k, f, pos, vaddr, paddr, n, mem, _ = struct.unpack_from("<IIQQQQQQ", elf, ph + i * stride)
        require((k, f, vaddr, paddr, n, mem) == (kind, flags, addr, addr, length, length),
                "expected only native text, read-only assembler records and GNU stack")
        if length:
            require(elf[pos:pos+n] == image[addr-BASE:addr-BASE+n], "ELF payload mismatch")
    require(digest(image[boot:end]) == translation["text_sha256"]
            and digest(elf) == translation["elf_sha256"] and digest(image) == translation["image_sha256"],
            "stale translation report")
    return dict(target="bare-metal AArch64", boot_bytes=boot, native_bytes=size,
                assembler_data_bytes=size, native_functions=len(FUNCTIONS),
                boot_sha256=digest(image[:boot]), image_sha256=digest(image))
