"""Replay a candidate with an arena-length measure while retaining the shipped v3 control.

Only the two reviewed parser declarations may replace the original parser. The pinned
guest must build this exact source, the candidate must reproduce the same bytes, and
the independent translation check must use the original guest as its compiler.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from guarantees import digest, require, scope
from self_proof_refusals import TESTS, NAME, NODE
from self_proof_closure import check_closure

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "compiler/compiler.bf2.json"
PARSER = ROOT / "compiler/successors/type-arena.bf2.json"
EXAMPLES = ROOT / "verification/type-arena.bfc"
WALK = "wire.parse_type_walk"
SOURCE = "7390e7928a268b794aa2b54863ab5efef7408342d7c3de699cd05067994e085f"
IMAGE = "e4792ce1f1a583500666dc857c2edab209ab1d4b33cf19ec36c4a2051fec3669"


def edition():
    """Compose the two BF2 definitions without copying or editing any other function."""
    old, patch = (json.loads(p.read_bytes()) for p in (BASE, PARSER))
    require(patch["ir_version"] == old["ir_version"] and patch["type_pool"] == old["type_pool"]
            and not patch["aliases"], "different type or alias semantics")
    rows = old["declarations"]
    index, = [i for i, n in enumerate(rows) if n["bind"] == NAME]
    helper, entry = [n for n in patch["declarations"] if n["bind"] in {WALK, NAME}]
    require(helper["bind"] == WALK and entry["bind"] == NAME and "pre" not in entry and "pre" not in helper
            and "post" in entry and "post" in helper
            and all(rows[index][k] == entry[k] for k in ("bind", "in", "out", "eff", "k"))
            and all(n in rows for n in patch["declarations"] if n["bind"] not in {WALK, NAME}),
            "changed input, output, dependency or effects in type traversal")
    # Apart from adding a path and depth to the five calls, the existing parser
    # must remain identical, including error strings, child order and pool updates.
    body = deepcopy(helper["body"]["b"][5:])
    edges = 0
    for block in body:
        for inst in block["i"]:
            if inst[1] == "call_self":
                require(inst[-2:] == ["%169", "%170"], "missing path or depth")
                del inst[-2:]
                edges += 1
        t = block["t"]
        for e in t[1:] if t[0] == "jmp" else t[2:] if t[0] == "br" else t[2] if t[0] == "match" else []:
            e[0] -= 5
    require(edges == 5 and body == rows[index]["body"]["b"], "changed parser operation")
    rows[index:index+1] = [helper, entry]
    return json.dumps(old, separators=(",", ":"), sort_keys=True) + "\n"


def check_successor(cli, guest, root, module, baseline, lean=False):
    root = root / "type-arena"
    root.mkdir()
    env = dict(os.environ, BAIFAI_COMPILER=str(guest))
    def run(*args, refusal=False):
        p = subprocess.run([cli, *args, "--json", "--full"], text=True, env=env, timeout=180, stdout=subprocess.PIPE)
        d = json.loads(p.stdout)
        require(p.returncode == int(refusal) and not d.get("omitted") and (args[0] == "inspect" or d["success"] == (not refusal))
                and (refusal or not d.get("diagnostics")), (args, p.stdout[:650]))
        return d

    controls = check_descent(run, root, guest)
    read = check_read(run, root, guest, module)
    inputs = [cli, guest, BASE, PARSER, EXAMPLES, Path(__file__)]
    hashes = [digest(p) for p in inputs]
    source = root / "candidate.bf2.json"
    candidate, again = root / "rebuilt.bf", root / "again.bf"
    source.write_text(edition())
    require(module["aliases"][NAME] == "#" + NODE and digest(source) == SOURCE, "unreviewed compiler transition")
    for seed, output in ((guest, candidate), (candidate, again)):
        built = run("self-build", source, output, "--compiler", seed, "--cross-check")
        require(built["cross_checked"] and built["compiler_sha256"] == digest(seed) and not built["partial"]
                and built["wire_sha256"] == SOURCE and built["sha256"] == digest(output) == IMAGE,
                "candidate self-rebuild differs")
    fresh = run("inspect", candidate)
    require(fresh["program_id"] == built["program_id"] and fresh["aliases"][NAME] != "#" + NODE
            and not fresh["partial"], "stale parser inspection")
    original_tests = run("run", candidate, "--max-steps", "50000000", "--no-cache")
    require(original_tests["program_id"] == built["program_id"] and len(original_tests["tests"]) == 4
            and all(t["status"] == "passed" for t in original_tests["tests"]), "candidate compiler tests failed")
    original = root / "original.bfc"
    original.write_text(TESTS)
    cases = {}
    for src, names in ((original, {"forward", "backward", "cycle"}),
                       (EXAMPLES, {"shared", "map_order", "sum_order", "indirect", "bad_link"})):
        out = root / (src.stem + ".bf")
        built_case = run("assemble", src, out, "--link", candidate)
        linked = run("inspect", out)
        tested = run("run", out, "--no-cache")
        require(built_case["guest"]["compiler_sha256"] == digest(guest) and built_case["guest"]["cross_checked"]
                and built_case["guest"]["sha256"] == digest(out)
                and linked["aliases"][NAME] == fresh["aliases"][NAME] and not linked["partial"]
                and linked["program_id"] == tested["program_id"] == built_case["program_id"]
                and tested["status"] == "complete" and len(tested["tests"]) == len(names)
                and {t["name"] for t in tested["tests"] if t["status"] == "passed"} == names,
                "failed to preserve the original arena cases")
        cases.update({t["name"]: t["node_id"] for t in tested["tests"]})

    # The whole candidate is still refused. Prove its closed subset separately,
    # with v3 as the trusted producer and the candidate as the source of imports.
    strict = root / "whole.bf"
    refused = run("build-total", source, strict, refusal=True)
    errors = refused["diagnostics"]
    outstanding = {n: why for n, why in baseline["strict_open"].items() if n != NAME}
    require(not strict.exists() and not refused.get("total_proven") and "proof_scope" not in refused
            and len(errors) == len(outstanding)
            and all(e["code"] == "E_TOTAL_UNPROVEN" and "overruled_proof" not in e["details"] for e in errors)
            and {e["alias"]: e["details"]["obligation"] for e in errors} == outstanding, ("candidate blockers", errors))
    proof = check_closure(cli, guest, root, fresh, False, {"strict_open": outstanding}, linked=candidate)
    require(proof["proved_functions"] == baseline["candidate_strict_closure"]
            and proof["declared_results"] == sorted([NAME, WALK]), "lost candidate parser proof")
    require([digest(p) for p in inputs] == hashes and digest(candidate) == IMAGE and digest(source) == SOURCE,
            "input changed during candidate check")
    return dict(source_sha256=SOURCE, candidate_sha256=IMAGE, base_sha256=hashes[1],
                parser_sha256=hashes[3], controls_sha256=hashes[4], harness_sha256=hashes[5],
                program_id=fresh["program_id"], cases=cases, guarded_read=read, refusals=controls, compiler_tests=4,
                parser_id=fresh["aliases"][NAME], self_rebuilt=True, strict="unproven", closure=proof, kernel=descent_kernel(root) if lean else None,
                scope="candidate_only_guarded_descent_and_delegation", released=False)


def check_descent(run, root, guest):
    """A valid measure must hold on *each* self call, including the error paths."""
    refusals = {}

    def check(label, wire, expect=None):
        src = root / (label + ".bf2.json")
        image = root / (label + ".bf")
        src.write_text(json.dumps(wire, separators=(",", ":"), sort_keys=True))
        d = run("build-total", src, image, refusal=expect is not None)
        if expect is None:
            require(d["total_proven"] and d["proof_scope"] == scope(image, guest)
                    and d["guest"]["compiler_sha256"] == digest(guest) and d["guest"]["cross_checked"]
                    and len(d["verification"]) == len(wire["declarations"])
                    and all(r["certificate"]["status"] == "proven" for r in d["verification"]), label)
        else:
            errors = d["diagnostics"]
            require(not image.exists() and not d.get("total_proven") and "proof_scope" not in d
                    and any(e.get("alias") == expect for e in errors)
                    and all(e["code"] in ("E_TOTAL_UNPROVEN", "E_COUNTEREXAMPLE")
                            and "overruled_proof" not in e["details"] for e in errors), (label, errors))
            refusals[label] = [e["code"] for e in errors]

    parser = json.loads(PARSER.read_bytes())
    check("depth", parser)
    worker = parser["declarations"][-2]
    edges = [(j, k) for j, b in enumerate(worker["body"]["b"])
             for k, i in enumerate(b["i"]) if i[1] == "call_self"]
    require(len(edges) == 5, "parser lost a descent site")
    for j, k in edges:
        changed = deepcopy(parser)
        changed["declarations"][-2]["body"]["b"][j]["i"][k][-2] = "$4"
        check("stationary-" + str(j), changed, WALK)
    for label, where, updates in (
            ("wrong-base", 1, {2: "wrong error"}),
            ("negative-budget", 0, {1: "lt"}),
            ("increasing", 4, {1: "wadd"})):
        changed = deepcopy(parser)
        inst = changed["declarations"][-2]["body"]["b"][where]["i"][0]
        for k, v in updates.items():
            inst[k] = v
        check(label, changed, WALK)
    changed = deepcopy(parser)
    changed["declarations"][-1]["body"]["b"][0]["i"][2][-2] = 0
    check("wrong-depth-argument", changed, NAME)

    # Keep both original graph traversals with their complete transitive callees.
    graph = json.loads(BASE.read_bytes())
    keep = {"bf.intern_type", "hash.ty_bytes"}
    while True:
        callees = {i[2][1:] for n in graph["declarations"] if n["bind"] in keep
                   for region in ("body", "post", "pre", "dec") for b in n.get(region, {}).get("b", [])
                   for i in b["i"] if i[1] == "call"}
        if callees <= keep:
            break
        keep.update(callees)
    graph["aliases"] = {}
    graph["declarations"] = [n for n in graph["declarations"] if n["bind"] in keep]
    check("graph", graph)
    for name in ("bf.intern_type", "hash.ty_bytes"):
        for label in ("or", "le", "bypass"):
            changed = deepcopy(graph)
            guard = next(n for n in changed["declarations"] if n["bind"] == name)["body"]["b"][5]
            if label == "bypass":
                guard["t"][2], guard["t"][3] = guard["t"][3], guard["t"][2]
            else:
                guard["i"][-1 if label == "or" else -2][1] = label
            check(name + "-" + label, changed, name)
    return refusals


def check_read(run, root, guest, module):
    name = "hash.scc_colors"
    only = json.loads(BASE.read_bytes())
    only["aliases"] = {}
    only["declarations"] = [f for f in only["declarations"] if f["bind"] == name]
    src = root / "read.json"
    out = root / "read.bf"
    src.write_text(json.dumps(only))
    d = run("build-total", src, out)
    r, = d["verification"]
    require(d["total_proven"] and d["proof_scope"] == scope(out, guest) and d["guest"]["cross_checked"]
            and r["node_id"] == module["aliases"][name][1:] and r["certificate"]["status"] == "proven"
            and r["certificate"]["solver"] == "native-total-ssa-composition", name)
    bad = {}
    for label in ("swap", "negative", "wrong-index", "inclusive", "stationary", "false-edge"):
        changed = deepcopy(only)
        blocks = changed["declarations"][0]["body"]["b"]
        if label == "swap":
            # Both destinations take different payloads. Changing the arm
            # that traps therefore also changes the respective block bodies.
            blocks[5]["i"] = []
            blocks[5]["t"] = blocks[4]["t"]
            blocks[4]["t"] = ["jmp", [1, "%3", "%4", "%5", "%6", "%0"]]
        if label == "negative":
            blocks[0]["t"][1][1] = -1
        if label == "wrong-index":
            blocks[2]["i"][0][-1] = "%0"
        if label == "inclusive":
            blocks[1]["i"][-1][1] = "le"
        if label == "stationary":
            blocks[5]["i"][-2][-1] = 0
        if label == "false-edge":
            blocks[1]["t"][2], blocks[1]["t"][3] = blocks[1]["t"][3], blocks[1]["t"][2]
        fault = root / (label + ".wire.json")
        refused = root / (label + ".bf")
        fault.write_text(json.dumps(changed))
        v = run("build-total", fault, refused, refusal=True)
        e, = v["diagnostics"]
        require(not refused.exists() and not v.get("total_proven") and "proof_scope" not in v
                and e["code"] in ("E_TOTAL_UNPROVEN", "E_COUNTEREXAMPLE") and e.get("alias") == name
                and "overruled_proof" not in e["details"], (label, e))
        bad[label] = e["code"]
    return dict(node_id=r["node_id"], proof_scope=d["proof_scope"], refused=bad)


def descent_kernel(root):
    """Independent arithmetic, assuming typed guards and ordinary list lookup."""
    from self_proof_lean import VERSION
    script = root / "GuardedDescent.lean"
    script.write_text("""
