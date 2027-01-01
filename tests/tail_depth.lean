/- Ordinary calls are bounded by the actual signed depth guard. Remaining
   capacity is an integer difference, never a wrapped machine subtraction. -/
namespace DepthVM
open Invocation ChainReplay RegionsVM
set_option maxRecDepth 8192
set_option maxHeartbeats 2000000

def Room (d : Nat) (c : Ctx) : Prop :=
  depth c < (config c).limit ∧ (config c).limit.toInt - (depth c).toInt ≤ (d : Int)

def Agree (d : Nat) (x y : Runner) : Prop :=
  ∀ (f : W) (s : Calls) (b : Bool), Room d s.1.2.1 → s.2.1 = [] → x f s b = y f s b

theorem childRoom {d : Nat} {c : Ctx} {h : Nested.Primitives} {s n i r m detail a}
    (room : Room (d+1) c) (ok : Nested.callArgs h s c n i r m detail = .inr a) :
    Room d a.2.1 := by
  obtain ⟨eq,lt⟩ := Nested.frameDepthNat ok room.1
  refine ⟨lt,?_⟩
  rw [Nested.callConfig ok,eq]
  have bound := room.2
  omega

theorem invokeAgree {d : Nat} {x y : Runner} (eq : Agree d x y)
    (f s c n args m b) (room : Room d c) :
    invokeImpl232 x f s c n args m b = invokeImpl232 y f s c n args m b := by
  by_cases h : 16 < f
  · rw [invokeExact _ _ _ _ _ _ _ _ h room.1,invokeExact _ _ _ _ _ _ _ _ h room.1,
        eq _ (start s c n args m b) _ room rfl,eq _ (detailed (start s c n args m b)) _ room rfl]
  · have fuel : f ≤ 16 := by rw [Int64.lt_iff_toInt_lt] at h; rw [Int64.le_iff_toInt_le]; omega
    rw [depthGuard _ _ _ _ _ _ _ _ (.inl fuel),depthGuard _ _ _ _ _ _ _ _ (.inl fuel)]

end DepthVM
