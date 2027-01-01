"""Regression tests against the Lean kernel, independent of the Python checks."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest.mock import patch


class Mutations(unittest.TestCase):
    # Check each original once in this test process, including its imports.
    originals = set()

    def check_change(self, file, old, new, theorem):
        code = file.read_text()
        self.assertEqual(code.count(old), 1)
        self.assertNotEqual(old, new)
        self.assertEqual(old.count("\n"), new.count("\n"))
        lines = code.splitlines()
        first, = [i for i, line in enumerate(lines, 1) if line.startswith("theorem " + theorem + " ")]
        end = next(i for i, line in enumerate(lines, 1) if i > first and
                   line.startswith(("theorem ", "def ", "#print ", "end ")))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "Check.lean"
            def lean(source):
                path.write_text(source)
                return subprocess.run(["lean", "+leanprover/lean4:v4.37.1", "-j1", str(path)],
                                      text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      env=dict(os.environ, LEAN_PATH=str(Path("target/semantics").resolve())))

            if code not in self.originals:
                clean = lean(code)
                self.assertEqual(clean.returncode, 0, clean.stdout[-900:])
                self.assertNotIn("sorry", clean.stdout)
                self.originals.add(code)
            result = lean(code.replace(old, new, 1))
            self.assertEqual(file.read_text(), code)
            self.assertEqual(result.returncode, 1, result.stdout[-900:])
            # A missing object, bad syntax or failure in another declaration
            # is not evidence that the changed equation lost its proof.
            errors = re.findall(r"^(.+\.lean):(\d+):\d+: error(?:\([^)]+\))?: (.*)$", result.stdout, re.M)
            self.assertTrue(errors, result.stdout[-900:])
            self.assertTrue(first <= int(errors[0][1]) < end, result.stdout[:900])
            for source, row, why in errors:
                self.assertEqual(Path(source).name, path.name)
                self.assertRegex(why, r"(?i)^(?:unsolved goals|(?:application )?type mismatch|Tactic .rfl. failed)")
                if theorem != "region0":
                    self.assertTrue(first <= int(row) < end, result.stdout[:900])

    def test_evidence_replaced_after_kernel(self):
        import run
        live = run.lean
        original = Path("target/semantics/renamed")
        for name in ("Witness.lean", "labels.json", "ListRegisters.lean"):
            with self.subTest(file=name), tempfile.TemporaryDirectory() as temp:
                root = Path(temp).resolve()
                for src in ("Witness.lean", "labels.json"):
                    (root / src).write_bytes((original / src).read_bytes())

                def replace_after_check(*args):
                    live(*args)
                    (root / name).write_bytes(b"")

                with patch.object(run, "lean", replace_after_check):
                    with self.assertRaisesRegex(ValueError, "^proof inputs changed during kernel check$"):
                        run.prove_registers(root, 2)

    def test_lost_register_write(self):
        self.check_change(Path("target/semantics/renamed/ListRegisters.lean"),
                          "then xs.set d v", "then xs", "writeSlot")

    def test_wrong_argument_bank(self):
        self.check_change(Path("target/semantics/renamed/ListRegisters.lean"),
                          "| .param i => get ps i", "| .param i => get xs i", "correctRead")

    def test_wrong_register_permutation(self):
        start = "theorem region0 : Simulates (numbering [(51, "
        self.check_change(Path("target/semantics/renamed/Witness.lean"),
                          start + "2)", start + "3)", "region0")

    def test_wrong_branch_destination(self):
        self.check_change(Path("target/semantics/renamed/Witness.lean"),
                          ".select (.reg 0) (v.choose 2) [⟨2,", ".select (.reg 0) (v.choose 2) [⟨3,", "region0")


if __name__ == "__main__":
    unittest.main()
