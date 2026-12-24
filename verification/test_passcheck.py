"""Run from the repository root after the guest has produced the core witnesses."""
import hashlib
import json
from pathlib import Path
import unittest

import passcheck


class PassValidationTests(unittest.TestCase):
    def setUp(self):
        directory = Path("target/semantics/core")
        self.source = (directory / "source.json").read_bytes()
        self.parsed, self.linked, self.checked = (
            json.loads((directory / f"{name}.json").read_bytes())
            for name in ("parsed", "linked", "checked")
        )
        self.binary = (directory / "output.bf").read_bytes()

    def validate(self):
        return passcheck.validate(self.source, self.parsed, self.linked, self.checked, self.binary)

    def test_guest_agreement(self):
        self.assertEqual(self.validate()["program_id"], self.checked["val"])
        self.assertEqual(passcheck.canonicalize(self.source),
                         (self.parsed, self.linked, self.checked, self.binary))

    def test_parsed_operand(self):
        clamp = self.parsed["val"]["tuple"][2][0]["tuple"]
        first = clamp[10]["val"][0]["tuple"][4][0]["tuple"]
        first[10][0]["tuple"][1] = 1  # substitute $1 for $0
        with self.assertRaisesRegex(ValueError, "wire.parse_document"):
            self.validate()

    def test_linked_contract(self):
        clamp = self.linked["val"]["tuple"][2]["map"][0][1]["tuple"]
        clamp[8] = {"tag": 0, "val": None}  # erase precondition
        with self.assertRaisesRegex(ValueError, "hash.integrate_wire_doc"):
            self.validate()

    def test_alias_rebound(self):
        aliases = self.linked["val"]["tuple"][3]["map"]
        aliases[0][1] = aliases[1][1]
        with self.assertRaisesRegex(ValueError, "hash.integrate_wire_doc"):
            self.validate()

    def test_spurious_success(self):
        for receipt in ({"tag": 0, "val": self.checked["val"]},
                        {"tag": True, "val": self.checked["val"]},
                        {"tag": 1, "val": "0" * 64}):
            with self.subTest(receipt=receipt), self.assertRaisesRegex(ValueError, "check.check_module"):
                passcheck.validate(self.source, self.parsed, self.linked, receipt, self.binary)

    def test_valid_checksum_wrong_payload(self):
        altered = bytearray(self.binary)
        altered[-1] ^= 1
        altered[16:48] = hashlib.sha256(altered[48:]).digest()
        self.binary = bytes(altered)
        with self.assertRaisesRegex(ValueError, "byte "):
            self.validate()

    def test_trailing_byte(self):
        self.binary += b"\0"
        with self.assertRaisesRegex(ValueError, "trailing bytes"):
            self.validate()

    def test_recovered_type_numbers(self):
        """An inspected binary may number its types differently. It may not use other types."""
        source = {"ir_version": 2, "name": "types", "declarations": [
            {"k": "fn", "bind": "first", "in": [{"tuple": ["i64", "bool"]}, {"list": "i64"}], "out": "i64", "eff": [],
             "body": {"b": [{"p": [], "i": [[0, "proj", 0, "$0"]], "t": ["ret", "%0"]}]}}]}
        decoded = dict(source, type_pool=[{"list": "i64"}, {"tuple": ["i64", "bool"]}])
        source, decoded = (json.dumps(x).encode() for x in (source, decoded))
        linked = passcheck.canonicalize(source)[1]
        self.assertNotEqual(passcheck.canonicalize(decoded)[1], linked)
        self.assertEqual(passcheck.recover(source, decoded), linked)
        for old, new in ((b'"bool"', b'"str"'), (b'{"list": "i64"}', b'{"list": "bool"}')):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, "other types"):
                passcheck.recover(source, decoded.replace(old, new))
        swapped = json.loads(decoded)
        swapped["declarations"][0]["in"].reverse()  # The same types in other places.
        self.assertNotEqual(passcheck.recover(source, json.dumps(swapped).encode()), linked)

    def test_duplicate_wire_key(self):
        self.source = self.source.replace(b"{", b'{"ir_version": 2,', 1)
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            self.validate()

    def test_partial(self):
        with self.assertRaisesRegex(ValueError, "partial modules"):
            passcheck.canonicalize(Path("examples/holes.wire.json").read_bytes())

    def test_sparse_definitions(self):
        region = {"b": [{"i": [[51, "copy", "$0"]]}, {"i": [[8, "copy", "%51"]]}]}
        self.assertEqual(passcheck.register_map(region), {51: 0, 8: 1})
        region["b"][1]["i"][0][0] = 51
        with self.assertRaisesRegex(ValueError, "duplicate destination"):
            passcheck.register_map(region)


if __name__ == "__main__":
    unittest.main()
