/- Region execution keeps its context across block and tail-prefix steps.
   Only instruction batches can invoke an ordinary child. Equality of
   these batches lifts through every loop iteration, including failures. -/
namespace DepthVM
open Invocation ChainReplay RegionsVM
set_option maxRecDepth 8192
set_option maxHeartbeats 2000000

theorem prefixAgree {d : Nat} {x y : Runner} (eq : Agree d x y) (a : Parameters)
    (msg f s c n bs snap m site) (room : Room (d+1) (Nested.expand c)) :
    prefixImpl a.sem (link a x) msg f s c n bs snap m site =
    prefixImpl a.sem (link a y) msg f s c n bs snap m site := by
  rw [prefixExact]
  unfold prefixModel
  dsimp only
  rw [instAgree eq a _ _ c _ _ _ _ _ _ _ room]
  rfl

theorem blockAgree {d : Nat} {x y : Runner} (eq : Agree d x y) (a : Parameters)
    (f s c n bs dom snap m frame) (room : Room (d+1) (Nested.expand c)) :
    block a.sem (link a x) f s c n bs dom snap m frame =
    block a.sem (link a y) f s c n bs dom snap m frame := by
  unfold block
  dsimp only
  rw [instAgree eq a _ _ c _ _ _ _ _ _ _ room]
  rfl

theorem loopAgree {d : Nat} {x y : Runner} (eq : Agree d x y) (a : Parameters)
    (r : Request) (k s frame) (room : Room (d+1) (Nested.expand r.c)) :
    loop a.sem (link a x) r k s frame = loop a.sem (link a y) r k s frame := by
  induction k generalizing s frame with
  | zero => rfl
  | succ k ih =>
    simp only [loop]
    rw [prefixAgree eq a _ _ _ r.c _ _ _ _ _ room, blockAgree eq a _ _ r.c _ _ _ _ _ _ room]
    simp only [ih]
    rfl

theorem runAgree {d : Nat} {x y : Runner} (eq : Agree d x y) (a : Parameters)
    (f s c n bs dom name args result m start tail) (room : Room (d+1) (Nested.expand c)) :
    RegionsVM.run a.sem (link a x) f s c n bs dom name args result m start tail =
    RegionsVM.run a.sem (link a y) f s c n bs dom name args result m start tail := by
  unfold RegionsVM.run evaluate
  rw [loopAgree eq a ⟨f,c,n,bs,dom,name,args,result,m,tail⟩ _ _ _ room]

theorem regionAgree {d : Nat} {x y : Runner} (eq : Agree d x y) (a : Parameters)
    (f s c n bs name args result m) (room : Room (d+1) (Nested.expand c)) :
    region a.sem (link a x) f s c n bs name args result m =
    region a.sem (link a y) f s c n bs name args result m := by
  unfold region
  dsimp only
  rw [runAgree eq a _ _ c _ _ _ _ _ _ _ _ _ room]
  rfl

end DepthVM
