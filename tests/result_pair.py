"""Test just the two measured i64 functions in member_pair.bf2.json.

The caller provides full inspection of the pinned assembled binary. Lean
checks the projected bodies, measures and postconditions against independent
requirements, then solves the recursion. This test does not certify the
assembler, inspection, projection, VM, machine resources or native prover.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import subprocess

from guarantees import digest, require
from self_proof_dispatch import replay
from self_proof_lean import VERSION

PROOF = Path(__file__).with_suffix(".lean")
SOURCE = PROOF.with_name("member_pair.bf2.json")
SOURCE_SHA = "e78c744778914a2fff48d44b6ae2ca51d48b54f2fd34e1029073adbec62889f9"
BINARY_SHA = "41ff81cf3bf5bd824715c631109be41d6dc2725ef7fd02888dfc66bec418803d"
PROGRAM = "759127b10d535ead7264b1ef0cd6fd92724a1f7110508e399c9b3086e44e59bf"
IDS = {
    "right": "245373ee8aeec86a33f5589a9b91570175bfe3201cb139cef8f784fa03fdc220",
    "left": "483390abe3b238cd52e4a792535f9388b2f7548436571a337ea7b2f976e108ba",
}
CLAIMS = {
    "leftExact", "rightExact", "leftMeasureExact", "rightMeasureExact",
    "leftPostExact", "rightPostExact", "measureExact", "postExact",
    "decrement", "turn", "child", "callCount", "callBoundary", "complete",
    "oneShort", "solution", "unique",
}


def project(node):
    """Strict projection of this fixture's two pure tail-call bodies."""
    name = node["bind"]
    guard, base, step = node["body"]["b"]
    dec, = node["dec"]["b"]
    post, = node["post"]["b"]
    test, = guard["i"]
    sub, call = step["i"]
    eq, = post["i"]
    require(name in IDS and node["k"] == "fn" and node["eff"] == []
            and node["in"] == ["i64", "i64"] and node["out"] == "i64"
            and all(b["p"] == [] for b in [guard, base, step, dec, post])
            and test[0] == 0 and guard["t"] == ["br", "%0", [1], [2]]
            and base["i"] == dec["i"] == [] and base["t"][0] == dec["t"][0] == "ret"
            and step["t"] == ["ret", "%2"] and call[:2] == [2, "call"]
            and sub[:2] == [1, "sub"] and eq[:2] == [0, "eq"]
            and post["t"] == ["ret", "%0"], ("unexpected pair shape", name))
    _, cmp, a, b = test
    _, value = base["t"]
    _, _, x, y = sub
    _, _, target, next_arg, payload = call
    _, rank = dec["t"]
    _, _, lhs, rhs = eq
    require(target in {"@" + k for k in IDS}, "unexpected mutual call")

    def word(arg, *, after_sub=False, result=False):
        if type(arg) is int and -(1 << 63) <= arg < 1 << 63:
            return f"({arg} : W)"
        if after_sub and arg == "%1":
            return f"({word(x)} - {word(y)})"
        if result and arg == "$ret":
            return "r"
        return {"$0": "n", "$1": "v"}[arg]

    cmp = {"le": "sle", "lt": "slt"}[cmp]
    return {
        name + "Body": f"(n v : W) : Action := if BitVec.{cmp} {word(a)} {word(b)} "
                       f"then .done {word(value)} else if BitVec.ssubOverflow {word(x)} {word(y)} "
                       f"then .overflow else .call .{target[1:]} {word(next_arg, after_sub=True)} "
                       f"{word(payload, after_sub=True)}",
        name + "Measure": f"(n v : W) : W := {word(rank)}",
        name + "Post": f"(n v r : W) : Bool := {word(lhs, result=True)} == {word(rhs, result=True)}",
    }


