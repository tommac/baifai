/- A saved suspension records the index selected by the positive-cost site.
   Its successor fits the signed word even when the enclosing list length
   has only a modular representation. No assumptions on child runners. -/
namespace SuffixVM
open Invocation ChainReplay RegionsVM TailCost
set_option maxRecDepth 8192
set_option maxHeartbeats 350000

def Index (i : W) : Prop := 0 ≤ i.toInt ∧ i.toInt + 1 < 2^63
def Stack (s : Calls) : Prop := ∀ p ∈ s.2.1, Index p.index

theorem prefixIndex (p : Ops) (e msg f s c n bs snap m) (site : W × W) (u)
    (index : Index site.1)
    (ok : prefixImpl e p msg f s c n bs snap m site = .inr (.inr u)) :
    Index u.2.2.1 := by
  rw [prefixExact] at ok
  unfold prefixModel at ok
  dsimp only at ok
  split at ok
  · contradiction
  split at ok
  · contradiction
  cases ok
  exact index

variable {a : Parameters} {child : Runner}

theorem loopIndex (r : Request) (k s q u)
    (ok : loop a.sem (link a child) r k s q = some (.inr (.inr u))) :
    Index u.2.2.1 := by
  induction k generalizing s q with
  | zero => contradiction
  | succ k ih =>
    rw [loop] at ok
    dsimp only at ok
    split at ok
    · rename_i atSite
      have fee := of_decide_eq_true (Bool.and_eq_true _ _ |>.mp atSite).2
      apply prefixIndex _ _ _ _ _ _ _ _ _ _ _ _ _ (Option.some.inj ok)
      let h := prepare a.ops
      let site := {a.site with code := a.ops.code, get := a.ops.get, dst := h.dst, op := h.op, args := h.operands}
      change Index (TailSite.site site r.blocks q.pc).1
      obtain ⟨low,lt,_⟩ := TailSite.callSelected site r.blocks q.pc fee
      have bound := (size (site.code r.blocks q.pc)).toInt_lt
      have signed := Int64.le_iff_toInt_le.mp low
      have zero : (0 : W).toInt = 0 := rfl
      unfold Index
      omega
    · split at ok
      · cases ok
      split at ok
      · cases ok
      exact ih _ _ ok

theorem runIndex (f s c n bs dom area args result m start tail u)
    (ok : RegionsVM.run a.sem (link a child) f s c n bs dom area args result m start tail =
       .inr (.inr u)) : Index u.2.2.1 := by
  unfold RegionsVM.run at ok
  cases h : evaluate a.sem (link a child) ⟨f,c,n,bs,dom,area,args,result,m,tail⟩ s start with
  | none => rw [h] at ok; contradiction
  | some v =>
    rw [h] at ok
    change v = _ at ok
    subst v
    unfold evaluate at h
    exact loopIndex _ _ _ _ _ h

theorem bodyIndex (f s c n args m pre u)
    (ok : bodyEntry (semantics a.sem (link a child)) (dispatch a.sem (link a child))
      f s c n args m pre = .inr (.inr u)) : Index u.2.2.1 := by
  obtain ⟨_,_,_,_,_,last⟩ := checkedEntry _ _ _ _ _ _ _ _ _ _ ok
  unfold regionStart dispatch at last
  dsimp only at last
  split at last <;> exact runIndex _ _ _ _ _ _ _ _ _ _ _ _ _ last

theorem turnIndex (f s z b) (before : Stack s)
    (ok : (machine a.sem (link a child) a.raw).turn f s b = .inr z) : Stack z := by
  change Transfer.turnImpl _ _ _ _ _ _ _ = _ at ok
  rw [Transfer.turnExact] at ok
  unfold Transfer.turn at ok
  dsimp only at ok
  split at ok
  · contradiction
  split at ok
  · contradiction
  rename_i u h
  have index := bodyIndex _ _ _ _ _ _ _ _ h
  unfold Transfer.suspend at ok
  dsimp only at ok
  split at ok
  · contradiction
  split at ok <;> cases ok
  · intro x mem
    simp only [List.mem_append,List.mem_singleton] at mem
    rcases mem with old | rfl
    · exact before x old
    · exact index
  · exact before

theorem pathIndex (f b k s z result) (before : Stack s)
    (path : Path (machine a.sem (link a child) a.raw) f b k s z result) :
    Stack z := by
  induction path with
  | last _ => exact before
  | more h _ _ _ ih => exact ih (turnIndex _ _ _ _ before h)

theorem restoreRank (f b k) (s : Calls) (z result) (empty : s.2.1 = [])
    (path : Path (machine a.sem (link a child) a.raw) f b k s z result)
    (p : Saved) (mem : p ∈ z.2.1.reverse)
    (batchOps fuel store bs code count snap m) :
    (p.index + 1).toInt = p.index.toInt + 1 ∧
    Ranked count (beginImpl batchOps fuel store p.ctx p.node bs code count snap m (p.index + 1)) := by
  have init : Stack s := by simp [Stack,empty]
  have ⟨low,high⟩ := pathIndex _ _ _ _ _ _ init path p (List.mem_reverse.mp mem)
  have next : (p.index + 1).toInt = p.index.toInt + 1 := by
    rw [Int64.toInt_add, show (1 : W).toInt = 1 by rfl, Int.bmod_eq_of_le] <;> omega
  exact ⟨next,initialRank _ _ _ _ _ _ _ _ _ _ _ (by omega)⟩

end SuffixVM
