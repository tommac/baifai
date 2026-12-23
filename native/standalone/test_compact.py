"""Run from the repository root, or set BEACON_SOURCE to the compact program."""
import hashlib
import json
import os
from pathlib import Path
import unittest

from compact import OPERATOR_CONTEXTS, lower


def program(body):
    return lower("!bf2 sample\n" + body)["declarations"][0]["body"]["b"]


class CompactTests(unittest.TestCase):
    def test_beacon_wire(self):
        source = Path(os.getenv("BEACON_SOURCE", "baifaiWbServer/server.bfc")).read_text(encoding="utf-8")
        doc = lower(source)
        self.assertEqual([d["k"] for d in doc["declarations"]].count("fn"), 11)
        self.assertEqual([d["k"] for d in doc["declarations"]].count("test"), 8)
        wire = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(len(wire), 22278)
        # Freeze the independently checked compact lowering, excluding the CLI newline.
        self.assertEqual(hashlib.sha256(wire).hexdigest(),
                         "08fc6b7989c04635c3f1ac5b8d8dcb6fd0f17605ddde5037d0b6d1cc86f1d55f")

    def test_literals(self):
        blocks = program('fn choose(B)->S:(if $0 "%7" "x; y") ; ignored')
        self.assertEqual(blocks[1]["i"], [[0, "const_str", "%7"]])
        self.assertEqual(blocks[2]["i"], [[1, "const_str", "x; y"]])
        self.assertEqual(blocks[-1]["t"], ["ret", "%2"])

    def test_lazy_lookup(self):
        blocks = program('fn f(B)->I:(get_or (list I 7) 0 (if $0 1 2))')
        self.assertEqual(blocks[0]["t"], ["match", "%1", [[1], [5]]])
        self.assertEqual(blocks[1]["t"], ["br", "$0", [2], [3]])
        self.assertEqual(blocks[4]["t"], ["jmp", [5, "%2"]])
        self.assertEqual(blocks[5]["p"], ["i64"])

    def test_selector_once(self):
        blocks = program('fn f(S)->I:(case (str_concat $0 "/") ("a" 1) ("b" 2) (_ -1))')
        tests = [i for b in blocks for i in b["i"] if i[1] == "eq"]
        self.assertEqual(tests, [[3, "eq", "%1", "%2"], [5, "eq", "%1", "%4"]])
        self.assertEqual(blocks[4]["t"], ["jmp", [5, -1]])

    def test_grouped_case(self):
        self.assertEqual(program("fn f(I)->I:(case $0 ((-1 2) 3) (_ 4))"),
                         program("fn f(I)->I:(case $0 (-1 3) (2 3) (_ 4))"))
        blocks = program('fn f(S)->S:(case (str_concat $0 "/") (("a/" "b/") '
                         '(str_concat $0 "!")) (_ ""))')
        ops = [i[1] for block in blocks for i in block["i"]]
        self.assertEqual(ops.count("str_concat"), 2)
        self.assertEqual(ops.count("or"), 1)
        for keys in ("() 3", "(1) 3", "(1 -0) 3) (0 4", "(1 1) 3", "(1 _) 3",
                     '(1 "s") 3', "(1 (2 3)) 3"):
            with self.subTest(keys=keys), self.assertRaises(ValueError):
                program(f"fn f(I)->I:(case $0 ({keys}) (_ 4))")

    def test_operator_contexts(self):
        self.assertEqual(OPERATOR_CONTEXTS["assert"], ["test"])
        self.assertEqual(program("test t:(assert true)")[0]["i"], [[0, "assert", True]])
        with self.assertRaisesRegex(ValueError, "assert unavailable in fn"):
            program("fn f()->I:(do (assert true) 1)")

    def test_rejections(self):
        for text in (
            "", "fn f()->I:1)", "fn f()->I:(do 1", "fn f()->I:1 trailing",
            "fn f()->I:1 fn f()->I:2", 'fn f()->S:"unclosed', r'fn f()->S:"bad\q"',
            "fn f()->I:9223372036854775808", "fn f()->I:$0", "fn f()->I:(@unknown)",
            "fn f(I)->I:(if $0 0 1)", "fn f(B)->I:(if $0 1 false)",
            "fn f()->I:(let ((a 1) (a 2)) a)", "fn f()->I:(do (assert true) 1)",
            "fn f(I)->I:(case $0 (0 1) (-0 2) (_ 3))", "fn f(I)->I:(case $0 (0 1) (1 2))",
            'fn f(I)->I:(case $0 ("0" 1) (_ 2))', "fn f(I)->I:(case $0 (0) (_ 2))",
            "fn f()->I:(get_or (list I 1) true 3)", "fn f()->I:(get_or (list I 1) 0 false)",
            "fn f()->I:(get_or (map_new S I) 0 1)", "fn f()->I:(net_call 1)",
            "fn f()->I:" + "(" * 65 + "1" + ")" * 65,
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                lower("!bf2 sample\n" + text)


if __name__ == "__main__":
    unittest.main()
