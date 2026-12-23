"""Negative controls: what the product loop must refuse, using the real BAIFAI policy."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import run

LEDGER = json.loads(run.LEDGER.read_text())


def product():
    """One need on `cost`, with a capped `steps` and a noisy timing."""
    return dict(
        source=["AGENTS.md"], check=[], observed={}, closed=[],
        metrics=dict(cost=dict(better="lower", **{"from": "guest"}),
                     steps=dict(better="lower", floor=2048, **{"from": "guest"}),
                     time=dict(better="lower", noise_ppm=200000, **{"from": "bench"})),
        needs=[dict(id="cheaper", metric="cost", bound=50, harm=1, evidence="e", change="c", bound_reason="r")],
        generations=[dict(n=1, admitted=True, reason="baseline", source_sha256="0" * 64, machine=run.machine(),
                          metrics=dict(cost=100, steps=1000, time=10))])


class ProductTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        run.OUT.mkdir(parents=True, exist_ok=True)

    def judge(self, values, passed=True, item=None):
        item = item or product()
        with patch.object(run, "run_checks", lambda p: passed), patch.object(run, "measure", lambda k, s: dict(values)):
            return run.judge("os", item, "cheaper", "", False), item

    def test_admits_only_a_measured_gain(self):
        good = dict(cost=80, steps=1000, time=10)
        entry, item = self.judge(good)
        self.assertEqual((entry["admitted"], entry["reason"]), (True, "improved_need_still_open"))
        self.assertEqual(len(item["needs"]), 1)
        entry, item = self.judge({**good, "cost": 50})
        self.assertEqual((entry["reason"], item["needs"], item["closed"]),
                         ("need_met", [], [dict(id="cheaper", generation=2)]))
        for change, reason in ((dict(cost=99.5), "no_measured_gain"), (dict(cost=120), "no_measured_gain"),
                               (dict(steps=1001), "another_metric_regressed"), (dict(steps=2049), "floor_broken"),
                               (dict(time=13), "another_metric_regressed")):
            with self.subTest(change=change):
                entry, item = self.judge({**good, **change})
                self.assertEqual((entry["admitted"], entry["reason"]), (False, reason))
                # The failure stays on record and the admitted revision does not move.
                self.assertEqual((item["generations"][-1], run.admitted(item)["n"]), (entry, 1))
        self.assertTrue(self.judge({**good, "time": 11.9})[0]["admitted"], "noise is not a regression")

    def test_failed_checks_are_recorded_without_numbers(self):
        entry, item = self.judge(dict(cost=1, steps=1, time=1), passed=False)
        self.assertEqual((entry["admitted"], entry["reason"], entry["metrics"]), (False, "checks_failed", {}))

    def test_refuses_a_second_verdict_and_an_unknown_need(self):
        item = product()
        self.judge(dict(cost=80, steps=1000, time=10), item=item)
        with self.assertRaisesRegex(ValueError, "already judged"):
            self.judge(dict(cost=10, steps=1000, time=10), item=item)
        item = product()
        item["needs"] = []
        with self.assertRaisesRegex(ValueError, "no open need"):
            self.judge(dict(cost=10, steps=1000, time=10), item=item)

    def test_timings_from_another_machine_do_not_count(self):
        item = product()
        item["needs"][0].update(metric="time", bound=5)
        item["generations"][0]["machine"] = "another machine"
        self.assertEqual(self.judge(dict(cost=100, steps=1000, time=1), item=item)[0]["reason"], "no_measured_gain")

    def test_next_step(self):
        item = product()
        item["generations"][0]["source_sha256"] = run.revision(item)
        step = lambda **v: run.status("os", item, dict(dict(cost=100, steps=1000), **v))["step"]
        self.assertEqual((step(), step(cost=50), step(steps=2049)), ("evolve", "hold", "repair"))
        item["needs"][0]["waits_on"] = dict(person="hardware")
        self.assertEqual(step(), "wait")
        item["generations"][0]["source_sha256"] = "0" * 64
        self.assertEqual(step(), "judge")

    def test_ledger_limits(self):
        run.validate(LEDGER)
        def broken(change, message):
            bad = copy.deepcopy(LEDGER)
            change(bad["products"]["os"])
            with self.assertRaisesRegex(ValueError, message):
                run.validate(bad)
        spare = LEDGER["products"]["os"]["needs"][0]
        broken(lambda p: p["needs"].extend(dict(spare, id=f"n{i}") for i in range(run.OPEN_NEEDS)), "close or drop")
        broken(lambda p: p["needs"].append(dict(spare)), "duplicate need")
        broken(lambda p: p["needs"][0].update(evidence=""), "idle-services")
        broken(lambda p: p["needs"][0].update(waits_on=dict(language="wire.never_proposed")), "not a recorded language")
        broken(lambda p: p["needs"][0].update(metric="beauty"), "idle-services")
        broken(lambda p: p["generations"].pop(0), "generation")

    def test_parallel_records_do_not_overwrite_each_other(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(run, "LEDGER", Path(folder, "ledger.json")):
            live = copy.deepcopy(LEDGER)
            live["products"]["database"]["scope"] = "written by another session"
            run.LEDGER.write_text(json.dumps(live))
            mine = dict(LEDGER["products"]["os"], scope="written here")
            run.save(dict(os=mine), LEDGER["products"])
            saved = json.loads(run.LEDGER.read_text())["products"]
            self.assertEqual((saved["os"]["scope"], saved["database"]["scope"]),
                             ("written here", "written by another session"))
            with self.assertRaisesRegex(ValueError, "changed in the ledger"):
                run.save(dict(os=mine), LEDGER["products"])


if __name__ == "__main__":
    unittest.main()
