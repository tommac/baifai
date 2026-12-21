"""Offline synthetic provider records only. No API, credentials or model calls."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import provider_usage as usage


def synthetic():
    plan = usage.canonical({
        "version": 1, "meter": "provider_usage", "model": "synthetic-fixture",
        "tokenizer": "synthetic", "context": "retained", "budget_tokens": 100,
        "controls_sha256": "a"*64, "tasks": ["build", "edit"], "seeds": [3],
        "arms": [{"id": a, "revision": "fixture-v1"} for a in ("A", "B")],
    }) + b"\n"
    calls, export, grades = [], [], []
    for arm, task, outcome, phases in [
        ("A", "build", "passed", ["generation", "repair"]),
        ("A", "edit", "failed", ["modification"]),
        ("B", "build", "passed", ["generation"]),
        ("B", "edit", "timeout", ["modification"]),
    ]:
        trial = dict(plan_sha256=usage.digest(plan), arm=arm, task=task, seed=3)
        ids = []
        for phase in phases:
            rid = f"PRIVATE-request-{len(calls)}"
            ids.append(rid)
            if phase == "repair":
                measured = dict(prompt_tokens=28, completion_tokens=12,
                                prompt_tokens_details={"cached_tokens": 5},
                                completion_tokens_details={"reasoning_tokens": 4})
            else:
                measured = dict(input_tokens=28, output_tokens=12,
                                input_tokens_details={"cached_tokens": 5},
                                output_tokens_details={"reasoning_tokens": 4})
            response = dict(id=f"PRIVATE-response-{len(calls)}", model="synthetic-fixture",
                            output="PRIVATE-answer", usage=dict(measured, total_tokens=40))
            calls.append(dict(trial, request_id=rid, phase=phase,
                              guide_tokens=3 if phase == "generation" else 0, response=response))
            export.append(dict(request_id=rid, model="synthetic-fixture", input_tokens=28,
                               output_tokens=12, total_tokens=40, cached_input_tokens=5,
                               reasoning_tokens=4))
        grades.append(dict(trial, request_ids=ids, outcome=outcome,
                           evidence={"synthetic": "PRIVATE-oracle"}))
    return plan, calls, list(reversed(export)), grades


class ProviderUsage(unittest.TestCase):
    def test_cli_scores_hidden_repair_failed_and_timed_out_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan, calls, export, grades = synthetic()
            paths = [root / name for name in ("plan", "calls", "export", "grades")]
            for path, data in zip(paths, (plan, *map(usage.canonical, [calls, export, grades]))):
                path.write_bytes(data)
            results = root / "results"
            cmd = [sys.executable, "-B", usage.__file__, *paths, "--results", results]
            scored = subprocess.run(cmd, capture_output=True)
            self.assertEqual(scored.returncode, 0, scored.stderr)
            self.assertNotIn(b"PRIVATE", scored.stdout + scored.stderr + results.read_bytes())
            report = json.loads(scored.stdout)
            self.assertEqual(report["usage_reconciliation"]["requests"], 5)
            self.assertFalse(report["usage_authenticated"])
            self.assertFalse(report["population_written"])
            a, b = report["arms"]["A"], report["arms"]["B"]
            self.assertEqual(a["tokens_per_success"], 120)
            self.assertEqual(a["tokens_on_unsolved"], 40)
            self.assertEqual(a["passed_without_repair"], 0)
            self.assertEqual(a["tokens_by_phase"]["repair"], 40)
            self.assertEqual(a["tokens_by_phase"]["learning"], 3)
            self.assertEqual(a["reasoning_tokens"], 12)
            self.assertEqual(a["cached_input_tokens"], 15)
            self.assertEqual(b["timeouts"], 1)
            self.assertEqual(b["tokens_per_success"], 80)

            # Scorer rejects an entire missing trial even if all three sources agree.
            paths[1].write_bytes(usage.canonical(calls[:-1]))
            paths[2].write_bytes(usage.canonical(export[1:]))
            paths[3].write_bytes(usage.canonical(grades[:-1]))
            bad = subprocess.run(cmd[:-2], capture_output=True)
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn(b"compare rejected", bad.stderr)
            self.assertNotIn(b"PRIVATE", bad.stdout + bad.stderr)

    def test_missing_extra_duplicate_and_reordered_records(self):
        source = synthetic()
        for index in (1, 2, 3):
            for delta in (-1, 1):
                with self.subTest(index=index, delta=delta):
                    records = copy.deepcopy(source)
                    if delta == -1:
                        records[index].pop()
                    else:
                        records[index].append(records[index][0])
                    with self.assertRaises(usage.Invalid):
                        usage.reconcile(*records)
        plan, calls, export, grades = source
        grades[0]["request_ids"].reverse()
        with self.assertRaises(usage.Invalid):
            usage.reconcile(plan, calls, export, grades)
        with self.assertRaises(usage.Invalid):
            usage.parse(b'{"request_id":"x","request_id":"y"}')

    def test_counts_must_agree_and_identifiers_must_be_unique(self):
        for index, path, bad in [
            (2, "phase", "learning"),
            (1, "response._request_id", "different"),
            (2, "model", "different"),
            (2, "total_tokens", 99),
            (2, "request_id", ""),
            (2, "input_tokens", 30),
            (2, "reasoning_tokens", 3),
            (2, "cached_input_tokens", True),
            (1, "guide_tokens", 29),
            (1, "response.id", "PRIVATE-response-1"),
            (1, "response.usage", None),
            (1, "response.usage.total_tokens", 444),
            (1, "response.usage.output_tokens", 12.0),
            (1, "response.usage.input_tokens_details.cached_tokens", -1),
            (1, "response.model", "different"),
            (3, "plan_sha256", "0"*64),
            (3, "outcome", "unknown"),
            (3, "evidence", {}),
        ]:
            with self.subTest(field=path):
                data = synthetic()
                obj = data[index][0]
                *keys, field = path.split(".")
                for key in keys:
                    obj = obj[key]
                obj[field] = bad
                with self.assertRaises(usage.Invalid):
                    usage.reconcile(*data)

    def test_missing_breakdowns_stay_unknown_and_private_evidence_is_bound(self):
        plan, calls, export, grades = synthetic()
        del calls[0]["response"]["usage"]["output_tokens_details"]
        del export[-1]["reasoning_tokens"]
        base = usage.reconcile(plan, calls, export, grades)
        self.assertNotIn("reasoning_tokens", base[0]["turns"][0])
        grades[0]["evidence"]["synthetic"] = "changed"
        changed = usage.reconcile(plan, calls, export, grades)
        self.assertNotEqual(base[0]["evidence_sha256"], changed[0]["evidence_sha256"])
        self.assertEqual(base[1:], changed[1:])
        with self.assertRaises(usage.Invalid):
            usage.reconcile(plan.rstrip(), calls, export, grades)


if __name__ == "__main__":
    unittest.main()
