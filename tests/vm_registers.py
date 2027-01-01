"""Replay the compiler's frozen pass certificate against list-backed registers."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from guarantee_compiler import PRESERVATION
from guarantee_loaded import VERSION, digest, require, same
from vm_invocation import IMAGE

ROOT = Path(__file__).resolve().parents[1]
EDITION = ROOT / "lineage/v3"
SCOPE = ("get_i", "lset_i", "reg_env_read", "regs_write", "regs_pad_uninit", "fast_read_opd",
         "vm_read_opd", "vm_read_opds_loop", "vm_eval_inst_one", "vm_eval_insts_cfg", "vm_eval_one_block")
GRAPH = "c727ece40fdd48a6de599c2227f7fee7d570641216d1849ec3e68dfdade5d789"
COMPILER = "e1ecab6985814e6b205fd3bec2028c1e03b266cdecf5625962798b85ef128beb"
CHECKS = ["descent", "padding", "writeSlot", "correctRead", "reads", "edge", "instruction",
          "prefixes", "observed", "compiler", "missingRead"]
MODELS = {
    "BAIFAIProver/Trace": "f66afeafeac32b1e27513d5d975c1036efc39f904c2ab2a4fe9930ac19efee1c",
    "BAIFAIProver/Rename": "edfec1f105e742b8e9935ce43ef3a55d0310b1771d3ae8f9ce51dff443702e1a",
    "BAIFAIProver/Pipeline": "de7515485e01ca955f33050b1ab18b2008563fe390f3399570b4386e02c70dd4",
    "Preservation": PRESERVATION,
    "Witness": "c50a949166f98cd601f3f45860921e0b84ac3efc33f051ff3560feace3da4db6",
}


def kernel(folder, models):
    """Compile pinned sources under a clean search path, with no prebuilt objects."""
    folder.mkdir()
    (folder / "BAIFAIProver").mkdir()
    proof = Path(__file__).with_suffix(".lean")
    for name, origin in [*models.items(), ("VMRegisters", proof)]:
        src = folder / (name + ".lean")
        src.write_bytes(origin.read_bytes())
        require(digest(src) == (MODELS[name] if name in MODELS else digest(proof)), name)
        p = subprocess.run(["lean", "+" + VERSION, "-j1", "-R", folder, "-o", src.with_suffix(".olean"), src],
                           cwd=folder, text=True, env=dict(os.environ, LEAN_PATH=str(folder)), timeout=180,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        require(p.returncode == 0 and "sorry" not in p.stdout, (name, p.stdout[:1400]))
        claims = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                            p.stdout, re.M)
        require(all(set(deps.split(", ")) <= {"", "propext", "Quot.sound", "Classical.choice"}
                    for _, deps in claims), (name, "non-kernel proof"))
        if name == "Witness":
            require([c for c, _ in claims] == [f"region{i}" for i in range(193)] + ["program"],
                    "missing compiler witness")
    require([c for c, _ in claims] == ["VMRegisters." + c for c in CHECKS], "missing register theorem")
    return dict(axioms=dict(claims), sources=MODELS, proof_sha256=digest(proof), version=VERSION)


def graph(fs):
    # The whole-graph pin also binds the use sites (both fast and ordinary
    # dispatch). Make the operands projected by hand independently recognizable.
    def inst(name, block, index):
        return fs[name]["body"]["b"][block]["i"][index]
    require(same(inst("regs_pad_uninit", 3, 0), [7, "list_push", "%3", -2])
            and same(inst("regs_write", 3, 0), [4, "call", "@lset_i", "$0", "$1", "$2"])
            and same(inst("regs_write", 4, 0), [5, "call", "@regs_pad_uninit", "$0", "$1"])
            and same(inst("regs_write", 4, 1), [6, "list_push", "%5", "$2"])
            and same(fs["get_i"]["body"]["b"][1]["t"], ["jmp", [2, 0]])
            and same(inst("fast_read_opd", 15, 0), [15, "call", "@get_i", "$3", "%1"])
            and same(inst("reg_env_read", 12, 0), [16, "proj", 4, "$0"]), "wrong register instruction")
    data = json.dumps({key: fs[key] for key in SCOPE}, sort_keys=True, separators=(",", ":"))
    require(hashlib.sha256(data.encode()).hexdigest() == GRAPH, "register graph changed")


def controls(fs):
    changes = [("regs_pad_uninit", 3, 0, -1, 0), ("regs_write", 4, 1, -1, "$1"),
               ("reg_env_read", 12, 0, 2, 3), ("fast_read_opd", 15, 0, 3, "$0"),
               ("regs_write", 0, 1, 1, "ne"), ("lset_i", 0, 0, 4, "$1")]
    for name, index, row, col, x in changes:
        edited = dict(fs)
        edited[name] = deepcopy(fs[name])
        edited[name]["body"]["b"][index]["i"][row][col] = x
        try:
            graph(edited)
        except AssertionError:
            continue
        raise AssertionError(("accepted wrong register graph", name))
    return len(changes)


def check(cli, guest, prover, root, report):
    vm = root / "vm.bf"
    models = {name: prover / "formal" / (name + ".lean") for name in MODELS}
    models.update(Preservation=ROOT / "verification/Preservation.lean", Witness=EDITION / "Witness.lean")
    tests = Path(__file__).with_suffix(".bfc")
    tracked = [cli, guest, vm, tests, Path(__file__), Path(__file__).with_suffix(".lean"), *models.values()]
    pins = list(map(digest, tracked))
    require(pins[:3] == [report["cli_sha256"], COMPILER, IMAGE] and report["compiler_sha256"] == COMPILER
            and report["vm"]["original_sha256"] == IMAGE and digest(EDITION / "compiler.bf") == COMPILER
            and digest(ROOT / "compiler/compiler.bf2.json") == digest(EDITION / "compiler.json")
            == "bc8da2b688a706ff888c3108318792090d495b301c279716bf783c5ef880bf97"
            and digest(EDITION / "labels.json") == "0f993e1471307e8b5d0dda135b9d4ce67eeb52456075df3cb94b6ef9b2c67cff",
            "compiler or interpreter outside the register proof")

    def command(*args, expect=0):
        p = subprocess.run([cli, *args, "--json", "--full"], cwd=root, env=dict(os.environ, BAIFAI_COMPILER=str(guest)),
                           stdout=subprocess.PIPE, text=True, timeout=120)
        require(p.returncode == expect, (args, p.stdout[:1000]))
        result = json.loads(p.stdout)
        require(not result.get("omitted") and "overruled_proof" not in p.stdout, "invalid register evidence")
        return result

    source = command("inspect", vm, "--source")
    fs = {f["bind"]: f for f in source["declarations"] if f["k"] == "fn"}
    graph(fs)
    rejected = controls(fs)
    # A strict refusal is evidence of an open obligation. Preserve it until
    # the proof rule is independently reviewed. Run behavioral tests separately.
    out = root / "register_probe.bf"
    linked = root / "vm_host.bf"
    linked.write_bytes(vm.read_bytes())
    attempted = command("build-total", tests, out, "--link", linked, expect=1)
    refusal, = attempted["diagnostics"]
    require(attempted["success"] is False and not out.exists() and "proof_scope" not in attempted
            and attempted.get("total_proven", False) is False and refusal["severity"] == "error"
            and refusal["code"] == "E_TOTAL_UNPROVEN"
            and ("alias" not in refusal or refusal["alias"] == "regs_pad_uninit")
            and refusal["node_id"] == "6869abe05c8b6fe51f6d6079d61cd518b03da0dfa631ef66928e6244204764c2"
            and refusal["details"]["obligation"] == "loop" and same(refusal["coord"], dict(region="body", block=1)),
            attempted)
    built = command("assemble", tests, out, "--link", linked)
    info = built["guest"]
    require(built["success"] is info["success"] is info["cross_checked"] is True
            and built["status"] == "complete" and not built["diagnostics"] and not built["holes"]
            and built["total_proven"] is False and "proof_scope" not in built and info["partial"] is False
            and info["compiler_sha256"] == COMPILER and info["sha256"] == digest(out)
            == "61a50bc28861b33a77efc952fe6bfa40d27ffaaf5710c82e0aeabc3ffaa13906", built)
    original = command("inspect", vm)
    small = command("inspect", out)
    # The transitive padding helper loses its alias when the probe links
    # only the public reads and writes. Its original node must still be present.
    require(original["partial"] is small["partial"] is False
            and original["aliases"]["regs_pad_uninit"] == "#" + refusal["node_id"]
            and sum(f["k"] == "fn" and f["node_id"] == refusal["node_id"] for f in small["declarations"]) == 1
            and all(original["aliases"][fn] == small["aliases"][fn] for fn in ("get_i", "regs_write")),
            "linked nodes changed")
    ran = command("run", out, "--no-cache")
    require(ran["success"] is True and ran["status"] == "complete" and not ran["diagnostics"] and not ran["holes"]
            and ran["program_id"] == small["program_id"] == info["program_id"] == built["program_id"]
            and len(ran["tests"]) == 5 and all(t["status"] == "passed" for t in ran["tests"])
            and {t["name"] for t in ran["tests"]} == {"gap", "replace", "append", "read", "invalid"}, ran)
    proof = kernel(root / "registers", models)
    require(pins == list(map(digest, tracked)) and digest(linked) == IMAGE and digest(out) == info["sha256"],
            "register inputs changed")
    return dict(kernel=proof, compiler_sha256=COMPILER, vm_sha256=IMAGE, inspection_sha256=GRAPH,
                strict_refusal=refusal, wrong_graphs_rejected=rejected, calls=5, regions=193,
                proven="defined flat SSA prefixes on list registers under shared operation and nested call meanings",
                vm_refinement="unproven")
