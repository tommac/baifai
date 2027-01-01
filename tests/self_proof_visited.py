"""Check the original two graph loops and their visited-set invariants."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from guarantees import digest, require, scope
from self_proof_lean import VERSION

REACH = "check.can_reach_dag"
DOM = "check.compute_dominators"
PINS = {
    REACH: "1188dea8a4b7a323f53281667e5555cb82979d68ef90e8f33db37ae2aeaf6e94",
    DOM: "f110821f1122d43d49b0f0d750ac09703f9a6edbfb29c8eef7c7187abf465c0e"
}


def visited_trials(module):
    names = {ref: name for name, ref in module["aliases"].items()}
    original = {node["bind"]: node for node in module["declarations"] if node.get("bind")}
    nodes = {}

    def visit(name):
        if name in nodes:
            return
        node = deepcopy(original[name])
        require(module["aliases"][name] == "#" + node.pop("node_id") and node["k"] == "fn"
                and node["eff"] == [] and "pre" not in node and "post" not in node, name)
        node["bind"] = "copy." + name
        nodes[name] = node
        for block in node["body"]["b"]:
            for inst in block["i"]:
                if inst[1] == "call":
                    callee = names[inst[2]]
                    visit(callee)
                    inst[2] = "@copy." + callee

    visit(REACH)
    visit(DOM)
    require(len(nodes) == 12, list(nodes))
    controls, extra = {}, []

    def change(name, alias):
        node = deepcopy(nodes[name])
        node["bind"] = alias
        controls[alias] = node
        return node["body"]["b"]

    def helper(name, alias):
        node = deepcopy(nodes[name])
        node["bind"] = alias
        extra.append(node)
        return node["body"]["b"]

    # A changed return is irrelevant to the termination argument.
    helper(REACH, "changedReturn")[16]["t"][1] = False
    change(REACH, "outsideStart")[0]["i"][2][1] = "le"
    change(REACH, "misplacedBit")[7]["i"][1][1] = "ne"
    change(REACH, "differentVertex")[6]["i"][0][3] = 0
    change(REACH, "zeroRank")[6]["t"][1][-1] = 0
    change(REACH, "staleRank")[12]["t"][1][-1] = "%22"
    change(REACH, "oldCursor")[12]["t"][1][1] = "%19"
    change(REACH, "wrongStep")[12]["i"][0][-1] = 2
    change(REACH, "wrongClamp")[12]["i"][2][1] = "gt"
    change(REACH, "wrongDebit")[12]["i"][3][-1] = "%19"
    change(REACH, "shortLimit")[12]["i"][3][2] = 0
    change(REACH, "lateGuard")[8]["i"][-1][1] = "gt"
    change(REACH, "negativeVertex")[13]["i"][2][1] = "le"
    change(REACH, "highVertex")[13]["i"][3][1] = "le"
    change(REACH, "unguardedAppend")[13]["t"] = ["br", "%48", [15], [14]]
    change(REACH, "forgottenMark")[17]["i"][3][-1] = False
    change(REACH, "staleBits")[15]["t"][1][3] = "%21"
    change(REACH, "wrongBit")[17]["i"][0][-1] = 0
    change(REACH, "wrongItem")[17]["i"][1][-1] = 0
    change(REACH, "mispairedState")[17]["i"][4][3:] = ["%55", "%33"]
    change(REACH, "extraEdge")[17]["t"] = ["br", "%52", [11, "%57", "%54", "%56", "%58"],
                                             [11, "%57", "%54", "%33", "%58"]]
    change(DOM, "emptyStart")[0]["i"][1][1] = "lt"
    change(DOM, "unsetSeed")[7]["i"][0][-1] = False
    change(DOM, "shortMarks")[5]["t"][1][4] = "%12"
    change(DOM, "invalidInitialRow")[5]["i"][0][1:] = ["list_of", "i64", -1]
    change(DOM, "invalidStoredItem")[12]["i"][1][-1] = "%0"
    change(DOM, "invalidStoredBound")[11]["i"][3][1] = "le"
    change(DOM, "mispairedRow")[16]["i"][1][3] = "%22"
    change(DOM, "lostMark")[19]["t"][1][3] = "%65"
    helper("ir.bool_u", "falseReader")[2]["t"][1] = False
    change(REACH, "forgedReader")[17]["i"][0][2] = "@falseReader"
    helper("ir.set_bool_u", "noWriter")[2]["t"][1] = "$0"
    change(REACH, "forgedWriter")[17]["i"][3][2] = "@noWriter"
    helper("ir.i64list_u", "rowFallback")[1]["i"][0][1:] = ["list_of", "i64", -1]
    changed = change(DOM, "forgedRows")
    changed[12]["i"][0][2] = changed[16]["i"][1][2] = "@rowFallback"
    helper("sha256.word_u", "invalidFallback")[1]["t"][1] = -1
    change(DOM, "forgedVertex")[19]["i"][0][2] = "@invalidFallback"
    return list(nodes.values()) + extra, controls


def check_visited(cli, guest, root, module, lean):
    def run(*args, reject=False):
        proc = subprocess.run([cli, *args, "--json", "--full"], text=True, stdout=subprocess.PIPE,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest)), timeout=90)
        row = json.loads(proc.stdout)
        require(proc.returncode == int(reject) and not row.get("omitted"), (args, str(row)[:700]))
        return row

    good, wrong = visited_trials(module)
    wire, image = root / "visited.json", root / "visited.bf"
    wire.write_text(json.dumps(dict(ir_version=2, name="visited", declarations=good)))
    proof = run("build-total", wire, image)
    require(proof["total_proven"] and proof["success"] and not proof["diagnostics"]
            and proof["guest"]["cross_checked"] and proof["proof_scope"] == scope(image, guest),
            "visited queue proof")
    reports = {r["alias"]: r for r in proof["verification"]}
    for name, pin in PINS.items():
        require(module["aliases"][name] == "#" + pin and reports["copy." + name]["node_id"] == pin, name)
    require(reports["changedReturn"]["node_id"] != PINS[REACH]
            and all(reports[n]["certificate"]["status"] == "proven"
                    and reports[n]["certificate"]["solver"] == "native-total-ssa-composition"
                    for n in ("copy." + REACH, "copy." + DOM, "changedReturn")), "wrong proof scope")

    src, out = root / "bad-visited.json", root / "bad-visited.bf"
    src.write_text(json.dumps(dict(ir_version=2, name="bad_visited", declarations=good + list(wrong.values()))))
    refused = run("build-total", src, out, reject=True)
    errors = refused["diagnostics"]
    require(not refused.get("total_proven") and not refused["success"] and "proof_scope" not in refused
            and not out.exists() and len(errors) == len(wrong)
            and {e.get("alias") for e in errors} == set(wrong)
            and all(e["code"] in {"E_COUNTEREXAMPLE", "E_TOTAL_UNPROVEN"}
                    and "overruled_proof" not in e["details"] for e in errors), str(errors)[:700])
    return dict(node_ids=PINS, proof_scope=proof["proof_scope"], property="termination_and_safety",
                controls={e["alias"]: e["code"] for e in errors}, harness_sha256=digest(Path(__file__)),
                kernel=check_invariants(root) if lean else None)


def check_invariants(root):
    script = root / "Visited.lean"
    script.write_text(CLAIMS)
    proc = subprocess.run(["lean", "+" + VERSION, script.name], cwd=root, env=dict(os.environ, LEAN_PATH=str(root)),
                          text=True, timeout=60, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    names = ["rowUpdate", "rowRead", "markOnce", "singletonSeed", "pushUnseen", "queueDescent"]
    expected = []
    for name in names:
        extra = ", Quot.sound" if name in {"rowUpdate", "singletonSeed", "queueDescent"} else ""
        expected.append(f"'{name}' depends on axioms: [propext, Classical.choice{extra}]")
    require(proc.returncode == 0 and proc.stdout.strip().splitlines() == expected, proc.stdout[:900])
    return dict(version=VERSION, claims=names, test_sha256=digest(script),
                scope="list updates, visited count and signed rank under established SSA transfer semantics")


CLAIMS = """
set_option autoImplicit false

