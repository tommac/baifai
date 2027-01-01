/- Success through a retained return stack pays each pending charge exactly
   once. Region evaluation may incur additional costs. Neither a failing frame
   nor a diagnostic retry supplies an accepted result for the original run. -/
namespace TailReturn
open Invocation ChainReplay TailCost
set_option maxRecDepth 8192
set_option maxHeartbeats 2000000

structure Safe (e : Sem) (t : Runtime) : Prop where
  budget : t.budget = budgetImpl
  add : t.add = addImpl
  region : ∀ f s (c : Context) n bs name a result m v, Valid c.cfg s →
    e.region f s c n bs name a result m = .inr v → Valid c.cfg v.2 ∧ Mono s v.2
  trace : ∀ s cfg n d v, Stable s (e.onReturn s cfg n d v)
  loop : ∀ f s (c : Context) n bs cache name a result m start v, Valid c.cfg s →
    t.plain (t.loop f s c n bs cache name a result m start false) = .inr v →
    Valid c.cfg v.2 ∧ Mono s v.2

variable {e : Sem} {t : Runtime}

theorem calibrated (safe : Safe e t) : runtime t = t := by
  unfold runtime
  rw [← safe.budget, ← safe.add]

theorem chargeSafe (safe : Safe e t) (cfg : Config) (due : W) (r : Reply) (z : Done)
    (ok : charge t cfg due r = .inr z) :
    ∃ v, r = .inr v ∧ z.1 = v.1 ∧ (Valid cfg v.2 →
      Valid cfg z.2 ∧ Mono v.2 z.2 ∧ used z.2 = used v.2 + max 0 due.toInt) := by
  rw [← chargeExact] at ok
  cases r with
  | inl err => rw [chargeFailure] at ok; contradiction
  | inr v =>
    refine ⟨v,rfl,?_,?_⟩
    · rw [chargeExact] at ok
      simp only [charge] at ok
      split at ok
      · cases ok; rfl
      · split at ok
        · contradiction
        · cases ok; rfl
    · intro before
      rw [← calibrated safe] at ok
      exact (chargeSpent t cfg v.2 due v.1 z before ok).2

theorem leaveSafe (safe : Safe e t) (f s) (c : Context) (n a v skip z)
    (before : Valid c.cfg s) (ok : leave e f s c n a v skip = .inr z) :
    z.1 = v ∧ Valid c.cfg z.2 ∧ Mono s z.2 := by
  unfold leave at ok
  split at ok
  · cases ok; exact ⟨rfl,before,Mono.refl _⟩
  · split at ok
    · cases ok; exact ⟨rfl,before,Mono.refl _⟩
    · split at ok
      · contradiction
      · rename_i out ran
        obtain ⟨bound,moved⟩ := safe.region _ (setDepth s (s.depth + 1)) _ _ _ _ _ _ _ _ before ran
        dsimp only at ok
        split at ok
        · cases ok; exact ⟨rfl,bound,moved⟩
        · contradiction

theorem finishValue (safe : Safe e t) (f) (c : Context) (n a) (v z : Done)
    (before : Valid c.cfg v.2) (ok : finishImpl e t f c n a v = .inr z) :
    z.1 = v.1 ∧ Valid c.cfg z.2 ∧ Mono v.2 z.2 := by
  rw [finishExact] at ok
  unfold finish at ok
  split at ok
  · contradiction
  · rename_i out returned
    obtain ⟨value,bound,moved⟩ := leaveSafe safe _ _ _ _ _ _ _ _ before returned
    split at ok
    · cases ok
      have stable := safe.trace out.2 c.cfg n (t.depth c) out.1
      exact ⟨value, stable.valid bound, moved.trans stable.mono⟩
    · cases ok; exact ⟨value,bound,moved⟩

theorem finishSafe (safe : Safe e t) (f) (c : Context) (n a) (v z : Done)
    (before : Valid c.cfg v.2) (ok : finishImpl e t f c n a v = .inr z) :
    Valid c.cfg z.2 ∧ Mono v.2 z.2 :=
  (finishValue safe f c n a v z before ok).2

theorem restoreSafe (safe : Safe e t) (f : W) (p : Saved) (v z : Done)
    (before : Valid p.ctx.cfg v.2) (ok : restore t f p v = .inr z) :
    Valid p.ctx.cfg z.2 ∧ Mono v.2 z.2 := by
  unfold restore at ok
  exact safe.loop _ _ _ _ _ _ _ _ _ _ _ _ before ok

theorem usedMono {s z : Store} (h : Mono s z) : used s ≤ used z := by
  unfold Mono at h
  unfold used
  omega

