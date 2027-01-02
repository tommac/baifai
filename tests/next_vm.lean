/- Bind the body and return ports of the linked interpreter to the single
   block of send in LoadedForward.image. Byte 243 names that block. The
   invocation, trace mode, budgets, branch to the slow path and callback
   behavior inside the child remain quantified. -/
namespace NextVM
open Invocation ChainReplay RegionsVM TailCost ForwardVM LoadedForward
set_option maxRecDepth 8192
set_option maxHeartbeats 1600000

def sender (a : Parameters) : Parameters :=
  let p := a.ops
  let code := fun bs pc =>
    if bs = [243] ∧ pc = 0 then [246,284] else p.code bs pc
  let jump := fun (s : Store) c n bs q r =>
    if bs = [243] ∧ q.pc = 0 then
      .inr (true,Operands.reg r (operand image 289),[],[],0,s.arena)
    else p.jump s c n bs q r
  {a with ops := {p with code, jump}}

def program (a : Parameters) (d : Defaults) := attach (install image (sender a)) d
def machineOps (a : Parameters) (d : Defaults) :=
  link (program a d) (DepthVM.closed (program a d))

-- The final EMIT is neither a CALL nor a copy. This rules out the
-- suspension branch even though bodyEntry requests tail-call detection.
theorem site (a d) : (machineOps a d).site [243] 0 = (-1,0) := by
  let b := program a d
  let h := prepare b.ops
  let p := {b.site with code := b.ops.code, get := b.ops.get, dst := h.dst, op := h.op, args := h.operands}
  change TailSite.site p [243] 0 = _
  have absent : TailSite.index p [246,284] 2 = -1 := by
    rw [TailSite.index]
    rfl
  rw [TailSite.siteExact]
  have code : p.code [243] 0 = [246,284] := by rfl
  have count : size ([246,284] : List Nat) = 2 := by rfl
  simp only [TailSite.quoteSite,code,count,absent]
  rfl

theorem paidReturn (e p s c n r z) (bounded : Valid c.cfg s)
    (ok : terminator e p s c n r = .inr z) : Paid c.cfg s z := by
  unfold terminator at ok
  split at ok
  · rename_i fast
    cases ok
    exact charged _ _ bounded (of_decide_eq_true fast)
  · exact counted _ _ _ _ _ _ _ bounded ok

def Outcome (a : Parameters) (d : Defaults) (c : Context) (s : Store) (x : W)
    (out : Done ⊕ Suspension) : Prop :=
  c.cfg.emit = true ∧
  ∃ fuel child ack z,
    out = .inl (ack.1,z) ∧ Valid c.cfg z ∧
    child.2.2.2.1 = [x] ∧ config child.2.1 = c.cfg ∧
    depth child.2.1 = depth (Nested.expand c) + 1 ∧ depth child.2.1 < c.cfg.limit ∧
    entered (DepthVM.closed (program a d)) fuel child = .inr ack ∧
    Mono child.1 ack.2 ∧
    z.output = ack.2.output ++ (a.ops.primitives.display ack.2.arena ack.1 ++ "\n") ∧
    used z - used s = (used ack.2 - used child.1) + 3

def frame : RegionsVM.Frame := ⟨0,-1,[],[],0,0⟩
def snap (r : Request) : Snapped := ⟨r.area,r.args,r.result,[],[],0⟩

theorem oneBlock (a d) (r : Request) (s x b)
    (code : r.blocks = [243]) (arg : r.args = [x]) (bounded : Valid r.c.cfg s)
    (ok : block a.sem (machineOps a d) (r.fuel-1) s r.c r.node r.blocks r.dom
      (snap r) r.m frame = .inr b) :
    b.1.1 = true ∧ Outcome a d r.c s x (.inl (b.1.2.1,b.2)) := by
  let p := machineOps a d
  let start := logBlock p s r.c r.node (snap r) 0
  have stable : Stable s start := by
    unfold start logBlock
    split
    · exact blockStable _ _ _ _ _ _ _
    · exact ⟨rfl,rfl,rfl⟩
  have ins : (machineOps a d).code r.blocks (snap r).pc = [246,284] := by
    rw [code]; rfl
  unfold block at ok
  dsimp only at ok
  rw [ins] at ok
  split at ok
  · contradiction
  split at ok
  · contradiction
  rename_i z hit
  obtain ⟨permit,valid,fuel,pre,child,ack,after,_,_,args,_,cfg,limit,
      call,_,mono,_,slots,output,bill⟩ :=
    forward (install image (sender a)) d (r.fuel-1-1) start r.c r.node r.blocks
      246 284 (snap r) r.m z (pair _) rfl (stable.valid bounded) hit
  have passed := passes (sender a) d _ _ _ _ _ _ _ arg args
  split at ok
  · contradiction
  split at ok
  · contradiction
  rename_i arena guardOK _ t term
  have paid := paidReturn _ _ {z.2 with arena} r.c _ _ _ valid term
  rw [code] at ok
  have ret : (machineOps a d).jump t r.c r.node [243] frame z.1 =
      .inr (true,ack.1,[],[],0,t.arena) := by
    rw [slots]
    rfl
  rw [ret] at ok
  cases ok
  refine ⟨rfl,permit,_,child,ack,t,rfl,paid.valid,passed,cfg,(Nested.frameDepth args).1,
    limit,call,mono,?_,?_⟩
  · rw [paid.fields.2.1,output]; rfl
  · have before : used s = used start := by rw [used,used,stable.1,stable.2.1]
    have last : used t = used z.2 + 1 := paid.tick
    omega

