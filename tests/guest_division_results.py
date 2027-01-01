"""Lean and VM tests for two exact v3 compiler entries, without changing strict verdicts.

Run tests/guest_division_results.py CLI GUEST PROVER. The inspector, this finite
projection and the opcode meanings remain trusted. No VM refinement follows.
"""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from guarantees import digest, require
from self_proof import control, same
from self_proof_lean import VERSION

IMAGE = "e1ecab6985814e6b205fd3bec2028c1e03b266cdecf5625962798b85ef128beb"
PROGRAM = "ba3381b63177506f8b635c9616c8117d9264a296852677ccd5f2d47039d634c2"
SAFE_DIV = "d44e902c228f837af0ae30f879d5339cf135ad04326e5b23bb13c73b7f8f5ff8"
NODES = {
    "div": "9c05b9c61c10c16f84dbcb3cd8ab1150e7b23ef1ca70a5e382bf0e9133fec75d",
    "mod": "1e44078dfe87197673512f19385d0944b33bc98298a595d6391e314d95326778",
}
MIN, MAX = -(1 << 63), (1 << 63) - 1


def errors(op):
    noun = "division" if op == "div" else "modulo"
    return f"E_DIV_ZERO: {noun} by zero in '{op}'", f"E_OVERFLOW: signed 64-bit overflow in '{op}'"


def project(module, op):
    """Accept a complete five-block graph only, including tags and error messages."""
    name = "vm.checked_" + op
    node = NODES[op]
    require(module["aliases"][name] == "#" + node, name)
    rows = [f for f in module["declarations"] if f.get("bind") == name or f.get("node_id") == node]
    require(len(rows) == 1, name)
    fn = rows[0]
    zero, overflow = errors(op)
    result = {"sum": ["str", "i64"]}

    def block(*instructions, end):
        return dict(i=list(instructions), p=[], t=end)

    blocks = [
        block([0, "eq", "$1", 0], end=["br", "%0", [1], [2]]),
        block([1, "const_str", zero], [2, "inj", 0, result, "%1"], end=["ret", "%2"]),
        block([3, "shl", 1, 63], [4, "eq", "$0", "%3"], [5, "eq", "$1", -1],
              [6, "and", "%4", "%5"], end=["br", "%6", [3], [4]]),
        block([7, "const_str", overflow], [8, "inj", 0, result, "%7"], end=["ret", "%8"]),
        block([9, op, "$0", "$1"], [10, "inj", 1, result, "%9"], end=["ret", "%10"]),
    ]
    require(same(fn, {"bind": name, "node_id": node, "k": "fn", "eff": [],
                      "in": ["i64", "i64"], "out": result, "body": {"b": blocks}}), name)
    # Only literals checked above are printed into Lean. Do not interpolate unchecked guest text.
    fn_name = {"div": "quotient", "mod": "remainder"}[op]
    return f"""def {fn_name} (x y : Int) : Option Reply :=
  if y = 0 then some (.inl "{zero}")
  else if x = ((1 : Int64) <<< (63 : Int64)).toInt ∧ y = -1 then
    some (.inl "{overflow}")
  else raw Int.t{op} x y
"""


def negative_graphs(module, op):
    name = "vm.checked_" + op
    fn, = [f for f in module["declarations"] if f.get("bind") == name]
    for label, path, value in (
        ("branch", (0, "t", 2), [2]), ("literal type", (0, "i", 0, 3), False),
        ("wrong message", (1, "i", 0, 2), "overflow"), ("shift", (2, "i", 0, 3), 62),
        ("missing guard", (2, "i", 3, 1), "or"), ("wrong tag", (3, "i", 1, 2), 1),
        ("other operation", (4, "i", 0, 1), "mod" if op == "div" else "div"),
        ("wrong operand", (4, "i", 0, 3), "$0"),
    ):
        bad = deepcopy(fn)
        parent = bad["body"]["b"]
        for key in path[:-1]:
            parent = parent[key]
        parent[path[-1]] = value
        control(lambda: project(dict(module, declarations=[bad]), op), label)
    control(lambda: project(dict(module, declarations=[dict(fn, pre={"b": []})]), op), "changed domain")
    control(lambda: project(dict(module, aliases={name: "#0"}), op), "changed alias")
    control(lambda: project(dict(module, declarations=[fn, fn]), op), "duplicate")


