#!/usr/bin/env python3
"""Comprehensive Zero-Rust Conformance, Soundness, Red-Team, Bindgen, Self-Hosting & Evolution Suite."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
BAIFAI = Path(os.environ.get("BAIFAI_TEST_BIN", ROOT / "target/release/baifai")).resolve()
GUEST = Path(os.environ.get("BAIFAI_COMPILER", ROOT / "target/baifai/rebuilt.bf")).resolve()


def run_baifai(*args: str, cwd: Path | None = None, check: bool = True, input_bytes: bytes | None = None):
    env = os.environ.copy()
    env["BAIFAI_COMPILER"] = str(GUEST)
    proc = subprocess.run(
        [str(BAIFAI), *args],
        cwd=str(cwd or ROOT),
        env=env,
        input=input_bytes,
        capture_output=True,
    )
    if check and proc.returncode != 0:
        raise AssertionError(
            f"baifai {' '.join(args)} failed (rc={proc.returncode}):\n"
            f"STDOUT: {proc.stdout.decode('utf-8', 'replace')}\n"
            f"STDERR: {proc.stderr.decode('utf-8', 'replace')}"
        )
    return proc


def run_json(*args: str, cwd: Path | None = None, expect_ok: bool = True) -> dict:
    proc = run_baifai("--json", *args, cwd=cwd, check=False)
    if expect_ok and proc.returncode != 0:
        raise AssertionError(
            f"expected success for baifai --json {' '.join(args)} (rc={proc.returncode}):\n"
            f"{proc.stdout.decode('utf-8', 'replace')}\n{proc.stderr.decode('utf-8', 'replace')}"
        )
    if not expect_ok and proc.returncode == 0:
        raise AssertionError(f"expected failure for baifai --json {' '.join(args)}, but got rc=0:\n{proc.stdout.decode()}")
    return json.loads(proc.stdout.decode("utf-8"))


class BaifaiZeroRustSuite(unittest.TestCase):
    def test_01_constitutional_zero_rust_and_shim_bounds(self):
        shim = ROOT / "runtime/baifai_shim.c"
        self.assertTrue(shim.is_file())
        lines = shim.read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(lines), 250, f"runtime/baifai_shim.c has {len(lines)} lines (> 250)")

        if os.environ.get("BAIFAI_ALLOW_PRE_CUTOVER_RUST") != "1":
            allowed_frozen = {
                "bench/answers/rust.rs",
                "bench/os/astra/answer.rs",
                "bench/os/sol/answer.rs",
            }
            forbidden = []
            for p in ROOT.rglob("*"):
                rel = p.relative_to(ROOT).as_posix()
                if rel.startswith((".git/", ".claude/", "target/")) or rel in allowed_frozen:
                    continue
                if p.is_file() and (p.suffix == ".rs" or p.name in ("Cargo.toml", "Cargo.lock", "build.rs")):
                    forbidden.append(rel)
            self.assertEqual(forbidden, [], f"Forbidden Rust/Cargo files remain in repository: {forbidden}")

    def test_02_documentation_schemas_and_wire_roundtrips(self):
        schema = json.loads(run_baifai("schema").stdout.decode("utf-8"))
        doc_schema = json.loads((ROOT / "docs/language.json").read_text(encoding="utf-8"))
        self.assertEqual(schema, doc_schema)

        compact_idx = json.loads(run_baifai("schema", "--compact").stdout.decode("utf-8"))
        doc_disc = json.loads((ROOT / "docs/discovery.json").read_text(encoding="utf-8"))
        self.assertEqual(compact_idx, doc_disc)

        g_first = run_json("schema", "--guide", "first")
        self.assertEqual(g_first["guide"], "fn f 2:(sadd $0 $1) clamp")
        self.assertEqual(g_first["bytes"], 25)
        for prof in ("first", "int", "adt", "total", "core", "game", "bitstruct", "verify", "meta"):
            gp = run_json("schema", "--guide", prof)
            self.assertTrue(gp["derived_from_schema"])
            self.assertGreater(len(gp["guide"]), 10)

        with tempfile.TemporaryDirectory() as d:
            dp = Path(d)
            for name in ("core", "io", "holes", "raytracer", "selfhost"):
                orig = (ROOT / f"examples/{name}.bf").read_bytes()
                out_bf = dp / f"{name}.bf"
                extra = ["--allow-partial"] if name == "holes" else []
                run_json("assemble", str(ROOT / f"examples/{name}.wire.json"), str(out_bf), "--no-cache", *extra)
                self.assertEqual(out_bf.read_bytes(), orig, f"wire reassembly mismatch on {name}")

                src_json = run_baifai("inspect", str(ROOT / f"examples/{name}.bf"), "--source", "--no-cache").stdout
                src_file = dp / f"{name}.src.json"
                re_bf = dp / f"{name}.re.bf"
                src_file.write_bytes(src_json)
                run_json("assemble", str(src_file), str(re_bf), "--no-cache", *extra)
                self.assertEqual(re_bf.read_bytes(), orig, f"inspect --source roundtrip mismatch on {name}")

    def test_03_compiler_static_checks_scc_and_vm_execution(self):
        core_run = run_json("run", str(ROOT / "examples/core.bf"), "--no-cache")
        self.assertTrue(core_run["success"])
        self.assertEqual(len(core_run["tests"]), 2)

        io_deny = run_json("run", str(ROOT / "examples/io.bf"), "--no-cache", expect_ok=False)
        self.assertEqual(io_deny["tests"][0]["diagnostic"]["code"], "E_CAPABILITY")

        io_ok = run_json("run", str(ROOT / "examples/io.bf"), "--allow-io", "--no-cache")
        self.assertTrue(io_ok["success"])
        self.assertEqual(io_ok["tests"][0]["output"], "hello swarm\n1700000000\n")

        with tempfile.TemporaryDirectory() as d:
            dp = Path(d)
            m1 = {
                "ir_version": 2,
                "name": "m1",
                "declarations": [{
                    "k": "fn", "bind": "alpha.one", "in": ["i64", "i64"], "out": "i64",
                    "body": {"b": [{"t": ["ret", "%1"], "i": [[0, "add", "$0", "$1"], [1, "mul", "%0", 2]]}]}
                }],
            }
            m2 = {
                "ir_version": 2,
                "name": "m2",
                "declarations": [{
                    "k": "fn", "bind": "other.two", "in": ["i64", "i64"], "out": "i64",
                    "body": {"b": [{"t": ["ret", "%99"], "i": [[42, "add", "$0", "$1"], [99, "mul", "%42", 2]]}]}
                }],
            }
            (dp / "m1.json").write_text(json.dumps(m1))
            (dp / "m2.json").write_text(json.dumps(m2))
            run_json("assemble", str(dp / "m1.json"), str(dp / "m1.bf"), "--no-cache")
            run_json("assemble", str(dp / "m2.json"), str(dp / "m2.bf"), "--no-cache")
            g1 = json.loads(run_baifai("graph", str(dp / "m1.bf")).stdout)
            g2 = json.loads(run_baifai("graph", str(dp / "m2.bf")).stdout)
            self.assertEqual(g1["aliases"]["alpha.one"], g2["aliases"]["other.two"])

            even_decl = {
                "k": "fn", "bind": "even", "in": ["i64"], "out": "bool",
                "dec": {"b": [{"t": ["ret", "$0"]}]},
                "body": {"b": [
                    {"i": [[0, "eq", "$0", 0]], "t": ["br", "%0", [1], [2]]},
                    {"t": ["ret", True]},
                    {"i": [[1, "sub", "$0", 1], [2, "call", "@odd", "%1"]], "t": ["ret", "%2"]},
                ]},
            }
            odd_decl = {
                "k": "fn", "bind": "odd", "in": ["i64"], "out": "bool",
                "dec": {"b": [{"t": ["ret", "$0"]}]},
                "body": {"b": [
                    {"i": [[0, "eq", "$0", 0]], "t": ["br", "%0", [1], [2]]},
                    {"t": ["ret", False]},
                    {"i": [[1, "sub", "$0", 1], [2, "call", "@even", "%1"]], "t": ["ret", "%2"]},
                ]},
            }
            (dp / "scc_ab.json").write_text(json.dumps({"ir_version": 2, "name": "scc", "declarations": [even_decl, odd_decl]}))
            (dp / "scc_ba.json").write_text(json.dumps({"ir_version": 2, "name": "scc", "declarations": [odd_decl, even_decl]}))
            r_ab = run_json("assemble", str(dp / "scc_ab.json"), str(dp / "scc_ab.bf"), "--no-cache")
            r_ba = run_json("assemble", str(dp / "scc_ba.json"), str(dp / "scc_ba.bf"), "--no-cache")
            self.assertEqual(r_ab["program_id"], r_ba["program_id"])
            self.assertEqual((dp / "scc_ab.bf").read_bytes(), (dp / "scc_ba.bf").read_bytes())

            dom_bad = {
                "ir_version": 2, "name": "dom_bad",
                "declarations": [{
                    "k": "fn", "bind": "bad_dom", "in": ["bool"], "out": "i64",
                    "body": {"b": [
                        {"t": ["br", "$0", [1], [2]]},
                        {"i": [[1, "add", 10, 20]], "t": ["jmp", [3]]},
                        {"t": ["jmp", [3]]},
                        {"t": ["ret", "%1"]},
                    ]},
                }],
            }
            (dp / "dom.json").write_text(json.dumps(dom_bad))
            dom_err = run_json("assemble", str(dp / "dom.json"), str(dp / "dom.bf"), "--no-cache", expect_ok=False)
            self.assertEqual(dom_err["diagnostics"][0]["code"], "E_DOMINANCE")

            batched = {
                "ir_version": 2, "name": "batched",
                "declarations": [
                    {
                        "k": "fn", "bind": "non_exhaustive", "in": [{"sum": ["unit", "i64", "bool"]}], "out": "i64",
                        "body": {"b": [
                            {"t": ["match", "$0", [[1], [2]]]},
                            {"p": ["unit"], "t": ["ret", 0]},
                            {"p": ["i64"], "t": ["ret", "^0"]},
                        ]},
                    },
                    {
                        "k": "fn", "bind": "inf", "in": ["i64"], "out": "i64",
                        "body": {"b": [{"i": [[0, "call_self", "$0"]], "t": ["ret", "%0"]}]},
                    },
                ],
            }
            (dp / "batched.json").write_text(json.dumps(batched))
            b_err = run_json("assemble", str(dp / "batched.json"), str(dp / "batched.bf"), "--no-cache", expect_ok=False)
            codes = {d["code"] for d in b_err["diagnostics"]}
            self.assertIn("E_MATCH_EXHAUSTIVE", codes)
            self.assertIn("E_DIVERGE", codes)

    def test_04_verifier_proof_soundness_and_typed_holes(self):
        with tempfile.TemporaryDirectory() as d:
            dp = Path(d)
            # 1. Soundness traps: boolean block arg swap, pre-condition trap, nested pre-condition
            for idx, (src, expected_code) in enumerate([
                (
                    "module swap\nfn bad (i) -> i = (cfg (b0 () (jmp (b1 false true))) (b1 (b b) (jmp (b2 ^1 ^0))) (b2 (b b) (br ^1 b3 b4)) (b3 () (ret $0)) (b4 () (trap bad)))\n",
                    "E_TRAP",
                ),
                (
                    "module pre_trap\nfn bad (i) -> i ? (& (== $0 1) (== (/ 1 $0) 1)) = $0\n",
                    "E_DIV_ZERO",
                ),
                (
                    "module nested\nfn guard (i) -> b ? (> $0 0) = true\nfn bad (i) -> i ? (@guard $0) = $0\n",
                    "E_PRECONDITION",
                ),
            ]):
                f = dp / f"s_{idx}.bfc"
                f.write_text(src)
                err = run_json("build-total", str(f), str(dp / f"s_{idx}.bf"), "--no-cache", expect_ok=False)
                self.assertTrue(
                    any(expected_code in json.dumps(d) or d["code"] == "E_COUNTEREXAMPLE" for d in err["diagnostics"]),
                    f"case {idx} expected {expected_code}, got {err}",
                )

            # 2. Good guarded division + SMT-LIB2 emission
            good_f = dp / "good.bfc"
            good_f.write_text("module guarded\nfn ok_div (i) -> i ? (> $0 0) = (/ 1 $0)\n")
            bt = run_json("build-total", str(good_f), str(dp / "good.bf"), "--no-cache")
            self.assertTrue(bt["total_proven"])
            smt = run_json("verify", str(dp / "good.bf"), "--emit-smt2", "--no-cache")
            self.assertTrue(smt["success"])
            self.assertIn("(set-logic QF_BV)", smt["smt2"]["ok_div"])

            # 3. Typed holes briefs and live witness on --allow-partial
            holes_info = json.loads(run_baifai("holes", str(ROOT / "examples/holes.bf"), "--no-cache").stdout)
            self.assertTrue(holes_info["partial"])
            self.assertGreaterEqual(len(holes_info["holes"]), 1)

            blocked = run_json("run", str(ROOT / "examples/holes.bf"), "--no-cache", expect_ok=False)
            self.assertEqual(blocked["tests"][0]["diagnostic"]["code"], "E_PARTIAL_MODULE")

            partial_run = run_json("run", str(ROOT / "examples/holes.bf"), "--allow-partial", "--no-cache", expect_ok=False)
            hole_diags = [t["diagnostic"]["code"] for t in partial_run["tests"] if t.get("diagnostic")]
            self.assertIn("E_HOLE_REACHED", hole_diags)

    def test_05_binary_integrity_commuting_cas_patches_and_serve_daemon(self):
        with tempfile.TemporaryDirectory() as d:
            dp = Path(d)
            raw = bytearray((ROOT / "examples/core.bf").read_bytes())
            corrupt = bytearray(raw)
            corrupt[-1] ^= 0x01
            (dp / "corrupt.bf").write_bytes(bytes(corrupt))
            c_err = run_json("check", str(dp / "corrupt.bf"), "--no-cache", expect_ok=False)
            self.assertEqual(c_err["diagnostics"][0]["code"], "E_MODULE_INTEGRITY")

            (dp / "short.bf").write_bytes(bytes(raw[:-1]))
            s_err = run_json("check", str(dp / "short.bf"), "--no-cache", expect_ok=False)
            self.assertEqual(s_err["diagnostics"][0]["code"], "E_MODULE_LENGTH")

            v1 = bytearray(raw)
            v1[7] = 1
            (dp / "v1.bf").write_bytes(bytes(v1))
            v_err = run_json("check", str(dp / "v1.bf"), "--no-cache", expect_ok=False)
            self.assertEqual(v_err["diagnostics"][0]["code"], "E_MODULE_VERSION")

            # Documented hole fill patch + commit
            filled_bf = dp / "filled.bf"
            p_res = run_json(
                "commit",
                str(ROOT / "examples/holes.bf"),
                str(ROOT / "examples/fill-factorial-hole.patch.json"),
                str(filled_bf),
                "--verify",
                "--run-affected",
                "--no-cache",
            )
            self.assertTrue(p_res["success"])
            self.assertEqual(p_res["status"], "complete")

            # Stateful `baifai serve` JSON-RPC tournament
            tournament_mod = {
                "ir_version": 2,
                "name": "tournament",
                "declarations": [
                    {
                        "k": "fn", "bind": "inc_bounded", "in": ["i64"], "out": "i64",
                        "pre": {"b": [{"i": [[0, "ge", "$0", 0], [1, "le", "$0", 100], [2, "and", "%0", "%1"]], "t": ["ret", "%2"]}]},
                        "post": {"b": [{"i": [[0, "gt", "$ret", "$0"]], "t": ["ret", "%0"]}]},
                        "body": {"b": [{"i": [[0, "hole", 0, "i64", "$0"]], "t": ["ret", "%0"]}]},
                    },
                    {
                        "k": "test", "bind": "test.inc",
                        "body": {"b": [{"i": [[0, "call", "@inc_bounded", 10], [1, "eq", "%0", 11], [2, "assert", "%1"]], "t": ["ret", None]}]},
                    },
                ],
            }
            cand_bad = {"operations": [{"op": "fill_hole", "target": "inc_bounded", "hole_id": 0, "insts": [], "result": True}]}
            cand_good = {"operations": [{"op": "fill_hole", "target": "inc_bounded", "hole_id": 0, "insts": [[50, "add", "$0", 1]], "result": "%50"}]}
            rpc_lines = "\n".join([
                json.dumps({"id": 1, "method": "assemble", "params": {"workspace": "main", "module": tournament_mod}}),
                json.dumps({"id": 2, "method": "fork", "params": {"from": "main", "to": "branch_a"}}),
                json.dumps({"id": 3, "method": "eval_candidates", "params": {"workspace": "branch_a", "require_proven": True, "candidates": [cand_bad, cand_good]}}),
            ]) + "\n"
            srv = run_baifai("serve", input_bytes=rpc_lines.encode("utf-8"))
            resps = [json.loads(ln) for ln in srv.stdout.decode("utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(resps), 3)
            self.assertTrue(resps[0]["ok"])
            self.assertTrue(resps[1]["ok"])
            self.assertTrue(resps[2]["ok"])
            self.assertEqual(resps[2]["result"]["best_candidate_index"], 1)

    def test_06_self_build_pooled_types_and_sentinel_preservation(self):
        with tempfile.TemporaryDirectory() as d:
            dp = Path(d)
            sentinel = dp / "sentinel.bf"
            sentinel.write_bytes(b"last good build")
            run_json(
                "self-build",
                "--compiler",
                str(ROOT / "examples/selfhost.bf"),
                str(ROOT / "examples/holes.wire.json"),
                str(sentinel),
                expect_ok=False,
            )
            self.assertEqual(sentinel.read_bytes(), b"last good build")

            pooled = {
                "ir_version": 2,
                "name": "novel",
                "type_pool": [{"list": "i64"}, {"sum": ["unit", "str"]}],
                "declarations": [{
                    "k": "fn", "bind": "make", "in": [{"tuple": [0, 1]}], "out": 0, "eff": [],
                    "body": {"b": [{"p": [], "i": [[0, "list_of", "i64", 0, 1, 999], [1, "map_new", "str", 0], [2, "inj", 0, 1, None]], "t": ["ret", "%0"]}]},
                }],
            }
            (dp / "pooled.json").write_text(json.dumps(pooled))
            sb = run_json("self-build", str(dp / "pooled.json"), str(dp / "pooled.bf"), "--compiler", str(GUEST), "--cross-check")
            self.assertTrue(sb["cross_checked"])

    def test_07_compact_bfc_bitstructs_delimiter_repair_and_decompiler(self):
        with tempfile.TemporaryDirectory() as d:
            dp = Path(d)
            cmp_rep = run_json("compact", str(ROOT / "examples/core.bf"), "--out", str(dp / "core.bfc"), "--no-cache")
            self.assertTrue(cmp_rep["success"])
            self.assertGreater(cmp_rep["token_reduction_vs_v2_pct"], 25.0)
            run_json("assemble", str(dp / "core.bfc"), str(dp / "core_re.bf"), "--no-cache")
            self.assertEqual(
                run_json("check", str(dp / "core_re.bf"), "--no-cache")["program_id"],
                cmp_rep["program_id"],
            )

            # Delimiter repair pins source_sha256, byte, and ")"
            bad = b'!bf2 x ; ))\r\nfn f(S)->I:(case $0 ("\xc3\xa9\\")" 2) (_ (if true 1 0)))) ; ))\r\n'
            (dp / "bad.bfc").write_bytes(bad)
            err = run_json("assemble", str(dp / "bad.bfc"), str(dp / "bad.bf"), "--no-cache", expect_ok=False)
            det = err["diagnostics"][0]["details"]
            self.assertEqual(err["diagnostics"][0]["code"], "E_COMPACT_SYNTAX")
            self.assertEqual(det["repair"]["source_sha256"], hashlib.sha256(bad).hexdigest())
            self.assertEqual(det["repair"]["delete"], ")")

    def test_08_bf2p_bindgen_and_app_build(self):
        with tempfile.TemporaryDirectory() as d:
            dp = Path(d)
            demo = """!bf2p demo_app