-- Fold the exact extracted loop lap, including both the trace and cache
-- branches. No premise supplies the batch, paid counters or output.
theorem onlyLap (e : Sem) (p : Ops) (r : Request) (s out) (P : Done ⊕ Suspension → Prop)
    (off : p.site r.blocks frame.pc = (-1,0))
    (completed : ∀ b, block e p (r.fuel-1) s r.c r.node r.blocks r.dom (snap r) r.m frame = .inr b →
      b.1.1 = true ∧ P (.inl (b.1.2.1,b.2)))
    (path : LoopImage.Runs e p r (LoopImage.beginImpl r s emptyState) (.inr out)) :
    P out := by
  have step : ∃ answer, LoopImage.Step e p r
        (LoopImage.beginImpl r s emptyState) = .inl answer ∧
        ∀ v, answer = .inr v → P v := by
    have begin : LoopImage.beginImpl r s emptyState = (frame,s,ticks r.c s) := by
      rw [LoopImage.beginExact]; rfl
    simp only [LoopImage.Step,begin,LoopImage.lapExact]
    simp only [LoopImage.lapSpec,off,show decide ((0 : W) > 0) = false by decide,
      Bool.and_false,Bool.false_eq_true,↓reduceIte]
    cases hit : block e p (r.fuel-1) s r.c r.node r.blocks r.dom
        ⟨r.area,r.args,r.result,frame.params,frame.slots,frame.pc⟩ r.m frame with
    | inl err => exact ⟨.inl err,rfl,fun _ h => by cases h⟩
    | inr b =>
      obtain ⟨stop,proof⟩ := completed b hit
      dsimp only
      rw [stop]
      exact ⟨_,rfl,fun _ h => by cases h; exact proof⟩
  obtain ⟨answer,first,done⟩ := step
  exact done _ (LoopImage.unique (.stop first) path)

theorem region (a d) (r : Request) (s x out)
    (code : r.blocks = [243]) (arg : r.args = [x]) (bounded : Valid r.c.cfg s)
    (ok : RegionsVM.run a.sem (machineOps a d) r.fuel s r.c r.node r.blocks r.dom
      r.area r.args r.result r.m emptyState r.tail = .inr out) :
    Outcome a d r.c s x out := by
  have path := (LoopImage.simulation (program a d) r s emptyState (.inr out) bounded).mpr ok
  have off : (machineOps a d).site r.blocks frame.pc = (-1,0) := by rw [code]; exact site a d
  exact onlyLap a.sem (machineOps a d) r s out (Outcome a d r.c s x) off
    (fun b => oneBlock a d r s x b code arg bounded) path

def body (a d f s c n x m skip) :=
  let p := machineOps a d
  bodyEntry (semantics a.sem p) (RegionsVM.dispatch a.sem p) f s c n [x] m skip

theorem bodyResult (a d f s c n x m skip out)
    (code : n.regions.body = .inr [243])
    (pre : n.regions.requires = .inl ()) (dec : n.regions.variant = .inl ())
    (bounded : Valid c.cfg s) (ok : body a d f s c n x m skip = .inr out) :
    Outcome a d c s x out := by
  obtain ⟨_,r,k,entered,ranked,last⟩ := checkedEntry _ _ _ _ _ _ _ _ _ _ ok
  have initial : r = (4,s) := by
    cases skip <;> simp [enter,pre] at entered <;> exact entered.symm
  rw [initial] at ranked
  simp only [rank,dec,Sum.inr.injEq] at ranked
  rw [← ranked] at last
  unfold regionStart RegionsVM.dispatch at last
  dsimp only at last
  rw [code] at last
  have run := fun cache => region a d ⟨f-2,c,n,[243],cache,"body",[x],-2,.inl (),true⟩ s x out
    rfl rfl bounded
  split at last <;> exact run _ last

theorem noSuspension (a d c s x u) : ¬Outcome a d c s x (.inr u) := by
  rintro ⟨_,_,_,_,_,bad,_⟩
  cases bad

theorem denied (a d c s x out) (off : c.cfg.emit = false) :
    ¬Outcome a d c s x out := by
  intro ok
  exact Bool.false_ne_true (off.symm.trans ok.1)

theorem shallow (a d c s x out)
    (low : c.cfg.limit ≤ depth (Nested.expand c) + 1) :
    ¬Outcome a d c s x out := by
  rintro ⟨_,_,_,_,_,_,_,_,_,growth,bound,_⟩
  rw [growth] at bound
  exact Int64.not_le.mpr bound low

theorem minimum (a d c s x v z) (ok : Outcome a d c s x (.inl (v,z))) :
    used s + 3 ≤ used z := by
  obtain ⟨_,_,child,ack,t,same,_,_,_,_,_,_,mono,_,bill⟩ := ok
  cases same
  unfold used at *
  unfold Mono at mono
  omega

theorem tooShort (a d c s x out)
    (low : (stepsCap c.cfg).toInt + (contractsCap c.cfg).toInt < used s + 3) :
    ¬Outcome a d c s x out := by
  intro ok
  have ⟨_,_,child,ack,t,same,bounded,_⟩ := ok
  rw [same] at ok
  have least := minimum _ _ _ _ _ _ _ ok
  unfold Valid Clock.Bounded at bounded
  unfold used stepsCap contractsCap at *
  omega

-- Changing RET %0 to RET %1 reads unit even with both opcodes intact.
theorem changedReturn (r : Snapped) (v : W) (nonzero : v ≠ 0) :
    Operands.reg {r with slots := [v,0]} (operand (image.set 290 1) 289) ≠ v := by
  exact Ne.symm nonzero

end NextVM
