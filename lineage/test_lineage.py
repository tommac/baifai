"""Plant faults in a copy of the record and require the right check to notice each one."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import lineage


class Faults(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wire = lineage.prover()
        cls.real = lineage.HERE
        cls.ledger = json.loads(lineage.LEDGER.read_text())

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        lineage.HERE = self.root / "lineage"
        lineage.LEDGER = lineage.HERE / "lineage.json"
        shutil.copytree(self.real, lineage.HERE)
        self.addCleanup(setattr, lineage, "HERE", self.real)
        self.addCleanup(setattr, lineage, "LEDGER", self.real / "lineage.json")
        self.data = copy.deepcopy(self.ledger)
        self.entries = self.data["versions"]

    def parse(self):
        return lineage.parse(json.dumps(self.data))

    def relink(self):
        """Repair every link, as a forger would."""
        previous = None
        for entry in self.entries:
            entry["previous"] = previous
            previous = lineage.entry_id(entry)
        self.parse()

    def store(self, entry, source=None, binary=None):
        for part, data in (("source", source), ("binary", binary)):
            if data is not None:
                (lineage.folder(entry) / lineage.FILES[part]).write_bytes(data)
                entry[part + "_sha256"] = lineage.sha(data)
        self.relink()

    def run_check(self, name, number):
        return getattr(lineage, "check_" + name)(
            self.entries[number - 1], self.entries[number - 2] if number > 1 else None)

    def backdoor(self, number):
        """Change one constant in one function of a version, and rebuild its binary honestly."""
        entry = self.entries[number - 1]
        source = json.loads((lineage.folder(entry) / "compiler.json").read_bytes())
        node = next(d for d in source["declarations"] if d["bind"] == "bin.u8")
        text = json.dumps(node["body"])
        self.assertIn("255", text)
        node["body"] = json.loads(text.replace("255", "254", 1))
        source = json.dumps(source, separators=(",", ":")).encode()
        self.store(entry, source, self.wire.encode(source))
        return entry

    def test_links(self):
        self.parse()
        changes = {
            "edited summary": lambda v: v[0].update(summary="Another story"),
            "edited digest": lambda v: v[1].update(binary_sha256="0" * 64),
            "missing first version": lambda v: v.pop(0),
            "missing middle version": lambda v: v.pop(1),
            "swapped versions": lambda v: v.reverse(),
            "extra field": lambda v: v[2].update(reviewed=True),
            "claimed safety proof": lambda v: v[2].update(safety="proven"),
            "version as true": lambda v: v[0].update(version=True),
            "no versions": lambda v: v.clear(),
        }
        for name, change in changes.items():
            with self.subTest(name):
                self.data = copy.deepcopy(self.ledger)
                change(self.data["versions"])
                with self.assertRaises(ValueError):
                    self.parse()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            lineage.parse(json.dumps(self.ledger).replace('"schema": 1', '"schema": 1, "schema": 1'))

    def test_changed_file(self):
        for name in lineage.FILES.values():
            path = lineage.HERE / "v2" / name
            data = path.read_bytes()
            path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
            for number in (2, 3):  # A step also depends on the version before it.
                with self.subTest(name=name, step=number), self.assertRaisesRegex(ValueError, "digest"):
                    self.run_check("record", number)
            path.write_bytes(data)
            self.run_check("record", 2)

    def test_binary_that_is_not_its_source(self):
        """The hidden change is only in the binary, and every digest was repaired."""
        entry = self.entries[2]
        data = bytearray((lineage.folder(entry) / "compiler.bf").read_bytes())
        data[-1] ^= 1
        data[16:48] = bytes.fromhex(lineage.sha(data[48:]))
        self.store(entry, binary=bytes(data))
        self.run_check("record", 3)
        with self.assertRaisesRegex(ValueError, "expected"):
            self.run_check("source", 3)
        with self.assertRaises(ValueError):
            self.run_check("rebuild", 3)

    def test_change_that_is_not_listed(self):
        """Source and binary agree, so only the list of functions can show the change."""
        entry = self.backdoor(3)
        self.run_check("source", 3)
        entry["program_id"] = self.wire.Reconstruction(
            (lineage.folder(entry) / "compiler.json").read_bytes()).program_id
        self.relink()
        with self.assertRaisesRegex(ValueError, "bin.u8"):
            self.run_check("record", 3)

    def test_wrong_predecessor(self):
        with self.assertRaises(ValueError):  # Version 1 can't read version 3's type pool.
            lineage.compile_with(self.entries[2], self.entries[0], False)

    def test_published_certificate(self):
        """A valid proof about another version is still the wrong proof."""
        lineage.semantics().libraries()
        made = lineage.certify(self.entries[0])
        self.addCleanup(setattr, lineage, "certify", lineage.certify)
        lineage.certify = lambda entry: made  # Make it once. Each fault is in the published copy.
        self.run_check("proof", 1)
        for name in lineage.PROOFS:
            with self.subTest(name):
                shutil.copy(self.real / "v2" / name, lineage.HERE / "v1" / name)
                with self.assertRaisesRegex(ValueError, f"published {name}"):
                    self.run_check("proof", 1)
                shutil.copy(self.real / "v1" / name, lineage.HERE / "v1" / name)

    def test_lean_rejects(self):
        """Break a register, an operation, a branch and the entry's call order. Lean itself must refuse."""
        run = lineage.semantics()
        run.libraries()
        lines = (self.real / "v3/Witness.lean").read_text().splitlines()
        bodies = {line.split()[1]: line for line in lines if line.startswith("def body")}
        # The first region with a branch. Its four stages share one body, so only the last is replaced.
        name = next(n for n, line in bodies.items() if "(v.choose 2) [⟨" in line and ".reg 1" in line)
        at = next(i for i, line in enumerate(lines) if line.startswith("theorem region") and f"({name} v)" in line)
        header = [line for line in lines[:10] if not line.startswith(("def ", "theorem "))][:5]
        proof = "\n".join(lines[at:at + 2])
        self.assertEqual(proof.count(f"({name} v)"), 6)

        def attempt(body):
            other = body.replace(f"def {name} ", "def altered ", 1)
            head, tail = proof.rsplit(f"({name} v)", 1)
            claim = (head + "(altered v)" + tail).replace(f"({name} v) :=", "(altered v) :=", 1)
            self.assertEqual(claim.count("(altered v)"), 2)
            self.lean(run, "\n".join([*header, bodies[name], other, claim]))

        with self.assertRaisesRegex(ValueError, "incomplete Lean proof inventory"):
            attempt(bodies[name])  # Lean accepts an equal copy. Only the claim names differ.
        for fault, old, new in (("register", ".reg 1", ".reg 9"), ("operation", "(v.operation ", "(v.operation 1"),
                                ("branch", "(v.choose 2) [⟨", "(v.choose 2) [⟨1")):
            changed = bodies[name].replace(old, new, 1)
            self.assertNotEqual(changed, bodies[name])
            with self.subTest(fault), self.assertRaisesRegex(ValueError, "(?s)error.*(rfl|mismatch)"):
                attempt(changed)
        entry = (self.real / "v3/Entry.lean").read_text()
        self.lean(run, entry)
        swapped = entry.replace("  parse :=", "  LINK :=").replace("  link :=", "  parse :=").replace("LINK", "link")
        with self.assertRaisesRegex(ValueError, "is false"):
            self.lean(run, swapped)

    def lean(self, run, text):
        path = self.root / "Fault.lean"
        path.write_text(text)
        run.lean(path, ["entry"])

    def test_build_rule(self):
        last = lineage.HERE / "v3"
        source, binary = last / "compiler.json", last / "compiler.bf"
        lineage.tip(binary, source)
        other = self.root / "other"
        other.write_bytes(source.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "lineage-add"):
            lineage.tip(binary, other)
        other.write_bytes(binary.read_bytes() + b"\0")
        with self.assertRaisesRegex(ValueError, "lineage-add"):
            lineage.tip(other, source)
        with self.assertRaisesRegex(ValueError, "lineage-add"):  # Going back to an old version is a change too.
            lineage.tip(lineage.HERE / "v2/compiler.bf", lineage.HERE / "v2/compiler.json")
        (last / "Witness.lean").unlink()
        with self.assertRaisesRegex(ValueError, "missing"):
            lineage.tip(binary, source)

    def test_published_entries_are_final(self):
        def git(*args):
            subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid",
                            "-c", "commit.gpgsign=false", *args], cwd=self.root, check=True, capture_output=True)

        root, lineage.ROOT = lineage.ROOT, self.root
        self.addCleanup(setattr, lineage, "ROOT", root)
        git("init")
        lineage.agrees_with_git(self.entries)
        git("add", "lineage/lineage.json")
        git("commit", "-m", "ledger")
        lineage.agrees_with_git(self.entries)
        with self.assertRaisesRegex(ValueError, "removed"):
            lineage.agrees_with_git(self.entries[:2])
        self.entries[0]["summary"] = "Another story"
        self.relink()  # Consistent by itself, and still not what was published.
        with self.assertRaisesRegex(ValueError, "was changed"):
            lineage.agrees_with_git(self.entries)


if __name__ == "__main__":
    unittest.main()
