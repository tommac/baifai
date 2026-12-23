#!/usr/bin/env python3
"""Package an emulated Pi 3B build into a regular file. Never open a disk device."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen

if __package__:
    from .runtime import check_image
else:
    from runtime import check_image

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / "target"
NAME = "baifai-os-pi3-sd.img"
SECTOR, START, LENGTH = 512, 2048, 131072
# raspberrypi/firmware 1.20260915. Only fetch pinned, unmodified files.
REV = "6f0881cba8bea8ec24956a5718714730e9936ec5"
URL = f"https://raw.githubusercontent.com/raspberrypi/firmware/{REV}/boot/"
FIRMWARE = {
    "bootcode.bin": "4245ec23b58158dc3e55f3e065eb4ecc0c0705d76c8db506e9f824941feee32e",
    "start.elf": "32f990801e7765bae6fe5cb940ba5eeff02dd0dac8dc5474db5b3fd345281790",
    "fixup.dat": "7853f2b51e4489f8b3ce6f9c52fd0afdda38c7383961524e0883d34afcb4827b",
    "bcm2710-rpi-3-b.dtb": "cd922193672e391b6194d6d94e34ffab6fc154205375fcfb362cad191f7f8aae",
    "overlays/disable-bt.dtbo": "ea69d22dedc607fee75eec57d8a4cc0f0eab93cd75393e61a64c49fbac912d02",
    "LICENCE.broadcom": "c7283ff51f863d93a275c66e3b4cb08021a5dd4d8c1e7acc47d872fbe52d3d6b",
    "COPYING.linux": "af8067302947c01fd9eee72befa54c7e3ef8a48fecde7fd71277f2290b2bf0f7",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def firmware(cache, fetch=False):
    files = {}
    for name, expected in FIRMWARE.items():
        path = cache / name
        if not path.exists():
            require(fetch, f"missing {path}, use --fetch to download pinned firmware")
            with urlopen(URL + name, timeout=30) as response:
                data = response.read(8 * 1024 * 1024)
            require(digest(data) == expected, f"download hash mismatch for {name}")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as out:
                out.write(data)
        require(path.is_file(), f"expected a regular file at {path}")
        data = path.read_bytes()
        require(digest(data) == expected, f"firmware hash mismatch for {name}")
        files[name] = data
    return files


def checked_kernel(root=ROOT):
    target = root / "target"
    out = target / "os"

    def report(name):
        return json.loads((out / (name + ".json")).read_text())

    build, proof, tr, emu = map(report, ("build", "proof", "translation", "emulation"))
    kernel = (out / "kernel8.img").read_bytes()
    config = (out / "config.txt").read_bytes()
    require(check_image((out / "kernel.elf").read_bytes(), kernel, tr) == build["runtime"],
            "native image report mismatch")
    compiler = digest((target / "baifai/rebuilt.bf").read_bytes())
    guest = proof["guest"]
    require(all(r["image_sha256"] == digest(kernel) for r in (build, tr, emu)),
            "kernel differs from build, translation or emulation")
    require(compiler == digest((target / "baifai/next.bf").read_bytes()) ==
            build["guest_sha256"] == guest["compiler_sha256"] == tr["compiler_sha256"],
            "compiler generations or records disagree")
    require(proof["success"] and proof["total_proven"] and guest["cross_checked"]
            and guest["success"] and not guest["partial"] and tr["verified"] and build["lifecycle"]
            and build["strict_proven"] == len(tr["functions"]) == len(proof["verification"]) > 0
            and all(v["certificate"]["status"] == "proven" for v in proof["verification"])
            and tr["program_id"] == guest["program_id"] == proof["program_id"] ==
            build["receipt_verification"]["final_program_id"]
            and tr["total_module_sha256"] == digest((out / "kernel.bf").read_bytes())
            and tr["guest_sha256"] == guest["sha256"]
            and tr["words"] == build["native_words"], "incomplete guest or translation evidence")
    require(emu["image_bytes"] == len(kernel) and emu["equal_generations"] == 2
            and emu["rebuilt_bytes"] == 4 * tr["words"]
            and emu["native_worker_inputs"] == emu["worker_selectors"] == 256
            and emu["native_execution_checked"] is True
            and emu["test_sha256"] == digest((root / "os/pi3/check.py").read_bytes())
            and all(emu[key] for key in ("damaged_program_rejected", "wrong_instruction_rejected",
                                         "uart_setup_checked", "serial_recovery", "idle_rollover", "pty_console"))
            and emu["console_sha256"] == digest((root / "os/pi3/console.py").read_bytes()),
            "missing or stale emulator or console results")
    require(config == (root / "experiments/pi3/config.txt").read_bytes()
            and build["inputs"] and all(digest((root / name).read_bytes()) == sha
                                        for name, sha in build["inputs"].items()),
            "source or configuration changed, rebuild with make os-check")
    return {"kernel8.img": kernel, "config.txt": config, "LICENSE": (root / "LICENSE").read_bytes()}


def chs(lba):
    # Match the geometry used by mformat. The partition uses LBA addressing.
    cylinder, offset = divmod(lba, 63 * 16)
    head, sector = divmod(offset, 63)
    return bytes((head, sector + 1 | ((cylinder >> 2) & 192), cylinder & 255))


def mbr():
    block = bytearray(SECTOR)
    struct.pack_into("<B3sB3sII", block, 446, 0x80, chs(START), 0x0c,
                     chs(START + LENGTH - 1), START, LENGTH)
    block[510:] = b"\x55\xaa"
    return block


def run(*args):
    # The plain C locale can make mformat emit a bogus long volume label.
    env = dict(os.environ, TZ="UTC", SOURCE_DATE_EPOCH="946684800", LC_ALL="C.UTF-8")
    subprocess.run(args, env=env, check=True, stdout=sys.stderr)


def verify(image, files, work):
    require(image.is_file() and image.stat().st_size == (START + LENGTH) * SECTOR,
            "bad card image size")
    fat = work / "readback.fat"
    with image.open("rb") as src, fat.open("wb") as dst:
        require(src.read(SECTOR) == mbr(), "bad MBR")
        src.seek(START * SECTOR)
        shutil.copyfileobj(src, dst)
    with fat.open("rb") as src:
        boot = src.read(SECTOR)
    require(boot[510:] == b"\x55\xaa" and boot[82:90] == b"FAT32   "
            and struct.unpack_from("<HB", boot, 11) == (SECTOR, 1)
            and struct.unpack_from("<HHII", boot, 24) == (63, 16, START, LENGTH),
            "FAT32 geometry mismatch")
    fsck = "/sbin/fsck_msdos" if sys.platform == "darwin" else "fsck.fat"
    run(fsck, "-n", fat)
    dest = work / "readback"
    dest.mkdir()
    run("mcopy", "-i", fat, "-s", "::*", dest)
    actual = {p.relative_to(dest).as_posix(): p.read_bytes() for p in dest.rglob("*") if p.is_file()}
    require(actual == files, "FAT readback differs from expected files")


def package(files, target=TARGET):
    with TemporaryDirectory(dir=target) as tmp:
        work = Path(tmp)
        tree = work / "boot"
        for name, data in files.items():
            path = tree / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(data)
        fat = work / "boot.fat"
        run("mformat", "-i", fat, "-C", "-F", "-T", str(LENGTH), "-H", str(START),
            "-c", "1", "-N", "78333", "-v", "BAIFAI", "::")
        run("mcopy", "-i", fat, "-s", *sorted(tree.iterdir()), "::")
        image = work / NAME
        with image.open("xb") as out, fat.open("rb") as src:
            out.write(mbr())
            out.seek(START * SECTOR)
            shutil.copyfileobj(src, out)
        verify(image, files, work)
        sha = digest(image.read_bytes())
        report = dict(board="Raspberry Pi 3 Model B", firmware_commit=REV,
                      image_sha256=sha, image_bytes=image.stat().st_size,
                      partition_start=START, partition_sectors=LENGTH, sector_bytes=SECTOR,
                      files={name: digest(data) for name, data in files.items()},
                      fat_readback=True, physical_boot_verified=False)
        checksum, manifest = work / (NAME + ".sha256"), work / (NAME + ".json")
        checksum.write_text(f"{sha}  {NAME}\n")
        manifest.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        for path in (image, checksum, manifest):
            path.replace(target / path.name)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--firmware", type=Path, default=TARGET / "pi3-firmware" / REV,
                        help="directory containing the pinned boot files")
    parser.add_argument("--fetch", action="store_true", help="download missing firmware from raspberrypi/firmware")
    args = parser.parse_args()
    try:
        files = checked_kernel()
        files.update(firmware(args.firmware, args.fetch))
        print(json.dumps(package(files)))
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Pi 3B card build failed: {exc}")


if __name__ == "__main__":
    main()
