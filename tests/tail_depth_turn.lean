/- Ordinary calls in the precondition, measure, body, postcondition or
   resumed suffix all see the same context until entering a callee. -/
namespace DepthVM
open Invocation ChainReplay RegionsVM
set_option maxRecDepth 8192
set_option maxHeartbeats 2000000

variable {d : Nat} {x y : Runner}

theorem bodyAgree (eq : Agree d x y) (a : Parameters) (f s c n args m b)
    (room : Room (d+1) (Nested.expand c)) :
    bodyEntry (semantics a.sem (link a x)) (dispatch a.sem (link a x)) f s c n args m b =
    bodyEntry (semantics a.sem (link a y)) (dispatch a.sem (link a y)) f s c n args m b := by
  have contracts := fun g t node bs name l result k =>
    regionAgree eq a g t c node bs name l result k room
  have code := fun g t node bs dom name l result k start tail =>
    runAgree eq a g t c node bs dom name l result k start tail room
  simp only [bodyExact232, bodyModel, enter, rank, fail, regionStart, dispatch, semantics,
    contracts, code]
  rfl

theorem finishAgree (eq : Agree d x y) (a : Parameters) (f c n args v)
    (room : Room (d+1) (Nested.expand c)) :
    finish (semantics a.sem (link a x)) (host a.sem (link a x) a.raw) f c n args v =
    finish (semantics a.sem (link a y)) (host a.sem (link a y) a.raw) f c n args v := by
  have post := fun g t node bs name l result k =>
    regionAgree eq a g t c node bs name l result k room
  simp only [finish, leave, bypass, fail, semantics, host, post]
  rfl

theorem startAgree (a : Parameters) (x y : Runner) (e : Entry) :
    Transfer.traceStart (ports (link a x)) e = Transfer.traceStart (ports (link a y)) e := by
  unfold Transfer.traceStart ports
  rfl

theorem skipAgree (a : Parameters) (x y : Runner) (c n) :
    Transfer.skip (semantics a.sem (link a x)) c n =
    Transfer.skip (semantics a.sem (link a y)) c n := by
  simp only [Transfer.skip, elisionExact, bypass, semantics, link]

theorem suspendAgree (a : Parameters) (x y : Runner) (s b u) :
    Transfer.suspend (semantics a.sem (link a x)) (host a.sem (link a x) a.raw)
      (ports (link a x)) s b u =
    Transfer.suspend (semantics a.sem (link a y)) (host a.sem (link a y) a.raw)
      (ports (link a y)) s b u := by
  simp only [Transfer.suspend,skipAgree a x y]
  rfl

theorem turnAgree (eq : Agree d x y) (a : Parameters) (f) (s : Calls) (b)
    (room : Room (d+1) s.1.2.1) :
    (machine a.sem (link a x) a.raw).turn f s b =
    (machine a.sem (link a y) a.raw).turn f s b := by
  have entry := fun g t n args m skip =>
    bodyAgree eq a g t (Transfer.ctx s.1.2.1) n args m skip room
  have done := fun g n args v => finishAgree eq a g (Transfer.ctx s.1.2.1) n args v room
  simp only [machine, Transfer.vm, Transfer.turnExact, Transfer.turn, startAgree a x y, skipAgree a x y,
    entry, finishExact, done, suspendAgree a x y]

theorem restoreAgree (eq : Agree d x y) (a : Parameters) (f) (p : Saved) (v : Done)
    (room : Room (d+1) (Nested.expand p.ctx)) :
    restore (host a.sem (link a x) a.raw) f p v =
    restore (host a.sem (link a y) a.raw) f p v := by
  unfold restore host
  dsimp only
  rw [runAgree eq a _ _ p.ctx _ _ _ _ _ _ _ _ _ room]
  rfl

theorem feeAgree (a : Parameters) (x y : Runner) (cfg due r) :
    charge (host a.sem (link a x) a.raw) cfg due r =
    charge (host a.sem (link a y) a.raw) cfg due r := by
  unfold charge
  rfl

theorem resumedAgree (eq : Agree d x y) (a : Parameters) (f) (p : Saved) (v : Done)
    (room : Room (d+1) (Nested.expand p.ctx)) :
    resumed (semantics a.sem (link a x)) (host a.sem (link a x) a.raw) f p v =
    resumed (semantics a.sem (link a y)) (host a.sem (link a y) a.raw) f p v := by
  have done := fun out => finishAgree eq a (f-1) p.ctx p.node p.entry.args out room
  simp only [resumed, restoreAgree eq a f p v room, done, feeAgree a x y]

end DepthVM