PROOF = r"""
namespace GuestDivision
open BAIFAIProver.SafeDiv

-- None is a trap. The two sum constructors are the error and value tags.
abbrev Reply := String ⊕ Int
def raw (op : Int → Int → Int) (x y : Int) : Option Reply :=
  if y = 0 ∨ (x = lo ∧ y = -1) then none
  else if Fits (op x y) then some (.inr (op x y)) else none

-- Reconstructed from the two inspected declarations by the test.
PROJECT

-- The contract for remainder uses reconstruction with the truncated quotient.
def required (x y : Int) : Reply × Reply :=
  if y = 0 then
    (.inl "E_DIV_ZERO: division by zero in 'div'", .inl "E_DIV_ZERO: modulo by zero in 'mod'")
  else if x = lo ∧ y = -1 then
    (.inl "E_OVERFLOW: signed 64-bit overflow in 'div'", .inl "E_OVERFLOW: signed 64-bit overflow in 'mod'")
  else (.inr (x.tdiv y), .inr (x - y * x.tdiv y))

example : (quotient 7 3, remainder 7 3) = (some (.inr 2), some (.inr 1)) := by decide +kernel

theorem ordinary (x y : Int) (hx : Fits x) (hy : Fits y) (nz : y ≠ 0)
    (ok : ¬ (x = lo ∧ y = -1)) :
    Fits (x.tdiv y) ∧ Fits (x.tmod y) ∧ (x.tmod y).natAbs < y.natAbs := by
  have small : (x.tmod y).natAbs < y.natAbs := by
    rw [Int.natAbs_tmod]
    exact Nat.mod_lt _ (Int.natAbs_pos.mpr nz)
  refine ⟨?_, ?_, small⟩
  · by_cases h : y = -1
    · subst y
      exact (minus_one x hx (by omega)).2
    · exact div_fits x y hx (by omega)
  · unfold Fits at hx hy ⊢
    unfold lo hi at hx hy ⊢
    omega

theorem exactPair (x y : Int) (hx : Fits x) (hy : Fits y) :
    (quotient x y, remainder x y) =
      (some (required x y).1, some (required x y).2) := by
  have shift : ((1 : Int64) <<< (63 : Int64)).toInt = lo := by decide +kernel
  by_cases zero : y = 0
  · simp [quotient, remainder, required, zero]
  by_cases bad : x = lo ∧ y = -1
  · simp [quotient, remainder, required, bad]
  obtain ⟨q, r, _⟩ := ordinary x y hx hy zero bad
  simp only [quotient, remainder, required, shift, ite_eq_right zero, ite_eq_right bad, raw, ite_eq_right (not_or_intro zero bad), ite_eq_left q, ite_eq_left r]
  rw [Int.tmod_def]

theorem allInputs (x y : Int64) :
    (quotient x.toInt y.toInt, remainder x.toInt y.toInt) =
      (some (required x.toInt y.toInt).1, some (required x.toInt y.toInt).2) :=
  exactPair _ _ (word_fits x) (word_fits y)

#print axioms ordinary
#print axioms exactPair
#print axioms allInputs
end GuestDivision
"""


def kernel(folder, model, declarations):
    script = folder / "GuestDivision.lean"

    def check(source):
        script.write_text(model + PROOF.replace("PROJECT", source))
        return subprocess.run(["lean", "+" + VERSION, script.name], cwd=folder, env=dict(os.environ, LEAN_PATH=str(folder)),
                              text=True, capture_output=True, timeout=90)

    # Preserve the statement and mutate a projected implementation for each result.
    for before, after in (("raw Int.tdiv", "raw Int.tmod"), ("raw Int.tmod", "raw Int.tdiv")):
        bad = check(declarations.replace(before, after))
        failed = set(re.findall(r"^'GuestDivision\.(\w+)' depends on axioms: \[[^\]]*\bsorryAx\b", bad.stdout, re.M))
        require(bad.returncode == 1 and "decide" in bad.stdout and "false" in bad.stdout
                and failed == {"exactPair", "allInputs"}, ("kernel control", bad.stdout[-1360:]))
    run = check(declarations)
    require(run.returncode == 0 and "sorry" not in run.stdout and "warning:" not in run.stdout, run.stdout[-1600:])
    claims = re.findall(r"^'GuestDivision\.(\w+)' depends on axioms: \[([^\]]*)\]$", run.stdout, re.M)
    require(len(claims) == 3 and {n for n, _ in claims} == {"ordinary", "exactPair", "allInputs"}, run.stdout)
    for name, axioms in claims:
        require(set(axioms.split(", ")) <= {"propext", "Classical.choice", "Quot.sound"}, (name, axioms))
    return {"lean": VERSION, "script_sha256": digest(script), "axioms": dict(claims)}


