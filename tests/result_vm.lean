/- Extracted GET and WRITE complete a data path through two instructions
   in the existing linked batch interpreter. The successful result entails
   invocation of the closed runner and both local charges. No preselected
   nested result, billing path or permission is assumed. -/
namespace ForwardVM
open Invocation ChainReplay TailCost RegionsVM
set_option linter.unusedVariables false
set_option maxRecDepth 8192
set_option maxHeartbeats 1600000

def fetch (xs : List Nat) (i : W) : Unit ⊕ Nat :=
  if i < 0 then .inl () else
    match xs[i.toInt.toNat]? with
    | none => .inl ()
    | some x => .inr x

-- OBSERVED

theorem firstGet (d i j : Nat) : get d [i,j] 0 = i := by rfl
theorem secondGet (d i j : Nat) : get d [i,j] 1 = j := by rfl
theorem firstWrite (setAt pad v) : write setAt pad [] 0 v = [v] := by rfl
theorem secondWrite (setAt pad v) : write setAt pad [v] 1 0 = [v,0] := by rfl

-- The displayed value, mock cursor state and overlay must not be lost
-- when the instruction consumes a step or a contract tick.
structure Paid (cfg : Config) (s z : Store) : Prop where
  valid : Valid cfg z
  mono : Mono s z
  tick : used z = used s + 1
  fields : z.arena = s.arena ∧ z.output = s.output ∧ z.mocks = s.mocks ∧
           z.depth = s.depth ∧ z.rest = s.rest
  counters : if s.depth > 0 then z.steps = s.steps ∧ z.contracts = s.contracts + 1
             else z.steps = s.steps + 1 ∧ z.contracts = s.contracts

theorem charged (cfg s) (valid : Valid cfg s) (room : budgetImpl cfg s > 1) :
    Paid cfg s (addImpl s 1) := by
  obtain ⟨v,m,one⟩ := addSpent _ _ 1 valid (Int.le_of_lt (Int64.lt_iff_toInt_lt.mp room))
  refine ⟨v,m,one,?_,?_⟩ <;> rw [addExact] <;>
    simp only [add,decide_eq_true_eq,ite_eq_right (by decide : ¬(1 : W) ≤ 0)] <;>
    split <;> simp

theorem counted (e hist s c n loc z) (valid : Valid c.cfg s)
    (step : tickImpl e hist s c n loc = .inr z) : Paid c.cfg s z := by
  obtain ⟨v,m,one⟩ := tickSpent _ _ _ _ _ _ _ valid step
  refine ⟨v,m,one,?_,?_⟩
  all_goals rw [tickExact] at step
  all_goals simp only [tickModel,decide_eq_true_eq] at step
  all_goals split at step <;> split at step <;> first | contradiction | skip
  all_goals cases step <;> simp_all

def channel (a : Parameters) := {a.batch with get := a.ops.get}
def dispatch (a : Parameters) :=
  Nested.run (prepare a.ops) (DepthVM.closed a) (Ordinary.execute (prepare a.ops) a.choices)
def driver (a : Parameters) := Nested.batchOps (prepare a.ops) (DepthVM.closed a)
  (Ordinary.execute (prepare a.ops) a.choices) a.sem a.ops.hist (channel a)

theorem linkedBatch (a : Parameters) :
    (link a (DepthVM.closed a)).insts = batch (driver a) := by rfl

-- Specialize neither the budget choice nor tracing. If an effect or call
-- completed in a batch entered without debt, the actual dispatch must have
-- succeeded on a state charged exactly once, even on the last budget unit.
def fresh (cfg : Config) (s : Store) (slots : Args) (pc rank : W) : Cursor :=
  ⟨pc,slots,s,0,budgetImpl cfg s,rank⟩

def saved (h : Nested.Primitives) (slots : Args) (i : Nat) (z : Done) :=
  h.write slots (h.dst i) z.1

attribute [local irreducible] DepthVM.closed Nested.run invokeImpl232

