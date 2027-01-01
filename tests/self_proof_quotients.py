"""Guarded division and remainder in the unchanged v3 compiler.

The guest proves strict safety. Lean independently checks the signed arithmetic
lemma, assuming the guard facts. Correct transfer from CFG to these facts, the
VM, resource limits, and a result contract for each helper remain separate.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from guarantees import calls, digest, require, scope
from self_proof_lean import VERSION

SOURCE = Path(__file__).resolve().parents[1] / "compiler/compiler.bf2.json"
DIV, MOD, MUL = "vm.checked_div", "vm.checked_mod", "vm.checked_mul"
MIN = -(1 << 63)


def check_quotients(cli, guest, root, module, lean):
    def run(*args, reject=False):
        done = subprocess.run([cli, *args, "--json", "--full"], text=True, stdout=subprocess.PIPE,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest)), timeout=60)
        row = json.loads(done.stdout)
        require(done.returncode == int(reject) and not row.get("omitted"), (args, str(row)[:480]))
        return row

    source = json.loads(SOURCE.read_bytes())
    fns = {n["bind"]: n for n in source["declarations"] if n.get("bind") in (DIV, MOD, MUL)}
    original = {n["bind"]: n for n in module["declarations"] if n["bind"] in fns}
    names = {DIV: "quotient", MOD: "remainder", MUL: "wrappedProduct"}

    def build(label, defs, reject=False):
        wire = root / ("guard-" + label + ".wire.json")
        image = root / ("guard-" + label + ".bf")
        wire.write_text(json.dumps(dict(ir_version=2, name="guard", type_pool=source["type_pool"], declarations=defs)))
        reply = run("build-total", wire, image, reject=reject)
        if reject:
            require(not reply["success"] and not reply.get("total_proven") and not image.exists()
                    and "proof_scope" not in reply, (label, reply))
            diag, = reply["diagnostics"]
            require(diag["code"] in ("E_TOTAL_UNPROVEN", "E_COUNTEREXAMPLE")
                    and "overruled_proof" not in diag["details"], (label, diag))
            return wire, image, diag
        require(reply["total_proven"] and reply["success"] and not reply["diagnostics"]
                and reply["proof_scope"] == scope(image, guest) and reply["guest"]["cross_checked"]
                and reply["guest"]["compiler_sha256"] == digest(guest), reply)
        return wire, image, reply

    # New aliases ensure no dependence on a function name. Match the complete
    # body and signature, the actual guest node and the freshly stored proof.
    _, image, reply = build("renamed", [dict(fns[k], bind=v) for k, v in names.items()])
    inspect = run("inspect", image)
    require(inspect["program_id"] == reply["program_id"] == reply["guest"]["program_id"]
            and not inspect["partial"] and len(inspect["declarations"]) == len(reply["verification"]) == len(names),
            "incomplete quotient module")
    proved = {}
    for name, alias in names.items():
        fn, = [d for d in inspect["declarations"] if d["bind"] == alias]
        r, = [r for r in reply["verification"] if r["alias"] == alias]
        cert = r["certificate"]
        require(cert["status"] == "proven" and fn.pop("cert") == dict(cert, status="claimed", verdict="proven")
                and fn["node_id"] == r["node_id"] and inspect["aliases"][alias] == module["aliases"][name]
                and json.dumps(dict(fn, bind=name), sort_keys=True) == json.dumps(original[name], sort_keys=True), name)
        proved[name] = dict(node_id=fn["node_id"], solver=cert["solver"])

    # Each mutant must be refused statically AND fail at its specific witness.
    # A proof caught only by random checking does not count as a refusal here.
    failures = {}
    for name, label, block, ins, pos, value, args, code in (
        (DIV, "zero", 0, 0, 3, 1, [7, 0], "E_DIV_ZERO"),
        (DIV, "shift", 2, 0, 3, 62, [MIN, -1], "E_OVERFLOW"),
        (MOD, "other", 2, 1, 2, "$1", [MIN, -1], "E_OVERFLOW"),
        (MOD, "minus", 2, 2, 3, -2, [MIN, -1], "E_OVERFLOW"),
        (MUL, "either", 0, 2, 1, "and", [7, 0], "E_DIV_ZERO"),
        (MUL, "both", 2, 7, 1, "and", [MIN, -1], "E_OVERFLOW"),
        (MUL, "factor", 4, 0, 3, 2, [1 << 62, -1], "E_OVERFLOW"),
        (MUL, "wrongIndex", 2, 1, 2, "$1", [MIN, -1], "E_OVERFLOW"),
        (DIV, "bypass", 2, None, 2, None, [MIN, -1], "E_OVERFLOW"),
        (MOD, "early", 0, None, 2, None, [7, 0], "E_DIV_ZERO"),
        (DIV, "eager", 0, None, None, None, [7, 0], "E_DIV_ZERO"),
    ):
        test = deepcopy(fns[name])
        bs = test["body"]["b"]
        if pos is None:
            bs[0]["i"].append(bs[4]["i"].pop(0))
        elif ins is None:
            # Keep both successors reachable while swapping which path exits.
            bs[block]["t"][2:] = bs[block]["t"][2:][::-1]
        else:
            bs[block]["i"][ins][pos] = value
        wire, bad, diag = build(label, [test], reject=True)
        built = run("self-build", wire, bad, "--compiler", guest, "--cross-check")
        require(built["success"] and built["cross_checked"] and built["compiler_sha256"] == digest(guest)
                and built["sha256"] == digest(bad) and built["wire_sha256"] == digest(wire), label)
        calls(cli, bad, [(name, args, code)], built["program_id"])
        failures[label] = dict(refusal=diag["code"], witness=args, trap=code)

    evidence = None
    if lean:
        script = root / "GuardedQuotient.lean"
        script.write_text(LEMMA)
        done = subprocess.run(["lean", "+" + VERSION, script.name], cwd=root,
                              env=dict(os.environ, LEAN_PATH=str(root)), text=True, timeout=60,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        require(done.returncode == 0 and done.stdout.strip() ==
                "'guardedQuotient' depends on axioms: [propext, Classical.choice, Quot.sound]", done.stdout)
        evidence = dict(version=VERSION, test_sha256=digest(script), property="guard_facts_imply_safe_quotient")
    return dict(proofs=proved, scope=reply["proof_scope"], harness_sha256=digest(Path(__file__)),
                controls=failures, kernel=evidence)


LEMMA = """
def lo : Int := -9223372036854775808
def hi : Int := 9223372036854775807
def wrap (v : Int) : Int :=
  (v + 9223372036854775808) % 18446744073709551616 - 9223372036854775808

theorem guardedQuotient (x y : Int) (inRange : lo ≤ x ∧ x ≤ hi)
    (p q : Prop) (first : ¬ (p ∨ y = 0)) (second : ¬ ((x = lo ∧ y = -1) ∨ q)) :
    y ≠ 0 ∧ ¬ (x = lo ∧ y = -1) ∧ ¬ (wrap (x*y) = lo ∧ y = -1) := by
  have nonzero : y ≠ 0 := fun h => first (.inr h)
  have noBad : ¬ (x = lo ∧ y = -1) := fun h => second (.inl h)
  refine ⟨nonzero, noBad, ?_⟩
  rintro ⟨bad, rfl⟩
  unfold lo hi at *
  unfold wrap at bad
  rw [Int.mul_neg_one] at bad
  omega

#print axioms guardedQuotient
"""
