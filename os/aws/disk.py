#!/usr/bin/env python3
"""Package validated BOOTAA64.EFI into a deterministic GPT + FAT32 ESP + BAIFAI Persistent Store raw disk image.

Zero external binary tools required to build (pure Python GPT + FAT32 generator),
and verified read-only with macOS `/sbin/fsck_msdos -n` (or `fsck.fat -n` on Linux).

Disk Geometry (100 MiB = 204,800 * 512-byte sectors; expands cleanly on any >= 1 GiB AWS EBS volume):
  LBA 0               : Protective MBR (type 0xEE)
  LBA 1 .. 33         : Primary GPT Header + 128 Partition Entries
  LBA 2048 .. 131071  : Partition 1 — EFI System Partition (FAT32, 129,024 sectors = 63 MiB, >127k clusters)
                        Contains `\EFI\BOOT\BOOTAA64.EFI` and `\LICENSE.TXT`
  LBA 131072.. 204766 : Partition 2 — BAIFAI Persistent Two-Bank Store (zeroed clean for factory boot)
                        Bank A = LBA 0x20000 (131,072), Bank B = LBA 0x30000 (196,608)
  LBA 204767.. 204799 : Backup GPT Partition Entries + Backup GPT Header
"""
from __future__ import annotations

import argparse
import binascii
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[2]
SECTOR = 512
TOTAL_SECTORS = 204800  # 100 MiB

ESP_START = 2048
ESP_SECTORS = 129024    # 63 MiB (LBA 2048 .. 131071)
STORE_START = 131072    # 0x20000
STORE_SECTORS = TOTAL_SECTORS - 34 - STORE_START  # up to LBA 204765

# Standard UEFI GUIDs (mixed-endian bytes_le per UEFI GPT specification)
GUID_ESP_TYPE = uuid.UUID("c12a7328-f81f-11d2-ba4b-00a0c93ec93b").bytes_le
GUID_BAIFAI_STORE_TYPE = uuid.UUID("0fc63daf-8483-4772-8e79-3d69d8477de4").bytes_le


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise ValueError("GPT/ESP disk build failed: " + msg)


def deterministic_guid(seed: bytes, tag: str) -> bytes:
    raw = bytearray(hashlib.sha256(seed + tag.encode("ascii")).digest()[:16])
    raw[6] = (raw[6] & 0x0F) | 0x40
    raw[8] = (raw[8] & 0x3F) | 0x80
    return uuid.UUID(bytes=bytes(raw)).bytes_le


def crc32(data: bytes) -> int:
    return binascii.crc32(data) & 0xFFFFFFFF