!rec Pair(a:I b:I)
!fn app_eval(I I)->I
  %p = (mk Pair $0 $1)
  ret sadd %p.a %p.b
!fn app_title()->S
  ret "Zero-Rust 4K Demo"
!fn app_default_resolution()->(* I I)
  ret (tup 3840 2160)
!fn app_ui_css()->S
  ret "body{margin:0}"
!fn app_vertex_shader()->S
  ret "void main(){}"
!fn app_fragment_shader()->S
  ret "void main(){}"
!fn app_key_scene_count()->I
  ret 1
!fn app_key_scene_preset(I)->(* S S I I I I I B I I)
  ret (tup "1" "Main" 0 0 0 0 0 false 0 0)
!test check_eval
  req == (@app_eval 19 23) 42
"""
            entry = dp / "demo_app.bfp"
            entry.write_text(demo, encoding="utf-8")
            out_dir = dp / "out"
            rep = run_json("app-build", str(entry), str(out_dir))
            self.assertTrue(rep["success"])
            self.assertTrue(Path(rep["app_4k_html"]).is_file())
            self.assertTrue((out_dir / "gen/ktr_guest.c").is_file())
            self.assertTrue((out_dir / "gen/ktr_guest.mjs").is_file())
            self.assertTrue((out_dir / "gen/ktr_guest.go").is_file())
            self.assertTrue((out_dir / "gen/ktr_shader.wgsl").is_file())

    def test_09_evolution_governance_benchmarks_and_tier1_meta(self):
        vm = run_json("evolve", "verify-manifest")
        self.assertTrue(vm["verified"])
        self.assertEqual(vm["pinned_genes_verified"], 6)

        mv = run_json("evolve", "meta", "verify")
        self.assertTrue(mv["verified"])
        self.assertEqual(
            mv["capsules_verified"],
            ["guide_profiles", "mcp_discovery", "study_scope", "tax_and_triage"],
        )

        mb = run_json("evolve", "meta", "backlog")
        self.assertGreaterEqual(mb["total_items"], 6)

        cmp_mcp = run_json(
            "evolve",
            "compare",
            str(ROOT / "evolution/studies/mcp-discovery-v2/plan.json"),
            str(ROOT / "evolution/studies/mcp-discovery-v2/results.json"),
            "--population",
            str(ROOT / "evolution/population.json"),
        )
        self.assertEqual(cmp_mcp["comparisons"]["candidate_mcp_discovery_v2"]["wins"], 6)
        self.assertEqual(cmp_mcp["comparisons"]["candidate_mcp_discovery_v2"]["losses"], 0)

        if os.environ.get("BAIFAI_ALLOW_PRE_CUTOVER_RUST") != "1":
            qa = run_json("evolve", "quarantine")
            self.assertTrue(qa["passed"])
            self.assertTrue(qa["zero_rust_enforced"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
