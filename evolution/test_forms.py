"""Guest-backed transport regression tests and retrospective source measurements."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

import tiktoken

from forms import ROOT, encode, expand, graph, guest, mine, prove_and_run, select, shorten, wire

sys.path.insert(0, str(ROOT / "bench/os"))
from oracle import cases

FIXTURE = """!bf2 graph
fn inner 1:(band $0 255)
fn outer 1:(@inner $0)
test check:(assert (== (@outer 42) 42))
"""


class Forms(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def test_graph(self):
        info = graph(self.work, FIXTURE, "inner")
        self.assertEqual(info["affected_tests"][0]["alias"], "check")
        node = info["node_id"]
        edited, result = graph(self.work, FIXTURE, "inner", [node, 0, 0, 3, 127])
        self.assertEqual(result["previous"], 255)
        self.assertNotEqual(result["node_id"], node)
        self.assertEqual(result["passed"], 1)
        self.assertEqual(graph(self.work, edited, "inner")["blocks"][0]["i"][0][3], 127)
        with self.assertRaisesRegex(ValueError, "current_node_id"):
            graph(self.work, edited, "inner", [node, 0, 0, 3, 64])
        with self.assertRaisesRegex(ValueError, "editable function"):
            graph(self.work, FIXTURE, "check", [node, 0, 0, 1, "add"])
        for change in [[0, 0, 0, 1], [-1, 0, 2, 1], [0, 100, 1, 1], [0, 0, 2, "%99"],
                       [0, 0, 3, 255], [0, 0, 3, 0]]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                graph(self.work, FIXTURE, "inner", [node, *change])

    def test_expansion(self):
        ops = ["(band $0 (w- $0 1))"]
        prefix = '"; (fn f(I)->I:) (~0 3)" ; (~0 4)\n'
        expr = prefix + "(band $3 (w- $3 1))"
        self.assertEqual(encode(expr, ops), prefix + "(~0 $3)")
        self.assertEqual(expand(encode(expr, ops), ops), expr)
        self.assertEqual(expand("(~0 5)", ops), "(band 5 (w- 5 1))")
        self.assertEqual(shorten(prefix), prefix.split(" ; (~")[0])
        for bad in ["(~1 3)", "(~0)", "(~0 1 2)", "(~0 (~0 1))", "(~0 @evil)"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                expand(bad, ops)
        for bad in ["(@f $0)", "(~0 $0)", "(w+ $1 1)", "(w+ $0 2) 3", "(w+ $0"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                expand("(~0 1)", [bad])

    def test_selection(self):
        for tokenizer in ("o200k_base", "cl100k_base"):
            enc = tiktoken.get_encoding(tokenizer)
            src = (ROOT / "examples/core.wire.json").read_text()
            text, report = select(self.work, src, lambda t: len(enc.encode_ordinary(t)),
                                  alternatives=[FIXTURE, "bad"])
            options = report["attempts"]
            self.assertFalse(options["extra_0"]["equivalent"])
            self.assertIn("failure", options["extra_1"])
            self.assertEqual(len(enc.encode_ordinary(text)),
                             min(v["tokens"] for v in options.values() if v["equivalent"]))
            self.assertLess(len(enc.encode_ordinary(text)), options["original"]["tokens"])
            self.assertEqual(guest(self.work, src)[0], guest(self.work, text)[0])

    def test_standalone_dictionary(self):
        op = "(band (w- (>> $0 8) (>> $1 8)) 127)"
        source = "!bf2 x\nfn many 2:(do " + " ".join([op] * 8) + ")"
        enc = tiktoken.get_encoding("o200k_base")
        text, report = select(self.work, source, lambda t: len(enc.encode_ordinary(t)), [op])
        self.assertEqual(report["format"], "bfx")
        header, body = text.split("\n", 1)
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            select(self.work, source, len, [op], shared="bad")
        shared, info = select(self.work, source, lambda t: len(enc.encode_ordinary(t)),
                              [op], shared=report["library_sha256"])
        self.assertEqual(info["format"], "bfx-body")
        self.assertEqual(shared, body)
        self.assertEqual(guest(self.work, expand(body, json.loads(header)))[0],
                         guest(self.work, source)[0])

    def test_rejected_training_data(self):
        for bad in (FIXTURE, FIXTURE.replace("255", "0"), FIXTURE.split("test")[0]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                mine(self.work, [FIXTURE, bad], len)

    def test_os_replay(self):
        checks = {}
        for fn, inputs in cases():
            args = " ".join(map(str, inputs))
            checks.setdefault(fn.__name__, []).append(
                f"(assert (== (@{fn.__name__} {args}) {fn(*inputs)}))")
        n = sum(len(rows) for rows in checks.values())
        self.assertEqual(n, 896)
        tests = "\n".join(f"test check_{k}:(do {' '.join(v)})" for k, v in checks.items())

        def harness(code):
            return "!bf2 os_trial\n" + code + "\n" + tests

        enc = tiktoken.get_encoding("o200k_base")

        def count(text):
            return len(enc.encode_ordinary(text))

        models = ["astra", "sol"]
        answers = [(ROOT / "bench/os" / m / "answer.bfc").read_text().rstrip("\n") for m in models]
        ops, report = mine(self.work, answers, count, harness)
        report.update(scope="retrospective answer text only, shared dictionary charged once",
                      tokenizer=enc.name, operations=ops, assertions_per_program=n)
        self.assertTrue(ops)
        self.assertLess(report["encoded_with_library"], report["original"])
        self.assertEqual(report["encoded_with_library"], count(wire(ops)) +
                         sum(row["encoded"] for row in report["programs"]))
        for model, row, src in zip(models, report["programs"], answers):
            compact = encode(shorten(src), ops)
            transformed = harness(expand(compact, ops))
            self.assertEqual(guest(self.work, transformed)[1]["sha256"], row["sha256"])
            row.update(model=model, short_signature=count(shorten(src)), combined=count(compact))
            self.assertEqual(row["passed"], 6)
            self.assertEqual(row["proven"], 6)
        report["combined_with_library"] = count(wire(ops)) + sum(
            row["combined"] for row in report["programs"])
        # Apply the frozen dictionary unchanged to different answers to the same tasks.
        followup = []
        for model in models:
            src = (ROOT / "bench/os" / model / "short.bfc").read_text().rstrip("\n")
            data, row = guest(self.work, harness(src))
            prove_and_run(self.work, row)
            encoded = encode(src, ops)
            self.assertEqual(guest(self.work, harness(expand(encoded, ops)))[0], data)
            row.update(model=model, original=count(src), body=count(encoded),
                       standalone=count(wire(ops) + "\n" + encoded))
            followup.append(row)
        report["followup"] = dict(
            scope="signature follow-up answers, same tasks, excluded from mining",
            programs=followup, original=sum(row["original"] for row in followup),
            shared=count(wire(ops)) + sum(row["body"] for row in followup),
            standalone=sum(row["standalone"] for row in followup))
        path = ROOT / "target/bench/forms.json"
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(json.dumps(report, indent=2) + "\n")
        print(wire(report))


if __name__ == "__main__":
    unittest.main()
