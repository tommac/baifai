"""Kernel tests of the inspected rank_def, rank_arg and rank_inst equations.

The reviewed v2 nodes (including contracts and dependencies) are pinned in
addition to projecting the actual instructions. The inspector, pure SSA
projection and shared primitive semantics are trusted. This is not a proof
that any ranking rule is sufficient to verify a program.
"""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from guarantees import digest, require
from self_proof_lean import VERSION

# SHA-256 of the complete canonical inspected declarations, including node ID.
PINS = {
    "rank_def": "b4a938226bb793e047793212d438b36446d1f54c219d69b95b96d500985efeae",
    "rank_arg": "c8ed5faf4a226d75752d4b9d8bb9faa4ce39b7b70e64a0745cb71ea0eb371e7e",
    "rank_inst": "1e047b6ffa60c25534399e74f739f72ad8e7bcd76cfd6448557d5aabb42a7cc2",
    "fallback": "cc2331c8a5413ad6423bebe275a1826183a4605a9a49aad70371d1c4c81c5e11",
    "empty": "4f47b9f0cb1966475dd452862a5b9159152d4ea4d357f5cab4ea4508d0ab3f3c",
}
SIG = {
    "rank_def": ("", "Row"),
    "rank_arg": ("(code index : Int)", "Op"),
    "rank_inst": ("(code : Int) (args : List Op)", "Bool"),
}


def inspect_nodes(module):
    all_nodes = module["declarations"]
    by_id = {"#" + n["node_id"]: n for n in all_nodes}
    require(len(by_id) == len(all_nodes) and module["ir_version"] == 2 and module["partial"] is False,
            "partial or duplicate ranking module")
    nodes = {name: by_id[module["aliases"][name]] for name in SIG}
    nodes["fallback"] = by_id[nodes["rank_def"]["body"]["b"][1]["i"][0][2]]
    nodes["empty"] = by_id[nodes["fallback"]["body"]["b"][0]["i"][1][2]]
    for name, n in nodes.items():
        data = json.dumps(n, sort_keys=True, separators=(",", ":")).encode()
        require(hashlib.sha256(data).hexdigest() == PINS[name], ("changed helper evidence", name))
    return nodes


def project(nodes, name, region):
    """Unfold the acyclic edges and substitute each jump's actual arguments."""
    blocks = nodes[name][region]["b"]
    refs = {"#" + n["node_id"]: k for k, n in nodes.items()}
    visited = set()

    def at(index, env, slots=()):
        visited.add(index)
        b = blocks[index]
        require(len(b["p"]) == len(slots), (index, slots))
        env = dict(env)
        env.update({f"^{i}": x for i, x in enumerate(slots)})

        def val(x):
            if type(x) is bool:
                return "true" if x else "false"
            return f"({x} : Int)" if type(x) is int else env[x]

        # Only the rank_def call produces a Row. Slot 1 of the Row
        # returns the whole instruction, whose own slot 1 is its opcode.
        rows = {k for k, v in env.items() if v.startswith("(body_rank_def ")}
        for reg, op, *args in b["i"]:
            if op == "call":
                ref, *args = args
                target = refs[ref]
                require(target in ("rank_def", "fallback"), ref)
                term = "fallback" if target == "fallback" else "body_rank_def " + " ".join(map(val, args))
                if target == "rank_def":
                    rows.add(f"%{reg}")
            elif op == "proj":
                slot, arg = args
                term = val(arg) + {0: ".1", 1: ".2", 6: ".2.2.2.2.2.2"}[slot]
                # Second field of an instruction (rather than of a pair).
                if slot == 1 and arg != "$1" and arg not in rows:
                    term += ".1"
            elif op == "copy":
                term = val(args[0])
            else:
                a, c = map(val, args)
                if op == "eq" and args[0] == "$ret":
                    term = f"{a} = {c}"
                else:
                    term = {
                        "tup": f"{a}, {c}", "map_get": f"{a} {c}", "list_get": f"readArg {a} {c}",
                        "eq": f"decide ({a} = {c})", "ne": f"decide ({a} ≠ {c})",
                        "lt": f"decide ({a} < {c})", "ge": f"decide ({a} ≥ {c})",
                        "and": f"{a} && {c}", "or": f"{a} || {c}",
                    }[op]
            env[f"%{reg}"] = f"({term})"

        tag, subject, *arms = b["t"]
        if tag == "jmp":
            dest, *args = subject
            return at(dest, env, list(map(val, args)))
        v = val(subject)
        if tag == "ret":
            return v
        if tag == "br":
            (yes,), (no,) = arms
            return f"(if {v} then {at(yes, env)} else {at(no, env)})"
        require(tag == "match", tag)
        ((absent,), (present,)), = arms
        return (f"(match {v} with | none => {at(absent, env, ['()'])} "
                f"| some found => {at(present, env, ['found'])})")

    expr = at(0, {"$0": "m", "$1": "op", "$2": "code", "$3": "args" if name == "rank_inst" else "index",
                  "$ret": "ret"})
    require(len(visited) == len(blocks), "unmodeled helper block")
    return expr


HEADER = """
set_option autoImplicit false
abbrev Op := Int × Int
abbrev Inst := Int × Int × Int × Int × String × List UInt8 × List Op
abbrev Row := Int × Inst
abbrev Defs := Int → Option Row
def fallback : Inst := (0, 3, 0, 0, "", [], [])
def missing : Op := (-1, 0)
def readArg (xs : List Op) (i : Int) := if i < 0 then none else xs[i.toNat]?
"""

