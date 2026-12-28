"""History and apples-to-apples comparison checks for the rebuild hook."""
import contextlib
import importlib.util
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import after_build as build
from scorecard import compare, controls
import without_rust


class Comparisons(unittest.TestCase):
    def setUp(self):
        self.card = dict(metrics=dict(manifest=100, compiler_bytes=100, os=100, first_cost=100),
                         controls=dict(os="a", first="b"), successes=2,
                         tokenizer="o200k_base", tokenizer_version="0.12.0", meter="visible_text")

    def test_deltas_and_missing_results(self):
        updated = dict(self.card, metrics=dict(manifest=110, compiler_bytes=90, os=100, first_cost=None))
        rows = compare(self.card, updated)
        self.assertEqual(rows["manifest"]["status"], "regressed")
        self.assertEqual(rows["manifest"]["delta"], 10)
        self.assertEqual(rows["compiler_bytes"]["status"], "improved")
        self.assertEqual(rows["compiler_bytes"]["delta"], -10)
        self.assertEqual(rows["os"]["status"], "unchanged")
        self.assertIsNone(rows["first_cost"]["delta"])

    def test_changed_meter_or_workload(self):
        for change in (dict(meter="provider_usage"), dict(tokenizer="cl100k_base"),
                       dict(tokenizer_version="other"), dict(controls={"os": "new"})):
            rows = compare(self.card, dict(self.card, **change))
            self.assertEqual(rows["os"]["status"], "unpaired")
            self.assertIsNone(rows["os"]["delta"])
            self.assertEqual(rows["compiler_bytes"]["status"], "unchanged")
        self.assertIsNone(compare(self.card, dict(self.card, successes=1))["first_cost"]["delta"])

    def test_trial_and_training_inputs(self):
        cold = dict(runs=[dict(id="a", success=True), dict(id="b", success=False)])
        original = controls(str, cold, ["a.json", "b.json"])
        cold["runs"].reverse()
        self.assertEqual(original, controls(str, cold, ["b.json", "a.json"]))
        cold["runs"][0]["success"], cold["runs"][1]["success"] = True, False
        other = controls(lambda p: "different" if p.endswith("answer.bfc") else p, cold,
                         ["a.json", "b.json"])
        self.assertNotEqual(original["first"], other["first"])
        self.assertNotEqual(original["dictionary"], other["dictionary"])
        self.assertEqual(original["os"], other["os"])


class WithoutRust(unittest.TestCase):
    def test_every_recorded_script_gets_the_other_command(self):
        def commands(module):
            return [value for value in vars(module).values() if value in (without_rust.RUST, without_rust.PURE)]
        for script in ("first", "pilot", "os/replay", "verified/replay"):
            path = without_rust.ROOT / "bench" / f"{script}.py"
            spec = importlib.util.spec_from_file_location("recorded_" + script.replace("/", "_"), path)
            module = importlib.util.module_from_spec(spec)
            with patch.object(sys, "path", [str(path.parent), *sys.path]):
                spec.loader.exec_module(module)
            self.assertEqual(commands(module), [without_rust.RUST], script)
            without_rust.replace([module])
            self.assertEqual(commands(module), [without_rust.PURE], script)


class History(unittest.TestCase):
    def test_partial_and_failed_replay_preserve_complete_baseline(self):
        def simulate(row, log, goals):
            row["metrics"]["compiler_bytes"] = 100
            if "fail" in goals:
                raise ValueError("guest mismatch")
            if "partial" in goals:
                row["skipped"].append("proof pilot")

        with tempfile.TemporaryDirectory(dir=build.OUT) as tmp, patch.object(
                build, "HISTORY", Path(tmp)), patch.object(build, "measure", simulate), patch.object(
                build, "release", return_value=None), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            latest, full = Path(tmp, "latest.json"), Path(tmp, "latest-complete.json")
            build.main(set())
            baseline = build.load(full)
            self.assertFalse(baseline["comparisons"])
            build.main({"partial"})
            self.assertEqual(build.load(latest)["status"], "partial")
            with self.assertRaisesRegex(ValueError, "guest mismatch"):
                build.main({"fail"})
            self.assertEqual(build.load(latest)["status"], "partial")
            self.assertEqual(build.load(full), baseline)
            build.main(set())
            self.assertEqual(build.load(latest)["comparisons"]["previous"]["run"], baseline["run"])
            archived = [build.load(p) for p in Path(tmp).glob("*/report.json")]
            self.assertCountEqual([r["status"] for r in archived], ["passed", "partial", "failed", "passed"])

    def test_minimal_build_and_strict_mode(self):
        with patch.object(build, "guest_workload", return_value={"compiler_bytes": 10}), patch.object(
                build, "has_lean", return_value=False), patch.object(build.shutil, "which", return_value=None), \
                patch.object(build, "encodings_ready", return_value=False), patch.object(
                build.subprocess, "run") as runner:
            report = dict(guest_sha256="new", metrics={}, skipped=[], passed=[])
            build.measure(report, io.StringIO(), set())
            self.assertEqual(report["metrics"], {"compiler_bytes": 10})
            self.assertEqual(len(report["skipped"]), 4)
            self.assertIn("--check-only", runner.call_args.args[0])
            with self.assertRaisesRegex(ValueError, "incomplete required replay"):
                build.measure(report, io.StringIO(), {"bench-all"})


if __name__ == "__main__":
    unittest.main()
