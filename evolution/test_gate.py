"""Negative controls for budgets, candidate substitution, stale evidence and cold starts."""
import os
import copy
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import gate
from gate import HERE, ROOT, CLI, sha
from metrics import budget, first, read_os


class GateTests(unittest.TestCase):
    def setUp(self):
        self.live = json.loads((HERE / "population.json").read_text())

    def test_budget_is_strict(self):
        good = dict(manifest=1240, onboarding=43, os=815.5, discovery=499, guide=19,
                    compiler_bytes=262143, instructions=65)
        self.assertFalse(budget(good)["os"])
        for key in ("discovery", "guide", "compiler_bytes", "instructions"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                budget({**good, key: good[key]+1})

    def test_wrong_candidate(self):
        gate.validate(self.live, self.live)
        for change in ({"manifest_sha256": "0"*64}, {"genes": {}}, {"require_signed_receipts": False},
                       {"champion_strain_id": "other"}):
            with self.assertRaises(ValueError):
                gate.validate({**self.live, **change}, self.live)

    def test_base_ledger_anchor(self):
        with patch.dict(os.environ, BAIFAI_BASE_REVISION=gate.git(ROOT, "rev-parse", "HEAD")):
            gate.validate_parent(self.live)
            with self.assertRaises(ValueError):
                gate.validate_parent({**self.live, "trusted_root_pubkeys": {}})

    def test_unsigned_output_never_replaces_another_signed_ledger(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            signed = path / "signed.json"
            signed.write_text(json.dumps(self.live))
            before = signed.read_bytes()
            preview = path / "preview.json"
            subprocess.run([CLI, "evolve", "score", "--receipts", ROOT / "evolution/epochs/epoch-002/receipts",
                            "--population", signed, "--out", preview], check=True, capture_output=True)
            p = subprocess.run([CLI, "evolve", "recombine", "--population", preview,
                                "--out", signed, "--json"], capture_output=True)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn(b"E_UNSIGNED_UPDATE", p.stdout)
            self.assertEqual(signed.read_bytes(), before)

    def test_missing_or_wrong_prover(self):
        with patch.object(gate, "PROVER", ROOT), self.assertRaises(ValueError):
            gate.pinned_prover(ROOT / "target")

    def test_successive_audits_get_separate_build_directories(self):
        dirs = []
        def observe(*args):
            dirs.append((os.environ["BAIFAI_PROVER"], os.environ["BAIFAI_PROVER_TARGET"]))
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ), patch.object(
                gate, "command", side_effect=observe), patch.object(gate, "git", side_effect=[
                    gate.PIN, "f28d344a9043b2065dbf770e1c952e4b5a1267cc", ""]*2), patch.object(
                gate, "PROVER", ROOT), patch.object(gate.subprocess, "check_output",
                return_value=b""), patch.object(gate.subprocess, "run"):
            for n in range(2):
                work = Path(d) / str(n)
                work.mkdir()
                binary = gate.pinned_prover(work)
                self.assertEqual(binary, work / "prover-target/release/baifaiprover")
        self.assertEqual(len(set(x for x, y in dirs)), 2)
        self.assertEqual(len(set(y for x, y in dirs)), 2)

    def test_replay_must_match(self):
        trial = json.loads((ROOT / "bench/os/signature-results.json").read_text())
        self.assertEqual(len(read_os(trial)), 2)
        for field, broken in [("answer_sha256", ""), ("outcome", "failed"), ("repairs", 1)]:
            wrong = copy.deepcopy(trial)
            next(iter(wrong["models"].values()))[field] = broken
            with self.assertRaises(ValueError):
                read_os(wrong)

    def test_first_attempt_accounting(self):
        row = dict(id="example", fresh_context=True, prompt_sha256=sha(first.PROMPT.encode()),
                   answers=["a", "b"])
        trial = first.trial(row, len, lambda t: "verified" if t == "b" else "err")
        self.assertEqual(trial["tokens"], 2*len(first.PROMPT)+3+len(first.PLAN["repair"]+"err"))
        failed = first.trial({**row, "id": "failed"}, len, lambda t: "err")
        self.assertEqual(first.summary([trial, failed])["tokens_per_success"], 2*trial["tokens"])
        self.assertIsNone(first.summary([failed])["median"])
        with self.assertRaises(ValueError):
            first.trial(row, len, lambda _: "verified")
        with self.assertRaises(ValueError):
            first.trial({**row, "fresh_context": False}, len)
        self.assertFalse(first.trial({**row, "answers": ["x"*1001]}, len)["success"])

    def test_first_oracle_rejects_wrong_and_partial_answers(self):
        self.assertEqual(first.grade("fn adjust 2:(clamp (sadd $0 $1) 0 255)"), "verified")
        for answer in ("fn adjust 2:0", "fn adjust 2:(+ $0 $1)", "fn adjust", "test oracle:true"):
            self.assertNotEqual(first.grade(answer), "verified")

    def test_signing_and_auto_promotion_have_no_report_bypass(self):
        # No matching gate runner here. Even a plausible receipt cannot grant approval.
        with tempfile.TemporaryDirectory() as d:
            work = Path(d)
            (work / "genes").symlink_to(ROOT / "genes")
            (work / "evolution").mkdir()
            (work / "target/promotion").mkdir(parents=True)
            (work / "target/promotion/latest.json").write_text(json.dumps(dict(
                gate=dict(eligible=True, manifest_sha256=self.live["manifest_sha256"]))))
            pop = work / "evolution/population.json"
            pop.write_text(json.dumps(self.live))
            before = pop.read_bytes()
            # Real receipts, so that the command reaches its promotion check: it reads an empty folder as a file and stops earlier.
            shutil.copytree(ROOT / "evolution/epochs/epoch-002/receipts", work / "receipts")
            subprocess.run([CLI, "evolve", "keygen", "--out", "test.key.json"],
                           cwd=work, check=True, capture_output=True)
            key = ["--signing-key", "test.key.json"]
            for args in (["sign-manifest", *key, "--register-trusted-root"],
                         ["score", "--receipts", "receipts", "--auto-promote"],
                         ["score", "--receipts", "receipts", *key], ["recombine", *key]):
                p = subprocess.run([CLI, "evolve", *args, "--json"], cwd=work, capture_output=True)
                self.assertNotEqual(p.returncode, 0)
                self.assertIn(b"E_EVOLUTION_GATE", p.stdout, p.stdout)
                self.assertEqual(pop.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
