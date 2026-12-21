"""Adversarial checks of the shared pilot and retained-context accounting."""
import tempfile
from pathlib import Path
import unittest

import replay
from selectors_ir import rattle


class ReplayTests(unittest.TestCase):
    def test_retained_history(self):
        messages = replay.MESSAGES["byte-extrema"]["baifai"]
        turns = replay.meter(messages, list)
        visible = sum(len(m["prompt"]) + len(m["answer"]) for m in messages[:2])
        self.assertEqual(turns[-1]["input_tokens"], visible + len(messages[2]["prompt"]))
        self.assertEqual([t["phase"] for t in turns], ["generation", "proof", "repair"])

    def test_no_trailing_source(self):
        source = replay.MESSAGES["byte-median"]["rattle"][0]["answer"]
        for altered in [source + " {}", source.replace("u8", "u16"),
                        source.replace("x < y", "x <= y"), source.replace("z }", "w }")]:
            with self.assertRaises(ValueError):
                rattle(altered, "byte-median")

    def test_incorrect_selectors_are_not_verified(self):
        messages = replay.MESSAGES["byte-extrema"]["rattle"]
        altered = messages[0]["answer"].replace("{ y } else { x }", "{ x } else { y }")
        expressions = rattle(altered, "byte-extrema")
        with tempfile.TemporaryDirectory() as folder:
            self.assertFalse(replay.check_proof(Path(folder), "byte-extrema", expressions,
                                                messages[1]["answer"], 1))
            with self.assertRaises(ValueError):
                replay.check_proof(Path(folder), "byte-extrema", expressions, "sorry\nsorry", 2)


if __name__ == "__main__":
    unittest.main()
