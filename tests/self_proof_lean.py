"""Kernel tests of the lookup rule's extracted branches, independent of the guest verifier.

The guest inspector, projection below and meanings of lookup, branch and integer
equality are trusted. Nothing in this test establishes concrete interpreter steps.
"""
import os
import re
import subprocess

from guarantees import digest, require

VERSION = "leanprover/lean4:v4.37.1"
NAMES = ("op", "want", "absent", "fallback", "kind", "slot")


def project(body):
    """Exhaust the small SSA subset of this rule. No calls, arithmetic, joins with values or loops."""
    blocks = body["b"]
    visited = set()
    require(len(blocks) == 6, "review the rule's proof boundary")

    def operand(x):
        if type(x) is int:
            return f"({x})"
        return NAMES[[f"${i}" for i in range(6)].index(x)]

    def at(index):
        require(type(index) is int and 0 <= index < len(blocks), index)
        visited.add(index)
        block = blocks[index]
        require(set(block) == {"p", "i", "t"} and not block["p"], block)
        term = block["t"]
        if term[0] == "ret":
            require(not block["i"] and len(term) == 2, term)
            return operand(term[1])
        (reg, op, x, y), = block["i"]
        branch, condition, (yes,), (no,) = term
        require(op == "ne" and branch == "br" and condition == f"%{reg}"
                and yes > index and no > index, block)
        return f"(if {operand(x)} ≠ {operand(y)} then {at(yes)} else {at(no)})"

    expr = at(0)
    require(len(visited) == len(blocks), "unmodeled block")
    return expr


# Reads are arbitrary, shared functions of opcode for fixed input and key.
# The success case may return a literal or the payload. Bad slots give no result.
TEST = """
def check (op want absent fallback kind slot : Int) : Int := EXPR

def runLookup (read : Int → Option Int) (op absent kind slot : Int) : Option Int :=
  match read op with
  | none => some absent
  | some x => if kind = 0 then some slot else
      if kind = 1 ∧ slot = 0 then some x else none

theorem exactVerdict (op want absent fallback kind slot : Int) :
    check op want absent fallback kind slot =
      (if op = want ∧ absent = fallback ∧ kind = 1 ∧ slot = 0 then 1 else 0) := by
  unfold check
  grind

theorem sound (read : Int → Option Int) (op want absent fallback kind slot : Int)
    (ok : check op want absent fallback kind slot = 1) :
    runLookup read op absent kind slot = some ((read want).getD fallback) := by
  rw [exactVerdict] at ok
  split at ok
  · rename_i h
    obtain ⟨rfl, rfl, rfl, rfl⟩ := h
    cases e : read op <;> simp [runLookup, e]
  · contradiction

theorem selected : SELECTED := by decide +kernel
#print axioms exactVerdict
#print axioms sound
#print axioms selected
"""


def kernel_test(folder, body, cases, broken):
    selected = " ∧ ".join("check " + " ".join(f"({x})" for x in xs) + " = 1" for xs in cases)
    script = folder / "LookupTest.lean"

    def run(blocks):
        script.write_text(TEST.replace("EXPR", project(blocks)).replace("SELECTED", selected))
        return subprocess.run(["lean", "+" + VERSION, script.name], cwd=folder,
                              env=dict(os.environ, LEAN_PATH=str(folder)), text=True, timeout=60,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    failed = run(broken)
    require(failed.returncode == 1 and "grind" in failed.stdout and "error:" in failed.stdout,
            ("kernel failed to notice a broken rule", failed.stdout[:400]))
    result = run(body)
    require(result.returncode == 0 and "sorry" not in result.stdout, result.stdout[:1800])
    claims = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                        result.stdout, re.M)
    require(len(claims) == 3 and {name for name, _ in claims} == {"exactVerdict", "sound", "selected"},
            result.stdout)
    for name, axioms in claims:
        require(set(axioms.split(", ")) <= {"", "propext", "Classical.choice", "Quot.sound"}, (name, axioms))
    return dict(version=VERSION, test_sha256=digest(script), axioms=dict(claims),
                property="extracted_branch_rule_and_projected_option_lookup")