def hi : Int := 9223372036854775807
def positive (n : Int) := if n < 0 then 0 else n

theorem descent (x y : Int) (valid : 0 ≤ y ∧ y < x) :
    0 ≤ positive y ∧ positive y < positive x := by
  unfold positive
  split <;> split <;> omega

theorem worker (n : Int) (taken : 0 < n ∧ n ≤ hi) :
    0 ≤ n-1 ∧ n-1 ≤ hi ∧ positive (n-1) < positive n := by
  have h := descent n (n-1) (by omega)
  omega

theorem workQueue (i n : Int) (start : 0 ≤ i) (entry : i < n) (size : n ≤ hi) :
    0 ≤ i+1 ∧ i+1 ≤ hi ∧ 0 ≤ hi - (i+1) ∧ hi - (i+1) < hi - i := by
  omega

theorem readPresent (xs : List Int) (i : Int) (start : 0 ≤ i) (guard : i < xs.length) :
    xs[i.toNat]? ≠ none := by
  simp
  omega

theorem originalFailure : ¬ positive 1 < positive 0 := by decide

#print axioms descent
#print axioms worker
#print axioms workQueue
#print axioms readPresent
#print axioms originalFailure
""")
    done = subprocess.run(["lean", "+" + VERSION, script.name], cwd=root,
                          env=dict(os.environ, LEAN_PATH=str(root)), text=True, timeout=60,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    names = ["descent", "worker", "workQueue", "readPresent", "originalFailure"]
    lines = done.stdout.strip().splitlines()
    require(done.returncode == 0 and len(lines) == len(names)
            and all(line in {f"'{n}' does not depend on any axioms",
                             f"'{n}' depends on axioms: [propext, Classical.choice, Quot.sound]"}
                    for n, line in zip(names, lines)), done.stdout[:950])
    return dict(version=VERSION, test_sha256=digest(script), claims=names,
                scope="signed_bounds_and_lookup_assuming_typed_guards")
