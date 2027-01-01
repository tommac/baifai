"""Safety of a recursive list walk. No claim about the returned file map."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from guarantees import digest, require, scope
from self_proof_lean import VERSION
from self_proof_list_helpers import check_linked_list_helpers

SOURCE = Path(__file__).resolve().parents[1] / "compiler/compiler.bf2.json"
NAME = "vm.fs_without"


def check_list_walk(cli, guest, root, module, lean):
    def run(*args, reject=False):
        done = subprocess.run([cli, *args, "--json", "--full"], text=True, stdout=subprocess.PIPE,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest)), timeout=60)
        reply = json.loads(done.stdout)
        require(done.returncode == int(reject) and not reply.get("omitted"), (args, str(reply)[:700]))
        return reply

    src, image = (root / ("list-walk" + ext) for ext in (".bfc", ".bf"))
    src.write_text(TESTS)
    proof = run("build-total", src, image, "--link", guest)
    built = proof["guest"]
    require(proof["success"] and proof["total_proven"] and proof["proof_scope"] == scope(image, guest)
            and not proof["diagnostics"] and built["cross_checked"] and built["compiler_sha256"] == digest(guest),
            "missing list walk proof")
    view = run("inspect", image)
    original, = [n for n in module["declarations"] if n["bind"] == NAME]
    fn, = [n for n in view["declarations"] if n.get("bind") == NAME]
    report, = [r for r in proof["verification"] if r["alias"] == NAME]
    cert = report["certificate"]
    require(report["node_id"] == original["node_id"] and cert["status"] == "proven"
            and fn.pop("cert") == dict(cert, status="claimed", verdict="proven")
            and json.dumps(fn, sort_keys=True) == json.dumps(original, sort_keys=True), NAME)
    tested = run("run", image, "--no-cache")
    rows = tested["tests"]
    require(view["program_id"] == built["program_id"] == proof["program_id"] == tested["program_id"]
            and not view["partial"] and tested["success"] and len(rows) == 5
            and {r["name"] for r in rows} == {"empty", "skipped", "suffix", "low", "high"}
            and all(r["status"] == "passed" for r in rows), "list walk tests")

    source = json.loads(SOURCE.read_bytes())
    walk, = [f for f in source["declarations"] if f["bind"] == NAME]
    controls = {}
    for change in ("same", "far", "otherIndex", "growing", "ascending", "absent", "unsafe"):
        candidate = deepcopy(walk)
        bs = candidate["body"]["b"]
        if change in ("same", "far"):
            bs[2]["i"][1][-1] = 0 if change == "same" else 2
        elif change == "otherIndex":
            bs[0]["i"][0][-1] = 0
        elif change == "growing":
            bs[8]["i"].insert(1, [14, "list_push", "$2", "$1"])
            bs[8]["i"][2][4] = "%14"
        elif change == "ascending":
            candidate["dec"]["b"][0]["i"][1][1] = "wadd"
        elif change == "absent":
            bs[1]["i"].extend([[14, "wadd", "$3", 1], [15, "call_self", "$0", "$1", "$2", "%14", "$4"]])
            bs[1]["t"] = ["ret", "%15"]
        else:
            bs[1]["i"].append([14, "div", 1, 0])
        wire, raw, strict = (root / ("walk-" + change + ext) for ext in (".wire.json", ".bf", ".strict.bf"))
        data = dict(name="walk", ir_version=2, type_pool=source["type_pool"], declarations=[candidate])
        wire.write_text(json.dumps(data))
        failed = run("build-total", wire, strict, reject=True)
        diag, = failed["diagnostics"]
        require(not strict.exists() and not failed.get("total_proven") and not failed["success"]
                and "proof_scope" not in failed and diag["code"] in ("E_COUNTEREXAMPLE", "E_TOTAL_UNPROVEN")
                and "overruled_proof" not in diag["details"], (change, diag))
        # Keep test failures separate from the verifier refusal above.
        index = int(change in ("otherIndex", "absent", "unsafe"))
        ins = [[0, "map_new", "str", "bytes"], [1, "const_str", "a"], [2, "list_of", "str", "%1"],
               [3, "call", "@" + NAME, "%0", "%1", "%2", index, "%0"], [4, "eq", "%3", "%0"], [5, "assert", "%4"]]
        data["declarations"].append({"k": "test", "bind": "witness", "eff": [], "in": [], "out": "unit",
                                     "body": {"b": [dict(p=[], i=ins, t=["ret", "%5"])]}})
        wire.write_text(json.dumps(data))
        plain = run("self-build", wire, raw, "--compiler", guest, "--cross-check")
        replay = run("run", raw, "--no-cache", reject=True)
        witness, = replay["tests"]
        d = witness["diagnostic"]
        require(plain["cross_checked"] and plain["compiler_sha256"] == digest(guest)
                and plain["sha256"] == digest(raw) and plain["wire_sha256"] == digest(wire)
                and plain["program_id"] == replay["program_id"] and witness["status"] == "failed"
                and d["alias"] == NAME and d["code"] in (("E_DIV_ZERO",) if change == "unsafe" else
                                                        ("E_DEC_NOT_DECREASING", "E_DEC_NEGATIVE")), (change, d))
        controls[change] = dict(refusal=diag["code"], trap=d["code"], index=index)
    kernel = None
    if lean:
        script = root / "ListBounds.lean"
        script.write_text(LEMMA)
        done = subprocess.run(["lean", "+" + VERSION, script.name], cwd=root,
                              env=dict(os.environ, LEAN_PATH=str(root)), text=True, timeout=60,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        require(done.returncode == 0 and done.stdout.strip() ==
                "'listDescent' depends on axioms: [propext, Classical.choice, Quot.sound]", done.stdout)
        kernel = dict(version=VERSION, test_sha256=digest(script), property="successful_read_implies_rank_descent",
                      helpers=check_linked_list_helpers(run, cli, guest, root))
    return dict(node_id=report["node_id"], proof_scope=proof["proof_scope"], solver=cert["solver"],
                tests=len(rows), controls=controls, kernel=kernel, harness_sha256=digest(Path(__file__)))


TESTS = """
!bf2 walk
!use "rebuilt.bf" (@vm.fs_without)
test empty:(assert (== (@vm.fs_without (map_new S Bytes) "" (list_new S) 0 (map_new S Bytes)) (map_new S Bytes)))
test skipped:(assert (== (@vm.fs_without (map_new S Bytes) "a" (list S "a") 0 (map_new S Bytes)) (map_new S Bytes)))
test suffix:(let ((m (map_put (map_put (map_new S Bytes) "a" b"01") "b" b"02")))
  (assert (== (@vm.fs_without m "x" (list S "a" "b") 1 (map_new S Bytes)) (map_put (map_new S Bytes) "b" b"02"))))
test low:(assert (== (@vm.fs_without (map_new S Bytes) "" (list S "a") -9223372036854775808 (map_new S Bytes)) (map_new S Bytes)))
test high:(assert (== (@vm.fs_without (map_new S Bytes) "" (list S "a") 9223372036854775807 (map_new S Bytes)) (map_new S Bytes)))
"""
LEMMA = """
def wrap (x : Int) : Int :=
  (x + 9223372036854775808) % 18446744073709551616 - 9223372036854775808

theorem inRange {x : Int} (a : 0 ≤ x) (b : x ≤ 9223372036854775807) :
    wrap x = x := by
  unfold wrap
  rw [Int.emod_eq_of_lt (by omega) (by omega)]
  omega

theorem listDescent (n i : Int) (fits : n ≤ 9223372036854775807) (hit : 0 ≤ i ∧ i < n) :
    0 ≤ wrap (n - wrap (i + 1)) ∧ wrap (n - wrap (i + 1)) < wrap (n - i) := by
  rw [inRange (x := i+1) (by omega) (by omega), inRange (x := n - (i+1)) (by omega) (by omega),
      inRange (x := n-i) (by omega) (by omega)]
  omega

#print axioms listDescent
"""
