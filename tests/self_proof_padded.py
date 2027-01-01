"""Check the safety proof for a padded byte traversal and its actual producers."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from guarantees import digest, require, scope
from self_proof_lean import VERSION

NAME = "sha256.digest"
PIN = "b3fe69e90b6cbffab7e4e90543ad3a4266e2b92d85f66c52837786e025b71462"
PRODUCERS = {"bin.slice_u", "bin.u8", "bin.u32_be", "bin.u64_be", "sha256.pad"}


def trials(module):
    # Use a separate, non-hashing counter over a byte producer. Names and
    # marker contents are irrelevant, but the length of the marker matters.
    aliases = {module["aliases"][k]: "copy." + k for k in PRODUCERS}
    nodes = {}
    for orig in module["declarations"]:
        if orig.get("bind") not in PRODUCERS:
            continue
        node = deepcopy(orig)
        node["bind"] = aliases["#" + node.pop("node_id")]
        nodes[node["bind"]] = node
        for block in node["body"]["b"]:
            for ins in block["i"]:
                if ins[1] == "call":
                    ins[2] = "@" + aliases[ins[2]]
    require(len(nodes) == 5, "incomplete padding closure")
    nodes["copy.sha256.pad"]["body"]["b"][0]["i"][1][-1] = "ab"
    nodes["blocks"] = dict(k="fn", bind="blocks", eff=[], out="i64", **{"in": ["bytes"]}, body=dict(b=[
        dict(p=[], i=[[0, "call", "@copy.sha256.pad", "$0"], [1, "bytes_len", "%0"]], t=["jmp", [1, 0, "%1"]]),
        dict(p=["i64", "i64"], loop=True, dec="%3",
             i=[[2, "copy", "^0"], [3, "copy", "^1"], [4, "ge", "%2", "%1"]], t=["br", "%4", [2], [3]]),
        dict(p=[], i=[], t=["ret", "%2"]),
        dict(p=[], i=[[5, "wadd", "%2", 64], [6, "wsub", "%1", "%5"]], t=["jmp", [1, "%5", "%6"]])]))
    controls = {}

    def corrupt(label, dependency, at, value):
        clones = {}

        def visit(name):
            if name in clones:
                return clones[name]["bind"]
            copy = deepcopy(nodes[name])
            used = name == dependency
            for block in copy["body"]["b"]:
                for ins in block["i"]:
                    if ins[1] == "call":
                        old = ins[2]
                        ins[2] = "@" + visit(old[1:])
                        used |= ins[2] != old
            if not used:
                return name
            if name == dependency:
                obj = copy["body"]["b"]
                for index in at[:-1]:
                    obj = obj[index]
                require(obj[at[-1]] != value, label)
                obj[at[-1]] = value
            copy["bind"] = label if name == "blocks" else label + "." + name
            clones[name] = copy
            return copy["bind"]

        require(visit("blocks") == label, label)
        controls[label] = list(clones.values())

    corrupt("badSeed", "blocks", [0, "t", 1, 1], 1)
    corrupt("badInitialRank", "blocks", [0, "t", 1, 2], 0)
    corrupt("badGuard", "blocks", [1, "i", 2, 1], "gt")
    corrupt("badStep", "blocks", [3, "i", 0, 3], 65)
    corrupt("badDebit", "blocks", [3, "i", 1, 3], "%2")
    corrupt("badMarker", "copy.sha256.pad", [0, "i", 1, 2], "abcd")
    corrupt("badAmount", "copy.sha256.pad", [0, "i", 5, 2], 119)
    corrupt("badPool", "copy.sha256.pad", [0, "i", 7, 2], "")
    corrupt("badSlice", "copy.bin.slice_u", [2, "t", 1], "$0")
    corrupt("badTable", "copy.bin.u8", [0, "i", 0, 2], "00")
    corrupt("badSuffix", "copy.bin.u64_be", [0, "t", 1], "%1")
    corrupt("badWord", "copy.bin.u32_be", [0, "t", 1], "%7")
    return list(nodes.values()), controls


def check_padded(cli, guest, root, module, lean):
    def run(*args, reject=False):
        proc = subprocess.run([cli, *args, "--json", "--full"], text=True, stdout=subprocess.PIPE,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest)), timeout=90)
        row = json.loads(proc.stdout)
        require(proc.returncode == int(reject) and not row.get("omitted"), (args, str(row)[:700]))
        return row

    nodes, controls = trials(module)
    src, original = root / "padded.bfc", root / "padded.bf"
    src.write_text(f'!bf2 padded\n!use "rebuilt.bf" (@{NAME})\n')
    proof = run("build-total", src, original, "--link", guest)
    report, = [item for item in proof["verification"] if item.get("alias") == NAME]
    require(proof["success"] and proof["total_proven"] and not proof["diagnostics"]
            and proof["guest"]["cross_checked"] and proof["proof_scope"] == scope(original, guest)
            and report["node_id"] == PIN and module["aliases"][NAME] == "#" + PIN
            and report["certificate"]["status"] == "proven"
            and report["certificate"]["solver"] == "native-total-ssa-composition", "missing padded proof")

    wire, image = root / "stride.json", root / "stride.bf"
    wire.write_text(json.dumps(dict(ir_version=2, name="stride", declarations=nodes)))
    good = run("build-total", wire, image)
    row, = [item for item in good["verification"] if item.get("alias") == "blocks"]
    require(good["success"] and good["total_proven"] and good["proof_scope"] == scope(image, guest)
            and row["certificate"]["solver"] == "native-total-ssa-composition", "missing generic stride proof")
    bad = root / "bad-stride.bf"
    wire = root / "bad-stride.json"
    wire.write_text(json.dumps(dict(ir_version=2, name="bad_stride", declarations=nodes + sum(controls.values(), []))))
    failed = run("build-total", wire, bad, reject=True)
    errors = failed["diagnostics"]
    require(not failed["success"] and not failed.get("total_proven") and not bad.exists()
            and "proof_scope" not in failed and len(errors) == len(controls)
            and {e.get("alias") for e in errors} == set(controls)
            and all(e["code"] == "E_COUNTEREXAMPLE"
                    and e["details"]["underlying_code"] in {"E_DEC_NEGATIVE", "E_DEC_NOT_DECREASING"}
                    and "overruled_proof" not in e["details"] for e in errors), str(errors)[:700])
    return dict(node_id=PIN, proof_scope=proof["proof_scope"], counter_scope=good["proof_scope"],
                controls={e["alias"]: e["details"]["underlying_code"] for e in errors}, harness_sha256=digest(Path(__file__)),
                kernel=check_arithmetic(root) if lean else None, property="termination_and_safety")


def check_arithmetic(root):
    script = root / "PaddedStride.lean"
    script.write_text(ARITHMETIC)
    proc = subprocess.run(["lean", "+" + VERSION, script.name], cwd=root, env=dict(os.environ, LEAN_PATH=str(root)),
                          text=True, timeout=60, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    lines = [f"'{name}' depends on axioms: [propext, Classical.choice, Quot.sound]"
             for name in ("padWidth", "oneByte", "blockDescent")]
    lines.append("'incompleteBlock' does not depend on any axioms")
    require(proc.returncode == 0 and proc.stdout.strip().splitlines() == lines, proc.stdout[:900])
    return dict(version=VERSION, test_sha256=digest(script),
                scope="stride arithmetic with low-bit masks as residues and signed 64-bit wrapping")


ARITHMETIC = """
set_option autoImplicit false

