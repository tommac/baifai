/- The guard on a successful transfer decreases call capacity. A retained
   frame uses its original capacity, including on diagnostic replay. -/
namespace DepthVM
open Invocation ChainReplay RegionsVM
set_option maxRecDepth 8192
set_option maxHeartbeats 220000

def Active (d : Nat) (s : Calls) : Prop :=
  Room d s.1.2.1 ∧ ∀ p ∈ s.2.1, Room d (Nested.expand p.ctx)

theorem tailRoom {d : Nat} {s z : Calls} {e t p f b}
    (start : Active (d+1) s) (step : (machine e p t).turn f s b = .inr z) :
    Room d z.1.2.1 ∧ Active (d+1) z := by
  change Transfer.turnImpl _ _ _ _ _ _ _ = _ at step
  rw [Transfer.turnExact] at step
  unfold Transfer.turn at step
  dsimp only at step
  split at step
  · contradiction
  split at step
  · contradiction
  unfold Transfer.suspend at step
  dsimp only at step
  split at step
  · contradiction
  rename_i a ok
  have next := childRoom start.1 (h := prepare p) ok
  have lift : Room (d+1) a.2.1 := ⟨next.1,by have bnd := next.2; omega⟩
  split at step <;> cases step <;> refine ⟨next,lift,?_⟩
  · intro x h
    simp only [List.mem_append,List.mem_singleton] at h
    rcases h with old | rfl
    · exact start.2 x old
    · exact start.1
  · exact start.2

variable {d : Nat} {x y : Runner}

theorem unwindAgree (eq : Agree d x y) (a : Parameters) (f : W) (stack : List Saved)
    (room : ∀ p ∈ stack, Room (d+1) (Nested.expand p.ctx)) (k i r) :
    unwindLoop (resumed (semantics a.sem (link a x)) (host a.sem (link a x) a.raw)) a.missing f stack k i r =
    unwindLoop (resumed (semantics a.sem (link a y)) (host a.sem (link a y) a.raw)) a.missing f stack k i r := by
  induction k generalizing i r with
  | zero => simp only [unwindLoop]
  | succ k ih =>
    simp only [unwindLoop]
    split
    · rfl
    cases r with
    | inl err => rfl
    | inr v =>
      dsimp only
      split
      · rfl
      · rename_i p found
        rw [resumedAgree eq a _ p v (room p (List.mem_of_getElem? found)), ih]

theorem completeAgree (eq : Agree d x y) (a : Parameters) (f : W) (s : Calls) (r : Reply) (first : Calls)
    (room : Active (d+1) s) :
    completeImpl (host a.sem (link a x) a.raw)
      (returns (semantics a.sem (link a x)) (host a.sem (link a x) a.raw) a.missing) f s r first =
    completeImpl (host a.sem (link a y) a.raw)
      (returns (semantics a.sem (link a y)) (host a.sem (link a y) a.raw) a.missing) f s r first := by
  rw [finishExact232]
  unfold finishCall returns unwind
  simp only [resumeExact, feeAgree a x y, unwindAgree eq a _ _ room.2]

theorem leftAgree (a : Parameters) (x y : Runner) (s : Calls) :
    left (machine a.sem (link a x) a.raw) s = left (machine a.sem (link a y) a.raw) s := by
  simp only [left, machine, Transfer.vm]

theorem chainAgree (eq : Agree d x y) (a : Parameters) (f first b k s) (room : Active (d+1) s) :
    chain (machine a.sem (link a x) a.raw) (host a.sem (link a x) a.raw)
      (returns (semantics a.sem (link a x)) (host a.sem (link a x) a.raw) a.missing) f first b k s =
    chain (machine a.sem (link a y) a.raw) (host a.sem (link a y) a.raw)
      (returns (semantics a.sem (link a y)) (host a.sem (link a y) a.raw) a.missing) f first b k s := by
  induction k generalizing s with
  | zero => rw [chain,chain]
  | succ k ih =>
    rw [chain,chain,turnAgree eq a _ _ _ room.1]
    split
    · rw [completeAgree eq a _ _ _ _ room]
    · rename_i z step
      rw [ih z (tailRoom room step).2]
      simp only [leftAgree a x y]

theorem oneLevel (eq : Agree d x y) (a : Parameters) :
    Agree (d+1) (runner a.sem (link a x) a.raw a.missing) (runner a.sem (link a y) a.raw a.missing) := by
  intro f s b room empty
  have active : Active (d+1) s := ⟨room,by simp [empty]⟩
  unfold runner chainRun
  rw [chainAgree eq a _ _ _ _ _ active]

end DepthVM