CLAIMS = """
def wantedDef (m : Defs) (op : Op) : Row :=
  if op.1 = 6 then (m op.2).getD (-1, fallback) else (-1, fallback)
def wantedArg (r : Row) (code index : Int) : Op :=
  if r.1 ≥ 0 ∧ r.2.2.1 = code then (readArg r.2.2.2.2.2.2.2 index).getD missing else missing
def wantedInst (r : Row) (code : Int) (args : List Op) : Bool :=
  decide (r.1 ≥ 0 ∧ r.2.2.1 = code ∧ r.2.2.2.2.2.2.2 = args)

theorem defExact (m : Defs) (op : Op) (ret : Row) :
    body_rank_def m op = wantedDef m op ∧
    (post_rank_def m op ret ↔ ret = wantedDef m op) := by
  unfold body_rank_def post_rank_def wantedDef
  by_cases tag : op.1 = 6 <;> cases h : m op.2 <;> simp [tag, h]

theorem argExact (m : Defs) (op : Op) (code index : Int) (ret : Op) :
    body_rank_arg m op code index = wantedArg (wantedDef m op) code index ∧
    (post_rank_arg m op code index ret ↔ ret = wantedArg (wantedDef m op) code index) := by
  unfold body_rank_arg post_rank_arg wantedArg
  rw [(defExact m op (-1, fallback)).1]
  generalize wantedDef m op = r
  by_cases ok : r.1 ≥ 0
  · have h : ¬ r.1 < 0 := by omega
    by_cases eq : r.2.2.1 = code <;> cases get : readArg r.2.2.2.2.2.2.2 index <;>
      simp [missing, h, ok, eq, get]
  · have h : r.1 < 0 := by omega
    simp [missing, h, ok]

theorem instExact (m : Defs) (op : Op) (code : Int) (args : List Op) (ret : Bool) :
    body_rank_inst m op code args = wantedInst (wantedDef m op) code args ∧
    (post_rank_inst m op code args ret ↔ ret = wantedInst (wantedDef m op) code args) := by
  unfold body_rank_inst post_rank_inst wantedInst
  rw [(defExact m op (-1, fallback)).1]
  generalize wantedDef m op = r
  by_cases ok : r.1 ≥ 0
  · have h : ¬ r.1 < 0 := by omega
    simp [h, ok]
  · have h : r.1 < 0 := by omega
    simp [h, ok]

def witness : Defs := fun _ => some (0, 0, 31, 0, 0, "", [], [(6, 9)])
theorem rejectDef : ¬ post_rank_def witness (6, 0) (bad_rank_def witness (6, 0)) := by
  rw [(defExact witness (6, 0) _).2]
  intro h
  have e := congrArg Prod.fst h
  change (-1 : Int) = 0 at e
  contradiction
theorem rejectArg : ¬ post_rank_arg witness (6, 0) 31 0 (bad_rank_arg witness (6, 0) 31 0) := by
  rw [(argExact witness (6, 0) 31 0 _).2]
  decide +kernel
theorem rejectInst : ¬ post_rank_inst witness (6, 0) 31 [] (bad_rank_inst witness (6, 0) 31 []) := by
  rw [(instExact witness (6, 0) 31 [] _).2]
  decide +kernel
"""


def check_rank(root, module):
    nodes = inspect_nodes(module)
    refusals = []
    for name in SIG:
        for region in ("body", "post"):
            trial = deepcopy(module)
            node, = [n for n in trial["declarations"] if n["node_id"] == nodes[name]["node_id"]]
            node[region]["b"][-1]["t"] = ["ret", True]
            try:
                inspect_nodes(trial)
            except AssertionError:
                refusals.append([name, region])
            else:
                raise AssertionError(("changed helper granted a result", name, region))
    broken = deepcopy(nodes)
    broken["rank_def"]["body"]["b"][0]["i"][1][-1] = 5
    broken["rank_arg"]["body"]["b"][2]["i"][2][-1] = 1
    broken["rank_inst"]["body"]["b"][2]["i"][-1][1] = "or"
    lines = [HEADER]
    for name, (extra, out) in SIG.items():
        for prefix, region, selected in (("body", "body", nodes), ("post", "post", nodes), ("bad", "body", broken)):
            args = f"(m : Defs) (op : Op) {extra}"
            if region == "post":
                args += f" (ret : {out})"
            ty = "Prop" if region == "post" else out
            lines.append(f"def {prefix}_{name} {args} : {ty} := {project(selected, name, region)}")
    lines.append(CLAIMS)
    names = {"defExact", "argExact", "instExact", "rejectDef", "rejectArg", "rejectInst"}
    lines += [f"#print axioms {n}" for n in sorted(names)]
    script = root / "RankTest.lean"
    script.write_text("\n".join(lines) + "\n")
    proc = subprocess.run(["lean", "+" + VERSION, script.name], cwd=root,
                          env=dict(os.environ, LEAN_PATH=str(root)), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, timeout=60)
    require(proc.returncode == 0 and "sorry" not in proc.stdout, proc.stdout[:1700])
    printed = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                         proc.stdout, re.M)
    require(len(printed) == len(names) and {n for n, _ in printed} == names, proc.stdout)
    axioms = {a for _, used in printed for a in used.split(", ") if a}
    require(axioms <= {"propext", "Quot.sound", "Classical.choice"}, sorted(axioms))
    return dict(version=VERSION, program_id=module["program_id"], covered=sorted(SIG), refused=refusals,
                node_ids={n: f["node_id"] for n, f in nodes.items()}, claims=sorted(names), axioms=sorted(axioms),
                harness_sha256=digest(Path(__file__)), test_sha256=digest(script),
                scope="inspected_partial_map_and_argument_selection_under_shared_operations")