theorem step (a : Parameters) (f s c n bs ins count snap m start)
    (src : Store) (slots : Args) (pc rank : W) (i : Nat) (result : Snapped × Store)
    (live : pc < count) (idx : a.ops.get ins pc = i)
    (kind : Nested.effectOrCall ((prepare a.ops).op i)) (valid : Valid c.cfg src)
    (ok : runBatch (driver a) f s c n bs ins count snap m start
      (fresh c.cfg src slots pc rank) = .inr result) :
    ∃ g z out, (g = f-1 ∨ g = f-1-1) ∧ Paid c.cfg src z ∧
      dispatch a g z (Nested.expand c) n bs i {snap with slots := slots} m = .inr out ∧
      runBatch (driver a) f s c n bs ins count snap m start
        (fresh c.cfg out.2 (saved (prepare a.ops) slots i out)
          (pc+1) (Clock.posOr0 (count-(pc+1)))) = .inr result := by
  have index : (channel a).get ins pc = i := idx
  rw [runBatch] at ok
  unfold driver fresh at ok
  have choice := Nested.noBypass (prepare a.ops) (DepthVM.closed a)
    (Ordinary.execute (prepare a.ops) a.choices) a.sem a.ops.hist (channel a)
    f s c n bs ins count snap m start (fresh c.cfg src slots pc rank) live
    (by change Nested.effectOrCall ((prepare a.ops).op ((channel a).get ins pc)); rw [index]; exact kind)
  have zero : addImpl src 0 = src := by rw [addExact]; rfl
  simp only [fresh,index,zero,Int64.zero_add,decide_eq_true_eq] at choice
  split at choice
  · rename_i fast
    split at choice
    · rw [choice] at ok; cases ok
    · rename_i out hit
      rw [choice] at ok
      exact ⟨_,_,_,.inl rfl,charged _ _ valid fast,hit,ok⟩
  · have one : (driver a).one (f-1) src c n bs i {snap with slots := slots} m =
        Nested.evalOne (prepare a.ops) (Nested.counted a.sem a.ops.hist) (dispatch a) (f-1) src
          (Nested.expand c) n bs i {snap with slots := slots} m := by rfl
    unfold driver at one
    rw [one,Nested.evalExact] at choice
    simp only [Nested.evalModel,Nested.counted,Nested.ctxExact] at choice
    split at choice
    · rw [choice] at ok; cases ok
    · rename_i value executed
      rw [choice] at ok
      split at executed
      · contradiction
      · rename_i z tick
        split at executed
        · contradiction
        · unfold Nested.applyReply at executed
          split at executed
          · contradiction
          · rename_i out hit
            cases executed
            exact ⟨_,_,_,.inr rfl,counted _ _ _ _ _ _ _ valid tick,hit,ok⟩

-- Stronger than stability of the two counters. Reading a call argument
-- can allocate in the arena, never change output, mocks, trace or depth.
def ExceptArena (s z : Store) := z = {s with arena := z.arena}

theorem reads (h s r ops count ty q) :
    ExceptArena q.state (Operands.scan h s r ops count ty q).1 := by
  rw [Operands.scan]
  split
  · rename_i v step
    rw [Operands.readLapExact] at step
    simp only [Operands.lap,Operands.stop,Operands.more] at step
    split at step
    · cases step; rfl
    · contradiction
  · rename_i u step
    have ih := reads h s r ops count ty u
    rw [Operands.readLapExact] at step
    simp only [Operands.lap,Operands.stop,Operands.more] at step
    split at step
    · contradiction
    · cases step
      exact ih
termination_by Operands.remaining count q
decreasing_by exact Operands.shorter h s r ops count ty q _ (by assumption)

theorem beforeCall (a : Parameters) (s c n i r m e)
    (ok : Nested.callArgs (prepare a.ops) s c n i r m true = .inr e) :
    ExceptArena s e.1 := by
  rw [Nested.callStore ok]
  unfold prepare Operands.withReads
  dsimp only [Operands.reads]
  exact reads _ _ _ _ _ _ _

def entered (runner : Runner) (f : W) (e : Entry) :=
  invokeImpl232 runner f e.1 e.2.1 e.2.2.1 e.2.2.2.1 e.2.2.2.2.1 e.2.2.2.2.2

theorem nested (a : Parameters) (f z c n bs i r m out)
    (op : (prepare a.ops).op i = 96) (valid : Valid (config c) z)
    (hit : dispatch a f z c n bs i r m = .inr out) :
    ∃ e, Nested.callArgs (prepare a.ops) z c n i r m true = .inr e ∧
      ExceptArena z e.1 ∧ config e.2.1 = config c ∧
      depth e.2.1 < (config c).limit ∧
      (∀ runner, DepthVM.Solves a runner → entered runner (f-1) e = .inr out) ∧
      Valid (config c) out.2 ∧ Mono z out.2 := by
  have seen : dispatch a f z c n bs i r m =
      Nested.op96 (prepare a.ops) (DepthVM.closed a) f z c n bs i r m := by
    simp only [dispatch,Nested.run,op,beq_self_eq_true,ite_true]
  rw [seen] at hit
  have calls : Nested.InvocationSafe (DepthVM.closed a) := by
    unfold DepthVM.closed
    exact invocation a (2^64)
  have safe := Nested.callSafe (Operands.readsSafe a.ops.primitives a.ops.operands)
    calls f z c n bs i r m out valid hit
  rw [Nested.callExact] at hit
  unfold Nested.call Nested.guard at hit
  split at hit
  · contradiction
  split at hit
  · contradiction
  · rename_i e args
    refine ⟨e,args,beforeCall a _ _ _ _ _ _ _ args,Nested.callConfig args,?_,?_,safe⟩
    · rw [(Nested.frameDepth args).1]
      exact (Nested.accepted args).2
    intro runner law
    unfold entered
    rw [← DepthVM.uniqueCall law]
    exact hit