theorem resumeSpent (safe : Safe e t) (f : W) (p : Saved) (v z : Done)
    (before : Valid p.ctx.cfg v.2) (ok : resumed e t f p v = .inr z) :
    Valid p.ctx.cfg z.2 ∧ Mono v.2 z.2 ∧ used v.2 + max 0 p.debt.toInt ≤ used z.2 := by
  unfold resumed at ok
  split at ok
  · contradiction
  · rename_i out restored
    obtain ⟨valid,moved⟩ := restoreSafe safe _ _ _ _ before restored
    obtain ⟨w,returned,_,paid⟩ := chargeSafe safe _ _ _ _ ok
    rw [← finishExact] at returned
    obtain ⟨ready,more⟩ := finishSafe safe _ _ _ _ _ _ valid returned
    obtain ⟨final,last,amount⟩ := paid ready
    have both := moved.trans more
    have increased := usedMono both
    exact ⟨final, both.trans last, by omega⟩

def debts : List Saved → Int
  | [] => 0
  | p :: ps => max 0 p.debt.toInt + debts ps

theorem stackSpent (safe : Safe e t) (cfg : Config) (fuel : W) (stack : List Saved) (r : Reply) (z : Done)
    (fixed : ∀ p ∈ stack, p.ctx.cfg = cfg)
    (ok : stack.foldl (resumeOne (resumed e t) fuel) r = .inr z) :
    ∃ v, r = .inr v ∧ (Valid cfg v.2 → Valid cfg z.2 ∧ Mono v.2 z.2 ∧
      used v.2 + debts stack ≤ used z.2) := by
  induction stack generalizing r with
  | nil =>
    exact ⟨z,ok,fun h => ⟨h,Mono.refl _,by simp [debts]⟩⟩
  | cons p ps ih =>
    have first := fixed p (by simp)
    have rest : ∀ q ∈ ps, q.ctx.cfg = cfg := fun q h => fixed q (by simp [h])
    rw [List.foldl_cons] at ok
    obtain ⟨out,step,tail⟩ := ih _ rest ok
    cases r with
    | inl err => contradiction
    | inr v =>
      refine ⟨v,rfl,?_⟩
      intro h
      rw [← first] at h
      obtain ⟨valid,moved,pay⟩ := resumeSpent safe (fuel-1) p v out h step
      rw [first] at valid
      obtain ⟨final,more,paid⟩ := tail valid
      exact ⟨final,moved.trans more,by rw [debts]; omega⟩

theorem selected (first now : Calls) (r : Reply) (z : Done)
    (ok : selectRetry first now r = .inl (.inr z)) : r = .inr z := by
  cases r with
  | inl err => simp only [selectRetry] at ok; split at ok <;> simp at ok
  | inr v => exact Sum.inl.inj ok

theorem completeSpent (safe : Safe e t) (first now : Calls) (fuel : W) (r : Reply) (z : Done)
    (stack : ∀ p ∈ now.2.1, p.ctx.cfg = config now.1.2.1)
    (ok : selectRetry first now (now.2.1.reverse.foldl (resumeOne (resumed e t) fuel)
      (charge t (config now.1.2.1) now.2.2 r)) = .inl (.inr z)) :
    ∃ v, r = .inr v ∧ (Valid (config now.1.2.1) v.2 →
      Valid (config now.1.2.1) z.2 ∧ Mono v.2 z.2 ∧
      used v.2 + max 0 now.2.2.toInt + debts now.2.1.reverse ≤ used z.2) := by
  have fixed : ∀ p ∈ now.2.1.reverse, p.ctx.cfg = config now.1.2.1 := by simpa using stack
  obtain ⟨w,charged,tail⟩ := stackSpent safe _ _ _ _ _ fixed (selected _ _ _ _ ok)
  obtain ⟨v,accepted,_,paid⟩ := chargeSafe safe _ _ _ _ charged
  refine ⟨v,accepted,?_⟩
  intro h
  obtain ⟨ready,moved,amount⟩ := paid h
  obtain ⟨final,more,rest⟩ := tail ready
  exact ⟨final,moved.trans more,by rw [← amount]; exact rest⟩

theorem completeSafe (safe : Safe e t) (first now : Calls) (fuel : W) (r : Reply) (z : Done)
    (stack : ∀ p ∈ now.2.1, p.ctx.cfg = config now.1.2.1)
    (ok : selectRetry first now (now.2.1.reverse.foldl (resumeOne (resumed e t) fuel)
      (charge t (config now.1.2.1) now.2.2 r)) = .inl (.inr z)) :
    ∃ v, r = .inr v ∧ (Valid (config now.1.2.1) v.2 →
      Valid (config now.1.2.1) z.2 ∧ Mono v.2 z.2) := by
  obtain ⟨v,accepted,rule⟩ := completeSpent safe first now fuel r z stack ok
  exact ⟨v,accepted,fun h => ⟨(rule h).1,(rule h).2.1⟩⟩

end TailReturn
#print axioms TailReturn.calibrated
#print axioms TailReturn.chargeSafe
#print axioms TailReturn.leaveSafe
#print axioms TailReturn.finishValue
#print axioms TailReturn.finishSafe
#print axioms TailReturn.restoreSafe
#print axioms TailReturn.usedMono
#print axioms TailReturn.resumeSpent
#print axioms TailReturn.stackSpent
#print axioms TailReturn.selected
#print axioms TailReturn.completeSpent
#print axioms TailReturn.completeSafe
