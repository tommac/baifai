"""Independently replay the verifier's one-block SSA equality rule.

The inspected, well-typed regions, register discipline, stable definitions of
calls and pure deterministic instruction semantics are the trusted boundary.
This does not prove the verifier implementation, totality or native lowering.
"""
import json
from pathlib import Path
import re
import subprocess

from guarantees import digest, require
from self_proof_lean import VERSION

PROOF = Path(__file__).with_suffix(".lean")
VERIFIER = PROOF.parents[1] / "toolchain/verifier.bfc"
PIN = "37c3b92e5385eb3f6300eed665731f795440871b5202a472c9887bb77a09c105"
SOLVER = "native-total-ssa-composition"


def inputs():
    return [Path(__file__), PROOF, VERIFIER]


def register(token):
    require(isinstance(token, str) and re.fullmatch(r"%(0|[1-9][0-9]*)", token), token)
    return int(token[1:])


def project(node, ids):
    require(not node["eff"] and "pre" not in node and "dec" not in node, node["bind"])
    b, = node["body"]["b"]
    p, = node["post"]["b"]
    for block in b, p:
        require(block.keys() == {"p", "i", "t"} and not block["p"]
                and len(block["t"]) == 2 and block["t"][0] == "ret", "not a plain return")
    dst, op, left, right = p["i"][-1]
    require(type(dst) is int and dst >= 0 and op == "eq" and left == "$ret", "wrong equality")

    def intern(inst):
        key = json.dumps(inst, sort_keys=True, separators=(",", ":"))
        require('"$ret"' not in key, "prefix reads result")
        return ids.setdefault(key, len(ids))

    body = list(map(intern, b["i"]))
    post = list(map(intern, p["i"][:-1]))
    return (body, register(b["t"][1]), post, register(right), dst, register(p["t"][1]))


def check(root, nodes, credited):
    pins = list(map(digest, inputs()))
    require(pins[-1] == PIN, "unreviewed total SSA verifier")
    ids, rows, bound = {}, [], {}
    for name, report in sorted(credited.items()):
        n = nodes[name]
        if report["solver"] != SOLVER or len(n["body"]["b"]) != 1:
            continue
        require(n["node_id"] == report["node_id"], "wrong SSA implementation")
        body, result, post, rhs, dst, end = project(n, ids)
        rows.append(f"  ⟨{body}, {result}, {post}, {rhs}, {dst}, {end}⟩")
        bound[name] = report["node_id"]
    require(len(bound) == {28:13, 29:14, 31:16}[len(credited)]
            and ("json.push_node" in bound) == (len(credited) >= 29), "wrong SSA coverage")
    data = "def rows : List Row := [\n" + ",\n".join(rows) + "\n]\n"
    data += """
def rejectsChanges (r : Row) : Bool :=
  !(accepts { r with post := r.post ++ [0] }) &&
  !(accepts { r with rhs := r.rhs + 1 }) &&
  !(accepts { r with exit := r.exit + 1 })
theorem allChecked : rows.all accepts = true ∧ rows.all rejectsChanges = true := by decide
theorem everyChecked (r : Row) (hr : r ∈ rows) (step : Op V) (s t : File V)
    (done : run step r.body s = some t) (fuel : Nat) :
    r.eqDst = r.exit ∧ replay step (t r.result) r.rhs r.post s fuel =
      if fuel < r.body.length + 2 then .refused else .answer true :=
  exact r (List.all_eq_true.mp allChecked.1 r hr) step s t done fuel
#print axioms everyChecked
#print axioms hitExact
#print axioms forged
"""
    src = root / "Repeat.lean"
    src.write_text(PROOF.read_text().replace("-- ROWS", data))
    stamp = digest(src)
    report = subprocess.run(["lean", "+"+VERSION, "-j1", src.name], cwd=root,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120)
    facts = re.findall(r"'Repeat\.(\w+)' depends on axioms: \[([^]]*)\]", report.stdout)
    require(report.returncode == 0 and len(facts) == 6 and "sorry" not in report.stdout
            and {k for k, _ in facts} == {"hitExact", "forged", "everyChecked", "exact", "preservesAppend", "sameTuple"}
            and all(set(xs.split(", ")) <= {"propext","Quot.sound","Classical.choice"} for _,xs in facts)
            and stamp == digest(src) and pins == list(map(digest, inputs())), report.stdout[:700])
    return dict(node_ids=bound, instructions=len(ids), rejected=len(bound)*3,
                lean_sha256=stamp, verifier_sha256=PIN, axioms=dict(facts),
                scope="conditional result equality and local budget under shared pure semantics")
