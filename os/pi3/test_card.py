"""Offline negative tests using the current emulated build. No firmware needed."""
import json
from pathlib import Path
import shutil
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import card


class CardTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "target/os"
        self.out.mkdir(parents=True)
        for name in ("kernel8.img", "kernel.elf", "kernel.bf", "config.txt", "build.json", "proof.json",
                     "translation.json", "emulation.json"):
            shutil.copyfile(card.TARGET / "os" / name, self.out / name)
        inputs = json.loads((self.out / "build.json").read_text())["inputs"]
        for name in [*inputs, "os/pi3/check.py", "LICENSE", "os/pi3/console.py", "target/baifai/next.bf",
                     "target/baifai/rebuilt.bf"]:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(card.ROOT / name, path)

    def test_evidence(self):
        self.assertEqual(card.checked_kernel(self.root)["kernel8.img"], (self.out / "kernel8.img").read_bytes())
        for name, key in (("build", "image_sha256"), ("proof", "total_proven"),
                          ("translation", "verified"), ("emulation", "pty_console"),
                          ("emulation", "native_execution_checked")):
            path = self.out / (name + ".json")
            original = path.read_bytes()
            report = json.loads(original)
            report[key] = False
            path.write_text(json.dumps(report))
            with self.subTest(name=name), self.assertRaises(ValueError):
                card.checked_kernel(self.root)
            path.write_bytes(original)

    def test_changed_inputs(self):
        for name in ("target/os/kernel8.img", "target/os/kernel.elf", "target/baifai/next.bf", "os/pi3/boot.S",
                     "target/os/config.txt", "os/pi3/console.py"):
            path = self.root / name
            original = path.read_bytes()
            path.write_bytes(original + b"!")
            with self.subTest(name=name), self.assertRaises(ValueError):
                card.checked_kernel(self.root)
            path.write_bytes(original)

    def test_reject_extra_runtime(self):
        elf = bytearray((self.out / "kernel.elf").read_bytes())
        image = (self.out / "kernel8.img").read_bytes()
        tr = json.loads((self.out / "translation.json").read_text())
        with self.assertRaisesRegex(ValueError, "extra payload"):
            card.check_image(elf, image + b"BAIFAI\x00\x02", tr)
        tr["exports"]["execute"] = 0
        with self.assertRaisesRegex(ValueError, "unreviewed target"):
            card.check_image(elf, image, tr)
        del tr["exports"]["execute"]
        ph = struct.unpack_from("<Q", elf, 32)[0]
        # Make assembly data executable or turn the stack descriptor into PT_INTERP.
        for offset, value in ((ph + 56 + 4, 5), (ph + 112, 3)):
            damaged = elf.copy()
            struct.pack_into("<I", damaged, offset, value)
            with self.subTest(offset=offset), self.assertRaisesRegex(ValueError, "native text"):
                card.check_image(damaged, image, tr)

    def test_cache_is_offline_and_fails_closed(self):
        with patch.object(card, "urlopen") as fetch:
            with self.assertRaisesRegex(ValueError, "missing"):
                card.firmware(self.root)
            (self.root / "bootcode.bin").write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                card.firmware(self.root, fetch=True)
            fetch.assert_not_called()

    def test_corrupt_mbr(self):
        image = self.root / "corrupt.img"
        with image.open("wb") as out:
            out.truncate((card.START + card.LENGTH) * card.SECTOR)
        with self.assertRaisesRegex(ValueError, "MBR"):
            card.verify(image, {}, self.root)


if __name__ == "__main__":
    unittest.main()
