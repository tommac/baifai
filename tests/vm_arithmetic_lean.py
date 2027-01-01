"""Lean checks for the two arithmetic routes in the inspected interpreter."""

import os
import re
import subprocess

import guarantee_loaded
import guest_division_results as guest
from guarantees import digest, require

# The existing guest model checks the two exported graphs. Reuse their guards
# and error replies, substituting VM dispatch for each raw arithmetic instruction.
def source(model, module):
    declarations, wrappers = [], []
    for op in guest.NODES:
        declaration = guest.project(module, op)
        signature, call = "(x y : Int) : Option Reply :=", f"raw Int.t{op} x y"
        require(declaration.count(signature) == declaration.count(call) == 1, op)
        declarations.append(declaration)
        wrappers.append(declaration.replace(
            signature, "(a : Arena) (l r : Word) : Option Reply :=\n  let x := l.toInt\n  let y := r.toInt"
        ).replace(call, f"issue .{op} a l r"))

    # Share the checked arena projection and its read-after-allocation theorems.
    # vm_projection must confirm the $1 write before this script is used.
    common = guarantee_loaded.KERNEL
    words = common[common.index("abbrev Word :="):common.index("theorem exactFast")]
    slots = common[common.index("abbrev Slot :="):common.index("-- Project the opcode-32")]
    require(slots.count("VM_WRITE") == slots.count("BROKEN_WRITE") == 1, "arena projection")
    slots = slots.replace("VM_WRITE", "x").replace("BROKEN_WRITE", "-1")
    return (model + guest.PROOF.replace("PROJECT", "".join(declarations))
            + "\nnamespace VmArithmetic\nopen BAIFAIProver.SafeDiv (lo word_fits)\n"
            + "open GuestDivision (Reply ordinary required)\n" + words + slots
            + PROOF.replace("WRAPPERS", "".join(wrappers)))


def kernel(root, model, module, routes, changed):
    template = source(model, module)
    script = root / "VmArithmetic.lean"

    def check(fast, slow):
        generated = template
        for route, ops in (("FAST", fast), ("SLOW", slow)):
            require(len(ops) == 2, route)
            for slot, op in zip(("DIV", "MOD"), ops):
                marker = route + "_" + slot
                require(generated.count(marker) == 1, marker)
                generated = generated.replace(marker, {"div": "sdiv", "mod": "srem"}[op])
        script.write_text(generated)
        result = subprocess.run(["lean", "+" + guest.VERSION, script.name], cwd=root,
                                env=dict(os.environ, LEAN_PATH=str(root)), timeout=90,
                                text=True, capture_output=True)
        claims = re.findall(r"^'VmArithmetic\.(\w+)' depends on axioms: \[([^\]]*)\]$", result.stdout, re.M)
        require(len(claims) == 7 and {name for name, _ in claims} ==
                {"checkedPair", "agreement", "eval", "slowExact", "shifted", "dispatch", "allWords"},
                (result.stderr, result.stdout[-1500:]))
        return result, dict(claims)

    # Replay each observed instruction change alone. Ordinary arithmetic and
    # the guest requirement must remain provable. The changed route must fail.
    downstream = {"dispatch", "allWords", "checkedPair", "agreement"}
    for fast, slow, affected in ((changed[0], routes[1], downstream),
                                 (routes[0], changed[1], downstream | {"slowExact"})):
        bad, claims = check(fast, slow)
        require(bad.returncode == 1 and "rfl" in bad.stdout and
                {name for name, deps in claims.items() if "sorryAx" in deps} == affected,
                (bad.stdout[-1500:], bad.stderr))
    run, claims = check(*routes)
    require(run.returncode == 0 and not run.stderr and "warning:" not in run.stdout and "sorry" not in run.stdout,
            (run.stdout[-1500:], run.stderr))
    for name, deps in claims.items():
        require(set(deps.split(", ")) <= {"propext", "Classical.choice", "Quot.sound"}, (name, deps))
    return dict(lean=guest.VERSION, script_sha256=digest(script), axioms=claims, negative_routes=2)