def wrap (x : Int) := (x + 9223372036854775808) % 18446744073709551616 - 9223372036854775808
def fill (n : Int) := (120 - (wrap (n + 1) % 64)) % 64

theorem padWidth (n : Int) :
    0 ≤ fill n ∧ fill n ≤ 63 ∧ (n + 1 + fill n + 8) % 64 = 0 := by
  unfold fill wrap
  omega

theorem oneByte (n : Int) :
    0 ≤ n % 256 ∧ n % 256 + 1 ≤ 256 ∧ wrap (n % 256 + 1) = n % 256 + 1 := by
  unfold wrap
  omega

theorem blockDescent (i n : Int) (lo : 0 ≤ i) (take : i < n)
    (hi : n ≤ 9223372036854775807) (step : i % 64 = 0) (endAligned : n % 64 = 0) :
    let j := wrap (i + 64)
    let d := wrap (n - j)
    j = i + 64 ∧ j % 64 = 0 ∧ j ≤ n ∧ d = n - j ∧ 0 ≤ d ∧ d < n - i := by
  dsimp [wrap]
  omega

theorem incompleteBlock : wrap (63 - wrap (0 + 64)) < 0 := by decide +kernel

#print axioms padWidth
#print axioms oneByte
#print axioms blockDescent
#print axioms incompleteBlock
"""