theorem emitted (a : Parameters) (f z c n bs i r m out v)
    (op : (prepare a.ops).op i = 112)
    (input : (prepare a.ops).operands i = [(6,0)]) (slots : r.slots = [v])
    (hit : dispatch a f z c n bs i r m = .inr out) :
    (config c).emit = true ∧ out = (0,{z with output :=
      z.output ++ ((prepare a.ops).display z.arena v ++ "\n")}) := by
  have seen : dispatch a f z c n bs i r m =
      Nested.op112 (prepare a.ops) (DepthVM.closed a) f z c n bs i r m := by
    simp only [dispatch,Nested.run,op]
    rfl
  rw [seen,Nested.emitExact] at hit
  unfold Nested.emit Nested.guard at hit
  split at hit
  · contradiction
  split at hit
  · contradiction
  · rename_i allow
    have showValue : Nested.read (prepare a.ops) z c i r 0 = (z,v) := by
      unfold Nested.read
      rw [input]
      cases r
      dsimp only at slots
      subst slots
      rfl
    simp only [showValue,Nested.outputExact] at hit
    exact ⟨by simpa using allow, (Sum.inr.inj hit).symm⟩

-- Instantiate the previously abstract instruction and slot accessors.
-- None of their missing-index, update or padding callbacks is reached on
-- this two-instruction path, even with an arbitrary starting store.
structure Defaults where
  fallback : Nat
  setAt : Args → W → W → Args
  pad : Args → W → Args

def attach (a : Parameters) (d : Defaults) : Parameters :=
  let ops := {a.ops with get := get d.fallback, primitives := {a.ops.primitives with write := write d.setAt d.pad}}
  {a with ops := ops}

structure Pair (a : Parameters) (i j : Nat) : Prop where
  call : a.ops.primitives.op i = 96
  dst : a.ops.primitives.dst i = 0
  emit : a.ops.primitives.op j = 112
  unit : a.ops.primitives.dst j = 1
  fromCall : a.ops.primitives.operands j = [(6,0)]

def Success (a : Parameters) (f : W) (s : Store) (c : Context) (n : Node) (bs : Blocks)
    (i j : Nat) (r : Snapped) (m : Measure) (z : Snapped × Store) :=
  (link a (DepthVM.closed a)).insts f s c n bs [i,j] 2 r m 0 = .inr z

theorem last (a f s c n bs i j r m rank state slots z)
    (ok : runBatch (driver a) f s c n bs [i,j] 2 r m 0
      (fresh c.cfg state slots 2 rank) = .inr z) :
    z = ({r with slots := slots},state) := by
  rw [runBatch,lapExact] at ok
  simp only [lap,fresh,done] at ok
  exact (Sum.inr.inj ok).symm

-- The output suffix uses the handle returned by this very invocation.
-- Neither its value nor the child's output and charge are chosen by a
-- fixture. Only the instruction fields and entry conditions are supplied.
def Report (a : Parameters) (f : W) (s : Store) (c : Context) (n : Node) (i : Nat)
    (r : Snapped) (m : Measure) (z : Snapped × Store) : Prop :=
  c.cfg.emit = true ∧ Valid c.cfg z.2 ∧
  ∃ fuel before child ack after,
    (fuel = f-1 ∨ fuel = f-1-1) ∧ Paid c.cfg s before ∧
    Nested.callArgs (prepare a.ops) before (Nested.expand c) n i r m true = .inr child ∧
    ExceptArena before child.1 ∧ config child.2.1 = c.cfg ∧
    depth child.2.1 < c.cfg.limit ∧
    entered (DepthVM.closed a) (fuel-1) child = .inr ack ∧
    (∀ runner, DepthVM.Solves a runner → entered runner (fuel-1) child = .inr ack) ∧
    Mono child.1 ack.2 ∧ Paid c.cfg ack.2 after ∧
    z.1 = {r with slots := [ack.1,0]} ∧
    z.2 = {after with output := ack.2.output ++ (a.ops.primitives.display ack.2.arena ack.1 ++ "\n")} ∧
    used z.2 - used s = (used ack.2 - used child.1) + 2

