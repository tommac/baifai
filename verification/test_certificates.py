"""Regression tests against the Lean kernel, independent of the Python checks."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class Mutations(unittest.TestCase):
    def check_change(self, file, old, new):
        code = file.read_text()
        self.assertIn(old, code)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "Corrupt.lean"
            path.write_text(code.replace(old, new, 1))
            result = subprocess.run(["lean", "+leanprover/lean4:v4.37.1", str(path)],
                                    text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    env=dict(os.environ, LEAN_PATH=str(Path("target/semantics").resolve())))
            self.assertEqual(result.returncode, 1, result.stdout[-600:])
            self.assertIn("error", result.stdout)
            self.assertNotIn("error: object file", result.stdout)

    def test_wrong_register_permutation(self):
        self.check_change(Path("target/semantics/renamed/Witness.lean"), "(51, 2)", "(51, 3)")

    def test_wrong_branch_destination(self):
        self.check_change(Path("target/semantics/renamed/Witness.lean"),
                          ".select (.reg 0) (v.choose 2) [⟨2,", ".select (.reg 0) (v.choose 2) [⟨3,")


if __name__ == "__main__":
    unittest.main()