theorem markOnce (seen : List Bool) (i : Nat) (old : seen[i]? = some false) :
    (seen.set i true).count true = seen.count true + 1 := by
  induction seen generalizing i with
  | nil => simp at old
  | cons b bs ih =>
    cases i with
    | zero =>
      simp at old
      subst b
      simp
    | succ j =>
      simp at old
      simp [List.count_cons, ih j old, Nat.add_right_comm]

theorem singletonSeed (seen : List Bool) (i : Nat) (present : seen[i]? = some true) :
    [i].length ≤ seen.count true := by
  have h : true ∈ seen := List.mem_of_getElem? present
  have := List.count_pos_iff.mpr h
  simpa using this

theorem pushUnseen (queue : List Nat) (seen : List Bool) (i : Nat)
    (inv : queue.length ≤ seen.count true) (old : seen[i]? = some false) :
    (queue ++ [i]).length ≤ (seen.set i true).count true ∧
    (seen.set i true).length = seen.length ∧ (queue ++ [i]).length ≤ seen.length := by
  have upper : (seen.set i true).count true ≤ (seen.set i true).length := List.count_le_length
  have mark := markOnce seen i old
  have first : (queue ++ [i]).length ≤ (seen.set i true).count true := by
    rw [mark]
    simpa using Nat.succ_le_succ inv
  have size : (seen.set i true).length = seen.length := by simp
  exact ⟨first, size, by rw [← size]; exact Nat.le_trans first upper⟩