attribute [local irreducible] driver dispatch
theorem forward (a : Parameters) (d : Defaults) (f s c n bs i j r m z)
    (code : Pair a i j) (initial : r.slots = []) (bounded : Valid c.cfg s)
    (ok : Success (attach a d) f s c n bs i j r m z) :
    Report (attach a d) f s c n i r m z := by
  let b := attach a d
  have call : (prepare b.ops).op i = 96 := code.call
  have out : (prepare b.ops).op j = 112 := code.emit
  have select : Nested.effectOrCall ((prepare b.ops).op i) := by
    rw [call]; exact List.mem_cons_self
  have select' : Nested.effectOrCall ((prepare b.ops).op j) := by
    rw [out]; exact List.mem_cons_of_mem _ List.mem_cons_self
  unfold Success at ok
  rw [linkedBatch,batch,beginExact] at ok
  obtain ⟨fuel,pre,ack,source,paid,called,next⟩ :=
    step b f s c n bs [i,j] 2 r m 0 s r.slots 0 (Clock.posOr0 2) i z
      (by decide) (firstGet d.fallback i j) select bounded ok
  obtain ⟨child,args,fields,cfg,admit,solves,bound,mono⟩ := nested b fuel pre (Nested.expand c) n bs i r m ack call paid.valid called
  have first : saved (prepare b.ops) r.slots i ack = [ack.1] := by
    change write d.setAt d.pad r.slots (a.ops.primitives.dst i) ack.1 = _
    rw [code.dst,initial,firstWrite]
  rw [first] at next
  obtain ⟨g,after,w,_,paid',sent,endRun⟩ :=
    step b f s c n bs [i,j] 2 r m 0 ack.2 [ack.1] 1 (Clock.posOr0 (2-1)) j z
      (by decide) (secondGet d.fallback i j) select' bound next
  obtain ⟨allow,answer⟩ := emitted b g after (Nested.expand c) n bs j {r with slots := [ack.1]} m w ack.1 out code.fromCall rfl sent
  rw [answer] at endRun
  have endEq := last b f s c n bs i j r m (Clock.posOr0 (2-2)) _ _ z endRun
  have second : ∀ z, saved (prepare b.ops) [ack.1] j (0,z) = [ack.1,0] := by
    intro x
    change write d.setAt d.pad [ack.1] (a.ops.primitives.dst j) 0 = _
    rw [code.unit,secondWrite]
  rw [second] at endEq
  have unchanged : child.1.steps = pre.steps ∧ child.1.contracts = pre.contracts :=
    by rw [show child.1 = _ from fields]; exact ⟨rfl,rfl⟩
  have same : used child.1 = used pre := by rw [used,used,unchanged.1,unchanged.2]
  have mchild : Mono child.1 ack.2 := by rw [show child.1 = _ from fields]; exact mono
  have billed := paid.tick
  have charged := paid'.tick
  have preserved := paid'.fields
  subst z
  refine ⟨allow,paid'.valid,fuel,pre,child,ack,after,source,paid,args,fields,cfg,admit,
    solves _ (DepthVM.solution b),solves,mchild,paid',rfl,?_,?_⟩
  · dsimp only
    rw [preserved.1,preserved.2.1]
    rfl
  · change used after - used s = _
    omega

theorem denied (a : Parameters) (d : Defaults) (f s c n bs i j r m z)
    (code : Pair a i j) (initial : r.slots = []) (bounded : Valid c.cfg s)
    (off : c.cfg.emit = false) :
    ¬ Success (attach a d) f s c n bs i j r m z := by
  intro ok
  have permission := (forward a d _ _ _ _ _ _ _ _ _ _ code initial bounded ok).1
  rw [off] at permission
  contradiction

theorem minimum (a : Parameters) (d : Defaults) (f s c n bs i j r m z)
    (code : Pair a i j) (initial : r.slots = []) (bounded : Valid c.cfg s)
    (ok : Success (attach a d) f s c n bs i j r m z) :
    used s + 2 ≤ used z.2 := by
  obtain ⟨_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,mono,_,_,_,bill⟩ :=
    forward a d f s c n bs i j r m z code initial bounded ok
  unfold used at *
  unfold Mono at mono
  omega

theorem tooShort (a : Parameters) (d : Defaults) (f s c n bs i j r m z)
    (code : Pair a i j) (initial : r.slots = []) (bounded : Valid c.cfg s)
    (short : (stepsCap c.cfg).toInt + (contractsCap c.cfg).toInt < used s + 2) :
    ¬Success (attach a d) f s c n bs i j r m z := by
  intro ok
  have after := (forward a d f s c n bs i j r m z code initial bounded ok).2.1
  have lo := minimum a d f s c n bs i j r m z code initial bounded ok
  unfold Valid Clock.Bounded at after
  unfold used stepsCap contractsCap at *
  omega

end ForwardVM
