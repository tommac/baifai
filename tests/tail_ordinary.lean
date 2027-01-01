/- Resource and state projection of vm_exec_inst's ordinary routes.
   Every choice of branch, returned handle, failure and new arena is allowed.
   None of these choices supplies a successful return's accounting fields.
   The harness extracts the decision tree and successful store chains from
   the inspected SSA. The nine other routes belong to Nested.run. -/
namespace Ordinary
open Invocation ChainReplay TailCost
open Nested (Exec Primitives)
set_option linter.unusedVariables false
set_option maxRecDepth 4096

structure Visit where
  site : Nat
  readsList : Bool

inductive Route where
  | stop (site : Nat)
  | give (site : Nat) (origin : List Visit)
  | branch (atBlock : Nat) (yes no : Route)

structure Decisions where
  condition : Nat → Bool
  value : Nat → W
  fail : Nat → Failure
  -- A read or constructor can return the old arena, including inline values.
  arena : Nat → Nat → Nat → Nat

abbrev Choices := W → Store → Ctx → Node → Blocks → Nat → Snapped → Measure → Decisions

-- STORE

theorem slotFields (s : Store) (arena : Nat) : slot s arena = {s with arena} := by rfl

-- One allocation per constructor at most. A list read applies the same
-- transition zero or more times, once per operand of the signed loop.
def iterate (o : Decisions) (site : Nat) : Nat → Store → Store
  | 0, s => s
  | k+1, s => iterate o site k (slot s (o.arena site k s.arena))

theorem iterateFields (o : Decisions) (site k : Nat) (s : Store) :
    ∃ a, iterate o site k s = {s with arena := a} := by
  induction k generalizing s with
  | zero => exact ⟨s.arena,rfl⟩
  | succ k ih =>
    rw [iterate,slotFields]
    obtain ⟨a,ha⟩ := ih {s with arena := o.arena site k s.arena}
    exact ⟨a,ha⟩

def applyVisits (o : Decisions) (count : W) : List Visit → Store → Store
  | [], s => s
  | x :: xs, s =>
    let n := if x.readsList then count.toInt.toNat else 1
    applyVisits o count xs (iterate o x.site n s)

theorem visitFields (o : Decisions) (count : W) (xs : List Visit) (s : Store) :
    ∃ a, applyVisits o count xs s = {s with arena := a} := by
  induction xs generalizing s with
  | nil => exact ⟨s.arena,rfl⟩
  | cons x xs ih =>
    simp only [applyVisits]
    obtain ⟨a,ha⟩ := iterateFields o x.site (if x.readsList then count.toInt.toNat else 1) s
    rw [ha]
    exact ih {s with arena := a}

def follow (o : Decisions) (s : Store) (count : W) : Route → Reply
  | .stop pc => .inl (o.fail pc)
  | .give pc xs => .inr (o.value pc,applyVisits o count xs s)
  | .branch pc yes no =>
    if o.condition pc then follow o s count yes else follow o s count no

theorem routeFields (o : Decisions) (s : Store) (count : W) (path : Route) (z : W × Store)
    (ok : follow o s count path = .inr z) : ∃ a, z.2 = {s with arena := a} := by
  induction path with
  | stop pc => rw [follow] at ok; contradiction
  | give pc xs =>
    rw [follow] at ok
    cases ok
    exact visitFields o count xs s
  | branch pc yes no left right =>
    rw [follow] at ok
    split at ok
    · exact left ok
    · exact right ok

-- ROUTES

def execute (h : Primitives) (choose : Choices) : Exec := fun f s c n b i r m =>
  let o := choose f s c n b i r m
  if f ≤ 16 then .inl (o.fail 0)
  else follow o s (size (h.operands i)) (routes (h.op i))

theorem fuelStops (h : Primitives) (o : Choices) (f s c n b i r m) (low : f ≤ (16 : W)) :
    execute h o f s c n b i r m = .inl ((o f s c n b i r m).fail 0) := by
  simp [execute,low]

theorem otherFields (h : Primitives) (o : Choices) (f s c n b i r m z)
    (ok : execute h o f s c n b i r m = .inr z) : ∃ a, z.2 = {s with arena := a} := by
  unfold execute at ok
  dsimp only at ok
  split at ok
  · contradiction
  · exact routeFields _ _ _ _ _ ok

theorem otherStable (h : Primitives) (o : Choices) : Nested.Preserves (execute h o) := by
  intro f s c n b i r m z ok
  obtain ⟨a,eq⟩ := otherFields _ _ _ _ _ _ _ _ _ _ _ ok
  rw [eq]
  exact ⟨rfl,rfl,rfl⟩

theorem otherSafe (h : Primitives) (o : Choices) : Nested.OtherSafe h (execute h o) := by
  intro f s c n b i a m z _ valid ok
  have keep := otherStable h o f s c n b i a m z ok
  exact ⟨keep.valid valid, keep.mono⟩

end Ordinary