def negative(folder, program, nodes):
    # Change the inspected instructions, then replay the identical requirement
    # on the reprojected expression. Require precisely the expected rfl errors.
    changes = [
        ("left", "body", 0, ("i", 0, 1), "lt"),
        ("right", "body", 0, ("i", 0, 3), 0),
        ("left", "body", 1, ("t", 1), "$0"),
        ("right", "body", 2, ("i", 1, 2), "@right"),
        ("left", "body", 2, ("i", 0, 3), 0),
        ("right", "body", 2, ("i", 1, 4), "$0"),
        ("left", "dec", 0, ("t", 1), "$1"),
        ("right", "dec", 0, ("t", 1), "$1"),
        ("left", "post", 0, ("i", 0, 3), "$0"),
        ("right", "post", 0, ("i", 0, 3), "$0"),
    ]
    wrong = program + "\nnamespace PairProof\n"
    expected, rejected = [], []
    for index, (name, region, block, path, value) in enumerate(changes):
        node = deepcopy(nodes[name])
        row = node[region]["b"][block]
        for key in path[:-1]:
            row = row[key]
        require(row[path[-1]] != value, ("inert pair mutation", index))
        row[path[-1]] = value
        suffix = {"body": "Body", "dec": "Measure", "post": "Post"}[region]
        symbol = name + suffix
        thm = name + ("" if region == "body" else suffix) + "Exact"
        requirement = next(s for s in program.splitlines() if s.startswith("theorem " + thm + " "))
        replacement = f"variant{index}"
        wrong += f"def {replacement} {project(node)[symbol]}\n"
        expected.append(wrong.count("\n") + 1)
        wrong += requirement.replace(thm, f"refuse{index}").replace(symbol, replacement) + "\n"
        rejected.append(".".join(map(str, [name, region, block, *path])))
    script = folder / "PairWrong.lean"
    script.write_text(wrong + "\nend PairProof\n")
    proc = subprocess.run(["lean", "+" + VERSION, "-j1", script.name], cwd=folder,
                          env=dict(os.environ, LEAN_PATH=str(folder)), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, timeout=90)
    errors = re.findall(r"^PairWrong\.lean:(\d+):\d+: error: Tactic `rfl` failed:", proc.stdout, re.M)
    require(proc.returncode == 1 and list(map(int, errors)) == expected
            and proc.stdout.count("error") == len(expected) and "sorry" not in proc.stdout,
            (expected, errors, [s for s in proc.stdout.splitlines() if "error" in s][:12]))
    return rejected, digest(script)


def check(folder, view, lean):
    files = [Path(__file__), PROOF, SOURCE, folder / "pair.bf"]
    before = list(map(digest, files))
    require(before[2:] == [SOURCE_SHA, BINARY_SHA], "changed pair inputs")
    expected = json.loads(SOURCE.read_bytes())
    expected.update(program_id=PROGRAM, partial=False, aliases={k: "#" + v for k, v in IDS.items()})
    expected["declarations"].reverse()
    for node in expected["declarations"]:
        node["node_id"] = IDS[node["bind"]]
    require(json.dumps(view, sort_keys=True) == json.dumps(expected, sort_keys=True),
            "pair inspection differs from pinned definitions")
    nodes = {n["bind"]: n for n in view["declarations"]}
    defs = [f"def {key} {val}" for node in nodes.values() for key, val in project(node).items()]
    program = PROOF.read_text().replace("-- INSPECTED", "\n".join(defs))
    evidence = dict(subjects=IDS, harness_sha256=before[0], proof_sha256=before[1], kernel=None,
                    program_id=PROGRAM, source_sha256=SOURCE_SHA, binary_sha256=BINARY_SHA)
    if lean:
        names = {"PairProof." + n for n in CLAIMS}
        prints = ["#print axioms " + n for n in sorted(names)]
        proof = replay(folder, "Pair", [program, *prints], names,
                       "pure_inspected_mutual_pair_i64_logical_calls_no_vm_or_native_proof")
        rejected, wrong = negative(folder, program, nodes)
        evidence.update(kernel=proof, rejected=rejected, wrong_sha256=wrong)
    require(before == list(map(digest, files)), "changed pair evidence")
    return evidence