def build_fat32_esp(bootaa64_efi: bytes, license_txt: bytes) -> bytes:
    """Construct a strict, deterministic FAT32 filesystem image with \\EFI\\BOOT\\BOOTAA64.EFI and \\LICENSE.TXT."""
    total_sec = ESP_SECTORS
    rsvd_sec = 32
    num_fats = 2
    sec_per_clus = 1

    # Compute exact FAT size in sectors (4 bytes per cluster entry)
    # data_sec = total_sec - rsvd_sec - 2 * fat_sz; clusters = data_sec // 1
    fat_sz = ((total_sec - rsvd_sec) * 4 + (SECTOR * (SECTOR + 8) // SECTOR) + 511) // (SECTOR + 8)
    while rsvd_sec + num_fats * fat_sz + ((fat_sz * SECTOR) // 4 - 2) < total_sec:
        fat_sz += 1
    data_start_sec = rsvd_sec + num_fats * fat_sz
    total_clusters = (total_sec - data_start_sec) // sec_per_clus
    require(total_clusters >= 65525, f"FAT32 requires >=65525 clusters, got {total_clusters}")

    img = bytearray(total_sec * SECTOR)

    # Cluster layout (1 cluster = 512 bytes):
    #   Cluster 2: Root directory ("\" -> entries: "EFI" dir, "LICENSE TXT" file)
    #   Cluster 3: "\EFI" directory (entries: ".", "..", "BOOT" dir)
    #   Cluster 4: "\EFI\BOOT" directory (entries: ".", "..", "BOOTAA64EFI" file)
    #   Cluster 5 .. 5+N-1: BOOTAA64.EFI data
    #   Cluster 5+N .. 5+N+M-1: LICENSE.TXT data
    efi_clusters = max(1, (len(bootaa64_efi) + SECTOR - 1) // SECTOR)
    lic_clusters = max(1, (len(license_txt) + SECTOR - 1) // SECTOR)
    efi_first_clus = 5
    lic_first_clus = efi_first_clus + efi_clusters
    next_free_clus = lic_first_clus + lic_clusters
    free_clusters = (total_clusters + 2) - next_free_clus

    # 1. Boot Sector (Sector 0) & Backup Boot Sector (Sector 6)
    bs = bytearray(SECTOR)
    bs[0:3] = b"\xeb\x58\x90"
    bs[3:11] = b"BAIFAIOS"
    struct.pack_into(
        "<HBHBHHBHHHIIIHHIHH",
        bs,
        11,
        SECTOR,         # BPB_BytsPerSec = 512
        sec_per_clus,   # BPB_SecPerClus = 1
        rsvd_sec,       # BPB_RsvdSecCnt = 32
        num_fats,       # BPB_NumFATs = 2
        0,              # BPB_RootEntCnt = 0 (FAT32)
        0,              # BPB_TotSec16 = 0
        0xF8,           # BPB_Media = fixed disk
        0,              # BPB_FATSz16 = 0
        63,             # BPB_SecPerTrk
        255,            # BPB_NumHeads
        ESP_START,      # BPB_HiddSec
        total_sec,      # BPB_TotSec32
        fat_sz,         # BPB_FATSz32
        0,              # BPB_ExtFlags
        0,              # BPB_FSVer
        2,              # BPB_RootClus = 2
        1,              # BPB_FSInfo = 1
        6,              # BPB_BkBootSec = 6
    )
    bs[64] = 0x80       # BS_DrvNum
    bs[66] = 0x29       # BS_BootSig
    struct.pack_into("<I", bs, 67, 0x42414946)  # Volume ID
    bs[71:82] = b"BAIFAI_ESP "
    bs[82:90] = b"FAT32   "
    bs[510:512] = b"\x55\xaa"

    # 2. FSInfo Sector (Sector 1 & Backup Sector 7)
    fsinfo = bytearray(SECTOR)
    struct.pack_into("<I", fsinfo, 0, 0x41615252)
    struct.pack_into("<I", fsinfo, 484, 0x61417272)
    struct.pack_into("<II", fsinfo, 488, free_clusters, next_free_clus)
    struct.pack_into("<I", fsinfo, 508, 0xAA550000)

    img[0:SECTOR] = bs
    img[SECTOR : 2 * SECTOR] = fsinfo
    img[6 * SECTOR : 7 * SECTOR] = bs
    img[7 * SECTOR : 8 * SECTOR] = fsinfo

    # 3. Build FAT table
    EOC = 0x0FFFFFFF
    fat = bytearray(fat_sz * SECTOR)
    struct.pack_into("<III", fat, 0, 0x0FFFFFF8, EOC, EOC)  # 0, 1, Cluster 2 (root)
    struct.pack_into("<II", fat, 3 * 4, EOC, EOC)           # Cluster 3 (\EFI), Cluster 4 (\EFI\BOOT)

    def chain(start_c: int, count_c: int) -> None:
        for i in range(count_c - 1):
            struct.pack_into("<I", fat, (start_c + i) * 4, start_c + i + 1)
        struct.pack_into("<I", fat, (start_c + count_c - 1) * 4, EOC)

    chain(efi_first_clus, efi_clusters)
    chain(lic_first_clus, lic_clusters)

    fat1_off = rsvd_sec * SECTOR
    fat2_off = (rsvd_sec + fat_sz) * SECTOR
    img[fat1_off : fat1_off + len(fat)] = fat
    img[fat2_off : fat2_off + len(fat)] = fat

    # 4. Directory Entry Helper (fixed deterministic DOS date 2026-12-22 00:00:00 -> date=((46<<9)|(12<<5)|22)=0x5D96)
    DOS_DATE = (46 << 9) | (12 << 5) | 22

    def dirent(name11: bytes, attr: int, clus: int, size: int) -> bytes:
        assert len(name11) == 11
        entry = bytearray(32)
        entry[0:11] = name11
        entry[11] = attr
        struct.pack_into("<HHHHHHHI", entry, 14, 0, DOS_DATE, DOS_DATE, (clus >> 16) & 0xFFFF, 0, DOS_DATE, clus & 0xFFFF, size)
        return bytes(entry)

    def clus_off(c: int) -> int:
        return (data_start_sec + (c - 2) * sec_per_clus) * SECTOR

    # Cluster 2: Root directory
    root_dir = bytearray(SECTOR)
    root_dir[0:32] = dirent(b"BAIFAI_ESP ", 0x08, 0, 0)  # Volume label
    root_dir[32:64] = dirent(b"EFI        ", 0x10, 3, 0)
    root_dir[64:96] = dirent(b"LICENSE TXT", 0x20, lic_first_clus, len(license_txt))
    img[clus_off(2) : clus_off(2) + SECTOR] = root_dir

    # Cluster 3: \EFI
    efi_dir = bytearray(SECTOR)
    efi_dir[0:32] = dirent(b".          ", 0x10, 3, 0)
    efi_dir[32:64] = dirent(b"..         ", 0x10, 0, 0)  # parent=root => cluster 0 per FAT32 spec!
    efi_dir[64:96] = dirent(b"BOOT       ", 0x10, 4, 0)
    img[clus_off(3) : clus_off(3) + SECTOR] = efi_dir

    # Cluster 4: \EFI\BOOT
    boot_dir = bytearray(SECTOR)
    boot_dir[0:32] = dirent(b".          ", 0x10, 4, 0)
    boot_dir[32:64] = dirent(b"..         ", 0x10, 3, 0)
    boot_dir[64:96] = dirent(b"BOOTAA64EFI", 0x20, efi_first_clus, len(bootaa64_efi))
    img[clus_off(4) : clus_off(4) + SECTOR] = boot_dir

    # Payload clusters
    img[clus_off(efi_first_clus) : clus_off(efi_first_clus) + len(bootaa64_efi)] = bootaa64_efi
    img[clus_off(lic_first_clus) : clus_off(lic_first_clus) + len(license_txt)] = license_txt

    # Validate generated FAT32 filesystem with OS fsck tool!
    fsck = "/sbin/fsck_msdos" if Path("/sbin/fsck_msdos").exists() else shutil.which("fsck.fat")
    if fsck:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "esp.fat"
            p.write_bytes(img)
            res = subprocess.run([fsck, "-n", str(p)], capture_output=True, text=True)
            require(res.returncode == 0, f"FAT32 fsck failed:\n{res.stdout}\n{res.stderr}")

    return bytes(img)


def build_gpt_disk(bootaa64_efi: bytes, license_txt: bytes) -> bytes:
    seed = hashlib.sha256(bootaa64_efi + license_txt).digest()
    disk_guid = deterministic_guid(seed, "disk")
    esp_guid = deterministic_guid(seed, "esp")
    store_guid = deterministic_guid(seed, "store")

    esp_bytes = build_fat32_esp(bootaa64_efi, license_txt)
    disk = bytearray(TOTAL_SECTORS * SECTOR)

    # 1. Protective MBR at LBA 0
    mbr = bytearray(SECTOR)
    struct.pack_into(
        "<BBBBBBBBII",
        mbr,
        446,
        0x00, 0x00, 0x02, 0x00,  # boot=0, start CHS
        0xEE,                    # GPT protective partition type
        0xFF, 0xFF, 0xFF,        # end CHS
        1,                       # start LBA = 1
        TOTAL_SECTORS - 1,       # size in sectors
    )
    mbr[510:512] = b"\x55\xaa"
    disk[0:SECTOR] = mbr

    # 2. GPT Partition Entry Array (128 entries * 128 bytes = 16,384 bytes = 32 sectors)
    entries = bytearray(128 * 128)

    def pack_part(idx: int, ptype: bytes, pguid: bytes, first_lba: int, last_lba: int, name: str) -> None:
        utf16_name = name.encode("utf-16le")[:72].ljust(72, b"\x00")
        struct.pack_into(
            "<16s16sQQQ72s",
            entries,
            idx * 128,
            ptype,
            pguid,
            first_lba,
            last_lba,
            0,
            utf16_name,
        )

    pack_part(0, GUID_ESP_TYPE, esp_guid, ESP_START, ESP_START + ESP_SECTORS - 1, "BAIFAI EFI System")
    pack_part(1, GUID_BAIFAI_STORE_TYPE, store_guid, STORE_START, STORE_START + STORE_SECTORS - 1, "BAIFAI Persistent Store")
    entries_crc = crc32(entries)

    def gpt_header(my_lba: int, alt_lba: int, entries_lba: int) -> bytes:
        hdr = bytearray(92)
        struct.pack_into(
            "<8sIIIIQQQQ16sQIII",
            hdr,
            0,
            b"EFI PART",
            0x00010000,          # Revision 1.0
            92,                  # HeaderSize
            0,                   # HeaderCRC32 (filled next)
            0,                   # Reserved
            my_lba,
            alt_lba,
            34,                  # FirstUsableLBA
            TOTAL_SECTORS - 34,  # LastUsableLBA
            disk_guid,
            entries_lba,
            128,                 # NumberOfPartitionEntries
            128,                 # SizeOfPartitionEntry
            entries_crc,
        )
        struct.pack_into("<I", hdr, 16, crc32(hdr))
        return bytes(hdr).ljust(SECTOR, b"\x00")

    # Primary GPT (LBA 1 header, LBA 2..33 entries)
    disk[1 * SECTOR : 2 * SECTOR] = gpt_header(1, TOTAL_SECTORS - 1, 2)
    disk[2 * SECTOR : 34 * SECTOR] = entries

    # Backup GPT (LBA TOTAL-33..TOTAL-2 entries, LBA TOTAL-1 header)
    backup_entries_lba = TOTAL_SECTORS - 33
    disk[backup_entries_lba * SECTOR : (TOTAL_SECTORS - 1) * SECTOR] = entries
    disk[(TOTAL_SECTORS - 1) * SECTOR : TOTAL_SECTORS * SECTOR] = gpt_header(
        TOTAL_SECTORS - 1, 1, backup_entries_lba
    )

    # Partition 1: FAT32 EFI System Partition
    disk[ESP_START * SECTOR : (ESP_START + ESP_SECTORS) * SECTOR] = esp_bytes
    # Partition 2 (LBA 0x20000..) intentionally zeroed clean for factory boot!
    return bytes(disk)


EBS_BLOCK_BYTES = 524_288          # 512 KiB AWS EBS Direct API block size
EBS_1GIB_SECTORS = 2_097_152       # 1 GiB = 2,097,152 * 512B = 2,048 blocks


def build_ebs_1gib_blocks(bootaa64_efi: bytes, license_txt: bytes) -> dict[int, bytes]:
    """Build sparse non-zero 512 KiB blocks for a 1 GiB AWS EBS snapshot with exact end-of-volume Backup GPT."""
    total_sectors = EBS_1GIB_SECTORS
    store_sectors = total_sectors - 34 - STORE_START
    seed = hashlib.sha256(bootaa64_efi + license_txt).digest()
    disk_guid = deterministic_guid(seed, "disk")
    esp_guid = deterministic_guid(seed, "esp")
    store_guid = deterministic_guid(seed, "store")
    esp_bytes = build_fat32_esp(bootaa64_efi, license_txt)

    blocks: dict[int, bytearray] = {}

    def write_span(byte_offset: int, payload: bytes) -> None:
        pos = 0
        rem = len(payload)
        while rem > 0:
            cur = byte_offset + pos
            b_idx = cur // EBS_BLOCK_BYTES
            b_off = cur % EBS_BLOCK_BYTES
            take = min(rem, EBS_BLOCK_BYTES - b_off)
            chunk = payload[pos : pos + take]
            if any(chunk):
                blk = blocks.setdefault(b_idx, bytearray(EBS_BLOCK_BYTES))
                blk[b_off : b_off + take] = chunk
            pos += take
            rem -= take

    mbr = bytearray(SECTOR)
    struct.pack_into(
        "<BBBBBBBBII",
        mbr,
        446,
        0x00, 0x00, 0x02, 0x00,
        0xEE,
        0xFF, 0xFF, 0xFF,
        1,
        total_sectors - 1,
    )
    mbr[510:512] = b"\x55\xaa"
    write_span(0, bytes(mbr))

    entries = bytearray(128 * 128)

    def pack_part(idx: int, ptype: bytes, pguid: bytes, first_lba: int, last_lba: int, name: str) -> None:
        utf16_name = name.encode("utf-16le")[:72].ljust(72, b"\x00")
        struct.pack_into("<16s16sQQQ72s", entries, idx * 128, ptype, pguid, first_lba, last_lba, 0, utf16_name)

    pack_part(0, GUID_ESP_TYPE, esp_guid, ESP_START, ESP_START + ESP_SECTORS - 1, "BAIFAI EFI System")
    pack_part(1, GUID_BAIFAI_STORE_TYPE, store_guid, STORE_START, STORE_START + store_sectors - 1, "BAIFAI Persistent Store")
    entries_crc = crc32(entries)

    def gpt_header(my_lba: int, alt_lba: int, entries_lba: int) -> bytes:
        hdr = bytearray(92)
        struct.pack_into(
            "<8sIIIIQQQQ16sQIII",
            hdr,
            0,
            b"EFI PART",
            0x00010000,
            92,
            0,
            0,
            my_lba,
            alt_lba,
            34,
            total_sectors - 34,
            disk_guid,
            entries_lba,
            128,
            128,
            entries_crc,
        )
        struct.pack_into("<I", hdr, 16, crc32(hdr))
        return bytes(hdr).ljust(SECTOR, b"\x00")

    write_span(1 * SECTOR, gpt_header(1, total_sectors - 1, 2))
    write_span(2 * SECTOR, bytes(entries))
    write_span(ESP_START * SECTOR, esp_bytes)

    backup_entries_lba = total_sectors - 33
    write_span(backup_entries_lba * SECTOR, bytes(entries))
    write_span((total_sectors - 1) * SECTOR, gpt_header(total_sectors - 1, 1, backup_entries_lba))

    return {idx: bytes(buf) for idx, buf in sorted(blocks.items()) if any(buf)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", type=Path, default=ROOT / "target/os-aws")
    parser.add_argument("--out", type=Path, default=ROOT / "target/baifai-os-aws-arm64.raw")
    args = parser.parse_args()

    build_report = json.loads((args.build_dir / "build.json").read_text())
    efi_path = args.build_dir / "BOOTAA64.EFI"
    efi_bytes = efi_path.read_bytes()
    require(
        hashlib.sha256(efi_bytes).hexdigest() == build_report["efi"]["efi_sha256"]
        and build_report["efi"]["c_bytes"] == 0
        and build_report["efi"]["rust_bytes"] == 0,
        "stale or impure BOOTAA64.EFI build",
    )
    license_bytes = (ROOT / "LICENSE").read_bytes()
    raw_disk = build_gpt_disk(efi_bytes, license_bytes)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(raw_disk)

    disk_sha = hashlib.sha256(raw_disk).hexdigest()
    manifest = {
        "name": args.out.name,
        "architecture": "arm64",
        "boot_mode": "uefi",
        "ena_support": True,
        "disk_bytes": len(raw_disk),
        "disk_sectors": TOTAL_SECTORS,
        "disk_sha256": disk_sha,
        "efi_sha256": build_report["efi"]["efi_sha256"],
        "program_id": build_report["program_id"],
        "compiler_sha256": build_report["compiler_sha256"],
        "c_bytes": 0,
        "rust_bytes": 0,
        "partitions": {
            "esp_fat32": {"start_lba": ESP_START, "sectors": ESP_SECTORS, "boot_file": "\\EFI\\BOOT\\BOOTAA64.EFI"},
            "baifai_store": {"start_lba": STORE_START, "sectors": STORE_SECTORS, "bank_a_lba": 0x20000, "bank_b_lba": 0x30000},
        },
    }
    (args.out.with_suffix(".raw.sha256")).write_text(f"{disk_sha}  {args.out.name}\n")
    (args.out.with_suffix(".raw.json")).write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
