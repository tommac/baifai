/- Ordinary child invocations are the only batch operations that inspect the
   runner. Each accepted call decreases the remaining signed depth bound.
   Equality includes refusal, store, output, counters and pending charges. -/
namespace DepthVM
open Invocation ChainReplay RegionsVM TailCost

variable {d : Nat} {x y : Runner}

theorem ordinaryCallAgree (eq : Agree d x y) (h : Nested.Primitives)
    (f s c n bs i r m) (room : Room (d+1) c) :
    Nested.op96 h x f s c n bs i r m = Nested.op96 h y f s c n bs i r m := by
  simp only [Nested.callExact, Nested.call]
  cases ok : Nested.callArgs h s c n i r m true with
  | inl err => rfl
  | inr a =>
    simp only [invokeAgree eq _ _ _ _ _ _ _ (childRoom room ok)]

theorem dispatchAgree (eq : Agree d x y) (h : Nested.Primitives) (other : Nested.Exec)
    (f s c n bs i r m) (room : Room (d+1) c) :
    Nested.run h x other f s c n bs i r m = Nested.run h y other f s c n bs i r m := by
  simp only [Nested.run, ordinaryCallAgree eq h f s c n bs i r m room, Nested.emitExact,
    Nested.clockExact, Nested.randomExact, Nested.fileExact, Nested.netExact,
    Nested.writeExact, Nested.renameExact, Nested.removeExact]

theorem oneAgree (eq : Agree d x y) (h : Nested.Primitives) (other : Nested.Exec)
    (tick f s c n bs i r m) (room : Room (d+1) c) :
    Nested.evalOne h tick (Nested.run h x other) f s c n bs i r m =
    Nested.evalOne h tick (Nested.run h y other) f s c n bs i r m := by
  simp only [Nested.evalExact, Nested.evalModel]
  cases tick s c n (Nested.location h i r) r with
  | inl err => rfl
  | inr z => simp only [dispatchAgree eq h other (f-1) z c n bs i r m room]

theorem lapAgree (eq : Agree d x y) (h : Nested.Primitives) (other : Nested.Exec)
    (sem hist raw f s c n bs ins count snap m start q) (room : Room (d+1) (Nested.expand c)) :
    lapImpl (Nested.batchOps h x other sem hist raw) f s c n bs ins count snap m start q =
    lapImpl (Nested.batchOps h y other sem hist raw) f s c n bs ins count snap m start q := by
  simp only [lapExact, lap, Nested.batchOps,
    dispatchAgree eq h other _ _ _ _ _ _ _ _ room, oneAgree eq h other _ _ _ _ _ _ _ _ _ room]

theorem runBatchAgree (eq : Agree d x y) (h : Nested.Primitives) (other : Nested.Exec)
    (sem hist raw f s c n bs ins count snap m start q) (room : Room (d+1) (Nested.expand c)) :
    runBatch (Nested.batchOps h x other sem hist raw) f s c n bs ins count snap m start q =
    runBatch (Nested.batchOps h y other sem hist raw) f s c n bs ins count snap m start q := by
  rw [runBatch, runBatch.eq_1 (Nested.batchOps h y other sem hist raw),
      lapAgree eq h other sem hist raw f s c n bs ins count snap m start q room]
  split
  · rfl
  · rename_i z step
    have move := lapNext _ _ _ _ _ _ _ _ _ _ _ _ _ step
    exact runBatchAgree eq h other sem hist raw f s c n bs ins count snap m start z room
termination_by distance count q
decreasing_by
  unfold distance
  omega

theorem instAgree {d : Nat} {x y : Runner} (eq : Agree d x y) (a : Parameters)
    (f s c n bs ins count snap m start) (room : Room (d+1) (Nested.expand c)) :
    (link a x).insts f s c n bs ins count snap m start =
    (link a y).insts f s c n bs ins count snap m start := by
  simp only [link, batch, beginExact]
  exact runBatchAgree eq _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ room

end DepthVM
