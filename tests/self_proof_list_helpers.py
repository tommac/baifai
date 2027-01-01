"""Test inspected list walk equations under shared pure lookups, rank_inst and fold."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from guarantees import digest, require
from self_proof_lean import VERSION

PINS = {
    "list_walk_block": "44cbe211d88e68ccdd68f757af8fe30176d1fab3991929e01e84c78bd97d740b",
    "list_walk_step": "2b0b3e7a3add52780ba2a1f7a65144c478f59191464878a4d7b4d8f34d8a1ca7",
}


def project(fn, region):
    blocks = fn[region]["b"]
    step = fn["bind"] == "list_walk_step"
    visited = set()

    def at(index, env, slots=()):
        visited.add(index)
        b = blocks[index]
        require(len(slots) == len(b["p"]), index)
        env = dict(env)
        env.update({f"^{i}": x for i, x in enumerate(slots)})

        def val(x):
            if type(x) is bool:
                return str(x).lower()
            return f"({x} : Int)" if type(x) is int else env[x]

        for reg, op, *args in b["i"]:
            if op == "call":
                term = ("rank " if step else "foldFn ") + " ".join(map(val, args[1:]))
            elif op == "proj":
                field, target = args
                v = val(target)
                if v == "inst":
                    term = {1: "code", 2: "kind", 6: "args"}[field]
                elif v == "block":
                    term = {4: "items", 5: "terminal"}[field]
                elif v == "(terminal)" and field == 0:
                    term = "tag"
                else:
                    require(field == 1 and v in ("xs", "i"), args)
                    term = v + ".2"
            elif op == "list_of":
                term = "[" + ", ".join(map(val, args[1:])) + "]"
            elif op in ("copy", "not"):
                term = ("!" if op == "not" else "") + val(args[0])
            else:
                a, c = map(val, args)
                if args[0] == "$ret":
                    require(op == "eq", op)
                    term = f"{a} = {c}"
                else:
                    term = {"eq": f"decide ({a} = {c})", "ne": f"decide ({a} ≠ {c})",
                            "lt": f"decide ({a} < {c})", "gt": f"decide ({a} > {c})",
                            "tup": f"{a}, {c}", "and": f"{a} && {c}", "or": f"{a} || {c}",
                            "list_get": f"{a} {c}", "map_get": f"{a} {c}"}[op]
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
        x = f"found{index}"
        return (f"(match {v} with | none => {at(absent, env, ['()'])} "
                f"| some {x} => {at(present, env, [x])})")

    names = "ok inst defs xs i hit" if step else "ok idx block defs xs i miss"
    result = at(0, dict({f"${j}": n for j, n in enumerate(names.split())}, **{"$ret": "ret"}))
    require(visited == set(range(len(blocks))), visited)
    return result


HEADER = """
set_option autoImplicit false
abbrev Op := Int × Int
variable (ok : Bool) (defs items : Nat) (xs i : Op) (hit : Bool)
variable (code kind idx tag : Int) (args : Int → Option Op) (miss : Int → Option Bool)
variable (rank : Nat → Op → Int → List Op → Bool)
variable (foldFn : Nat → Bool → Nat → Op → Op → Bool → Bool)
"""


def check_list_helpers(root, module):
    nodes = {f["bind"]: f for f in module["declarations"] if f.get("bind") in PINS}
    lines = [HEADER]
    names = set()
    for name, pin in PINS.items():
        fn = nodes[name]
        require(hashlib.sha256(json.dumps(fn, sort_keys=True).encode()).hexdigest() == pin, name)
        step = name == "list_walk_step"
        bad = deepcopy(fn)
        if step:
            bad["body"]["b"][2]["i"][1][-1] = 97
        else:
            bad["body"]["b"][0]["i"][3][-1] = 3
        proof = ("cases ok <;> cases hit <;> by_cases h : code = 96 <;> by_cases k : kind = 1 <;> "
                 "cases a : args i.2 <;> cases b : args xs.2 <;> simp [h, k, a, b]") if step else (
                 "cases ok <;> by_cases h : tag = 4 <;> cases a : miss idx <;> simp [h, a]")
        post = project(fn, "post")
        body = project(fn, "body")
        lines.append(f"theorem {name} : {post.replace('ret', body)} := by\n  {proof}")
        witness = ("let ok := true\n  let code := (96 : Int)\n  let kind := (1 : Int)\n  let hit := true\n"
                   "  let args := fun _ : Int => some xs\n  let rank := fun (_ : Nat) (_ : Op) (_ : Int) (_ : List Op) => true") if step else (
                   "let ok := true\n  let tag := (4 : Int)\n  let miss := fun _ : Int => (none : Option Bool)\n"
                   "  let foldFn := fun (_ : Nat) (_ : Bool) (_ : Nat) (_ _ : Op) (_ : Bool) => true")
        failed = post.replace("ret", project(bad, "body"))
        lines.append(f"theorem bad_{name} :\n  {witness}\n  ¬ {failed} := by simp")
        names.update((name, "bad_" + name))
    lines += [f"#print axioms {n}" for n in sorted(names)]
    script = root / "ListHelperTest.lean"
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
    return dict(version=VERSION, claims=sorted(names), axioms=sorted(axioms),
                node_ids={k: v["node_id"] for k, v in nodes.items()},
                test_sha256=digest(script), harness_sha256=digest(Path(__file__)),
                scope="inspected_list_helper_postconditions_under_shared_pure_operations")


def check_linked_list_helpers(run, cli, guest, root):
    verifier = cli.parent / "2/verifier.bf"
    identity = digest(verifier)
    require(identity == digest(cli.parent / "1/verifier.bf"), "verifier stages disagree")
    src, raw = (root / ("walk-helpers" + ext) for ext in (".bfc", ".bf"))
    src.write_text('!bf2 helper\n!use "verifier.bf" (@list_walk_step @list_walk_block)\n')
    built = run("assemble", src, raw, "--link", verifier)
    view = run("inspect", raw)
    require(built["success"] and not built["diagnostics"] and not view["partial"]
            and built["guest"]["compiler_sha256"] == digest(guest)
            and built["guest"]["cross_checked"] and built["guest"]["sha256"] == digest(raw)
            and built["guest"]["program_id"] == view["program_id"] == built["program_id"],
            "wrong verifier helper scope")
    result = check_list_helpers(root, view)
    require(all(view["aliases"][name] == "#" + node for name, node in result["node_ids"].items()),
            "helper alias mismatch")
    return dict(result, verifier_sha256=identity, program_id=view["program_id"])