def signed64 (x : Int) := (x + 9223372036854775808) % 18446744073709551616 - 9223372036854775808

theorem queueDescent (q : List Nat) (seen : List Bool) (i : Int)
    (inv : q.length ≤ seen.count true) (start : 0 ≤ i)
    (step : i < q.length) (bounded : (seen.length : Int) ≤ 9223372036854775807) :
    let j := signed64 (i + 1)
    let d := signed64 (seen.length - j)
    let next := if d < 0 then 0 else d
    j = i + 1 ∧ j ≤ seen.length ∧ next = seen.length - j ∧ 0 ≤ next ∧ next < seen.length - i := by
  have h : seen.count true ≤ seen.length := List.count_le_length
  dsimp [signed64]
  split <;> omega

def safeRow (n : Int) (row : List Int) : Prop := ∀ v ∈ row, 0 ≤ v ∧ v < n

theorem replaced {α : Type} {xs : List α} {x y : α} {i : Nat} (h : x ∈ xs.set i y) :
    x = y ∨ x ∈ xs := by
  induction xs generalizing i with
  | nil => simp at h
  | cons a xs ih =>
    cases i with
    | zero =>
      simp at h ⊢
      exact h.imp_right Or.inr
    | succ j =>
      simp at h ⊢
      rcases h with h | h
      · exact Or.inr (Or.inl h)
      · exact (ih h).imp_right Or.inr

theorem rowUpdate (n v : Int) (rows : List (List Int)) (read write : Nat)
    (good : ∀ row ∈ rows, safeRow n row) (valid : 0 ≤ v ∧ v < n) :
    ∀ row ∈ rows.set write ((rows[read]?.getD []) ++ [v]), safeRow n row := by
  have old : safeRow n (rows[read]?.getD []) := by
    cases he : rows[read]? with
    | none => simp [safeRow]
    | some a => exact good a (List.mem_of_getElem? he)
  intro r h
  rcases replaced h with he | hm
  · subst r
    intro x hx
    rcases List.mem_append.mp hx with h | h
    · exact old x h
    · have eq : x = v := by simpa using h
      exact eq.symm ▸ valid
  · exact good r hm

theorem rowRead (n : Int) (row : List Int) (i : Nat) (good : safeRow n row) (positive : 0 < n) :
    0 ≤ row[i]?.getD 0 ∧ row[i]?.getD 0 < n := by
  cases he : row[i]? with
  | none => exact ⟨Int.le_refl _, positive⟩
  | some a => exact good a (List.mem_of_getElem? he)

#print axioms rowUpdate
#print axioms rowRead
#print axioms markOnce
#print axioms singletonSeed
#print axioms pushUnseen
#print axioms queueDescent
"""