PROOF = r"""
inductive Op where
  | div | mod
  deriving DecidableEq

def operation : Op → Word → Word → Word
  | .div => BitVec.sdiv
  | .mod => BitVec.srem

def fastOp : Op → Word → Word → Word
  | .div => BitVec.FAST_DIV
  | .mod => BitVec.FAST_MOD

def slowOp : Op → Word → Word → Word
  | .div => BitVec.SLOW_DIV
  | .mod => BitVec.SLOW_MOD

def min : Word := 1 <<< 63
def exceptional (x y : Word) := y = 0 ∨ (x = min ∧ y = -1)
instance (x y : Word) : Decidable (exceptional x y) := by unfold exceptional; infer_instance

-- Distinguish an unexpected primitive trap (none) from a VM diagnostic.
def primitive (f : Word → Word → Word) (x y : Word) : Option Word :=
  if exceptional x y then none else some (f x y)

def checked (k : Op) (x y : Word) : Option (Word ⊕ Word) :=
  if y = 0 then some (.inl 0)
  else if x = min ∧ y = -1 then some (.inl 1)
  else Sum.inr <$> primitive (slowOp k) x y

def slow (k : Op) (a : Arena) (x y : Word) : Option Reply := do
  match ← checked k x y with
  | .inl e => return .inl (if e = 0 then "E_DIV_ZERO" else "E_OVERFLOW")
  | .inr z =>
    let (b,h) := makeInt a z
    return .inr (asInt b h).toInt

def fastInline (x : Word) : Word := if inlineable x then tag x else -4
def fast (k : Op) (h g : Word) : Option Word :=
  if h = -4 then some (-4)
  else if (h &&& 1) != 0 && (g &&& 1) != 0 then
    if g.sshiftRight 1 ≠ 0 then
      fastInline <$> primitive (fastOp k) (h.sshiftRight 1) (g.sshiftRight 1)
    else some (-4)
  else some (-4)

def run (k : Op) (a : Arena) (h g : Word) : Option Reply := do
  let v ← fast k h g
  if v ≠ -4 then return .inr (asInt a v).toInt
  else slow k a (asInt a h) (asInt a g)

def target (k : Op) (x y : Int) : Reply :=
  if y = 0 then .inl "E_DIV_ZERO"
  else if x = lo ∧ y = -1 then .inl "E_OVERFLOW"
  else .inr (if k = .div then x.tdiv y else x - y * x.tdiv y)

theorem min_eq (x : Word) : x.toInt = lo ↔ x = min := by
  have m : min.toInt = lo := by decide +kernel
  rw [← m, BitVec.toInt_inj]

theorem m1_eq (x : Word) : x.toInt = -1 ↔ x = -1 := by
  have m : (-1 : Word).toInt = -1 := by decide +kernel
  rw [← m, BitVec.toInt_inj]

theorem eval (k : Op) (x y : Word) (ok : ¬ exceptional x y) :
    .inr (operation k x y).toInt = target k x.toInt y.toInt := by
  have nz : y.toInt ≠ 0 := fun h => ok (.inl (BitVec.toInt_inj.mp h))
  have fine : ¬ (x.toInt = lo ∧ y.toInt = -1) := by
    rw [min_eq, m1_eq]
    exact fun h => ok (.inr h)
  have q := (ordinary x.toInt y.toInt (word_fits (.ofBitVec x)) (word_fits (.ofBitVec y)) nz fine).1
  rw [target, ite_eq_right nz, ite_eq_right fine]
  cases k
  · rw [operation, BitVec.toInt_sdiv, Int.bmod_eq_of_le]
    · rfl
    · exact q.1
    · exact Int.lt_of_le_of_lt q.2 (by decide +kernel)
  · rw [operation, BitVec.toInt_srem, Int.tmod_def]
    rfl

theorem slowExact (k : Op) (a : Arena) (x y : Word) (cap : a.length < 2^62) :
    slow k a x y = some (target k x.toInt y.toInt) := by
  by_cases z : y = 0
  · subst y
    simp [slow, checked, target]
  by_cases ov : x = min ∧ y = -1
  · obtain ⟨rfl,rfl⟩ := ov
    rfl
  have ok : ¬ exceptional x y := not_or_intro z ov
  have read := (readAfterPush a [] (operation k x y) cap).1
  rw [List.append_nil] at read
  have eq : slowOp k = operation k := by cases k <;> rfl
  rw [← eval k x y ok]
  rw [slow, checked, ite_eq_right z, ite_eq_right ov, primitive, ite_eq_right ok, eq]
  let t := makeInt a (operation k x y)
  change some (Sum.inr (asInt t.1 t.2).toInt) = _
  rw [read]

theorem shifted (h : Word) : h.sshiftRight 1 ≠ min := by
  intro eq
  have a := congrArg (fun x : Word => x.getLsbD 62) eq
  have b := congrArg (fun x : Word => x.getLsbD 63) eq
  rw [BitVec.getLsbD_sshiftRight] at a b
  change h.getLsbD 63 = false at a
  change h.getLsbD 63 = true at b
  rw [a] at b
  contradiction

theorem fastSuccess (a : Arena) (x : Word) (ok : fastInline x ≠ -4) :
    asInt a (fastInline x) = x := by
  unfold fastInline at *
  split at ok
  · rename_i h
    simp only [ite_eq_left h, asInt, bne_iff_ne, ite_eq_left (oddTag x), untag x h]
  · contradiction

theorem dispatch (k : Op) (a : Arena) (h g : Word) (cap : a.length < 2^62) :
    run k a h g = some (target k (asInt a h).toInt (asInt a g).toInt) := by
  have fallback (e : fast k h g = some (-4)) :
      run k a h g = some (target k (asInt a h).toInt (asInt a g).toInt) := by
    simp [run, e, slowExact k a _ _ cap]
  by_cases early : h = -4
  · exact fallback (by simp [fast, early])
  by_cases both : ((h &&& 1) != 0 && (g &&& 1) != 0) = true
  · by_cases z : g.sshiftRight 1 = 0
    · exact fallback (by rw [fast, ite_eq_right early, ite_eq_left both, ite_eq_right (not_not_intro z)])
    have ok : ¬ exceptional (h.sshiftRight 1) (g.sshiftRight 1) :=
      not_or_intro z (fun bad => shifted h bad.1)
    have eq : fastOp k = operation k := by cases k <;> rfl
    have e : fast k h g = some (fastInline (operation k (h.sshiftRight 1) (g.sshiftRight 1))) := by
      rw [fast, ite_eq_right early, ite_eq_left both, ite_eq_left z, primitive, ite_eq_right ok, eq]
      rfl
    by_cases miss : fastInline (operation k (h.sshiftRight 1) (g.sshiftRight 1)) = -4
    · exact fallback (by rw [e, miss])
    obtain ⟨l,r⟩ := Bool.and_eq_true _ _ |>.mp both
    let v := fastInline (operation k (h.sshiftRight 1) (g.sshiftRight 1))
    rw [run, e]
    change (if v ≠ -4 then some (.inr (asInt a v).toInt)
            else slow k a (asInt a h) (asInt a g)) = _
    rw [ite_eq_left miss, fastSuccess a _ miss, eval _ _ _ ok, asInt, asInt, ite_eq_left l, ite_eq_left r]
  · exact fallback (by rw [fast, ite_eq_right early, ite_eq_right both])

-- Resolve both input handles, including possible allocation of the second.
def exec (k : Op) (a : Arena) (x y : Word) :=
  let (b,h) := makeInt a x
  let (c,g) := makeInt b y
  run k c h g

theorem allWords (k : Op) (a : Arena) (x y : Word) (cap : a.length + 2 < 2^62) :
    exec k a x y = some (target k x.toInt y.toInt) := by
  have bound (b : Arena) (z : Word) : (makeInt b z).1.length ≤ b.length + 1 := by
    unfold makeInt putInt
    split <;> simp
  have len : (makeInt (makeInt a x).1 y).1.length < 2^62 := by
    have := bound a x
    have := bound (makeInt a x).1 y
    omega
  have t := readBoth a x y (by omega)
  dsimp only [exec]
  rw [dispatch _ _ _ _ len, t.1, t.2.2.2]

-- Checked guest wrappers construct successful error replies before executing
-- the primitive. Any VM diagnostic on the ordinary branch loses the result.
def issue (k : Op) (a : Arena) (x y : Word) : Option Reply :=
  match exec k a x y with
  | some (.inr z) => some (.inr z)
  | _ => none

WRAPPERS

theorem checkedPair (a : Arena) (x y : Word) (cap : a.length + 2 < 2^62) :
    (quotient a x y, remainder a x y) =
      (some (required x.toInt y.toInt).1, some (required x.toInt y.toInt).2) := by
  have shift : ((1 : Int64) <<< (63 : Int64)).toInt = lo := by decide +kernel
  by_cases zero : y.toInt = 0
  · simp [quotient, remainder, required, zero]
  by_cases bad : x.toInt = lo ∧ y.toInt = -1
  · simp [quotient, remainder, required, bad]
  simp only [quotient, remainder, required, issue, allWords _ a x y cap, target, shift,
             ite_eq_right zero, ite_eq_right bad]
  rfl

theorem agreement (a : Arena) (x y : Int64) (cap : a.length + 2 < 2^62) :
    (quotient a x.toBitVec y.toBitVec, remainder a x.toBitVec y.toBitVec) =
      (GuestDivision.quotient x.toInt y.toInt, GuestDivision.remainder x.toInt y.toInt) := by
  rw [checkedPair _ _ _ cap, GuestDivision.allInputs]
  rfl

#print axioms checkedPair
#print axioms agreement
#print axioms eval
#print axioms slowExact
#print axioms shifted
#print axioms dispatch
#print axioms allWords
end VmArithmetic
"""