def observe(cli, guest, env):
    samples = [MIN, MIN + 1, -121, -7, -3, -2, -1, 0, 1, 2, 3, 7, 121, MAX - 1, MAX]
    requests = [{"id": 0, "method": "load", "params": {"path": str(guest)}}]
    expected = []
    for op in NODES:
        zero, overflow = errors(op)
        for a in samples:
            for b in samples:
                if b == 0 or (a, b) == (MIN, -1):
                    value = {"tag": 0, "val": zero if b == 0 else overflow}
                else:
                    q = (abs(a) // abs(b)) * (-1 if (a < 0) != (b < 0) else 1)
                    value = {"tag": 1, "val": q if op == "div" else a - b * q}
                params = {"alias": "vm.checked_" + op, "args": [{"i64": a}, {"i64": b}]}
                requests.append({"id": len(requests), "method": "call_export", "params": params})
                expected.append(value)
    # A fresh serve process for each row bounds the work per load.
    for start in range(0, len(expected), len(samples)):
        end = start + len(samples)
        batch = requests[:1] + requests[1 + start:1 + end]
        proc = subprocess.run([cli, "serve"], input="".join(json.dumps(q) + "\n" for q in batch), text=True,
                              stdout=subprocess.PIPE, env=env, timeout=90, check=True)
        replies = [json.loads(line) for line in proc.stdout.splitlines()]
        require(same([r["id"] for r in replies], [r["id"] for r in batch]), "missing or reordered replies")
        require(all(r["ok"] is True for r in replies) and replies[0]["result"]["program_id"] == PROGRAM,
                "wrong module or call failed")
        for i, value in enumerate(expected[start:end], 1):
            require(same(replies[i]["result"]["value"], value), (batch[i], replies[i], value))
    require(len(expected) == 450, "incomplete boundary grid")
    return len(expected)


def test(cli, guest, prover):
    model = (prover / "formal/BAIFAIProver/SafeDiv.lean").read_bytes()
    require(hashlib.sha256(model).hexdigest() == SAFE_DIV, "review the companion model")
    harness = Path(__file__).resolve()
    stamp, before = digest(harness), digest(cli)
    require(digest(guest) == IMAGE, "review this guest")
    env = dict(os.environ, BAIFAI_COMPILER=str(guest))
    module = json.loads(subprocess.check_output([cli, "inspect", guest, "--full", "--json"], env=env, timeout=60))
    require(module["program_id"] == PROGRAM and module["partial"] is False and not module.get("omitted"), "wrong v3")
    declarations = "".join(project(module, op) for op in NODES)
    for op in NODES:
        negative_graphs(module, op)
    with tempfile.TemporaryDirectory() as folder:
        proof = kernel(Path(folder), model.decode(), declarations)
    count = observe(cli, guest, env)
    require(digest(guest) == IMAGE and digest(cli) == before, "inputs changed during proof")
    require(digest(harness) == stamp, "test changed during proof")
    return dict(harness_sha256=stamp, safe_div_sha256=SAFE_DIV, guest_sha256=IMAGE, cli_sha256=before, program_id=PROGRAM, nodes=NODES, proof=proof,
                property="typed division and remainder results in projected i64 semantics",
                vm_samples=count, vm_refinement="unproven", native_refinement="unproven",
                strict_guest_obligations="unchanged")


if __name__ == "__main__":
    print(json.dumps(test(*(Path(p).resolve() for p in sys.argv[1:])), sort_keys=True))
