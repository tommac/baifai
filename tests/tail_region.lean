/- Store and control projection. The meaning of instruction subcalls is
   parametric. The term selector may choose any successor or error. It cannot
   manufacture the output counters, even for a backwards jump or tail call. -/
namespace RegionsVM
open Invocation ChainReplay TailCost
set_option maxRecDepth 8192
set_option maxHeartbeats 3000000
set_option linter.unusedVariables false

abbrev Start := W × Args × Args × W
abbrev Insts := W → Store → Context → Node → Blocks → List Nat → W → Snapped → Measure → W →
    Failure ⊕ (Snapped × Store)
structure Frame where
  pc : W
  previous : W
  params : Args
  slots : Args
  measures : Nat
  start : W
abbrev Outcome := Failure ⊕ ((Bool × W × Args × Args × Nat) × Store)

structure Ops where
  hist : Histogram
  code : Blocks → W → List Nat
  get : List Nat → W → Nat
  dst : Nat → W
  mode : Nat → W
  name : W → W → String
  coord : String → W → W → String → String
  insts : Insts
  lookup : Nat → Nat → Unit ⊕ List Nat
  hasLoop : Blocks → W → Bool
  dominators : Blocks → Nat × List Nat
  site : Blocks → W → W × W
  log : Store → Context → Node → Snapped → String
  -- Loop assertions and branch selection overapproximate the concrete arms.
  guard : Store → Context → Node → Blocks → List Nat → Frame → Snapped → Failure ⊕ Nat
  jump : Store → Context → Node → Blocks → Frame → Snapped → Failure ⊕ (Bool × W × Args × Args × Nat × Nat)
  label : Node → Snapped → String
  primitives : Nested.Primitives
  operands : Operands.Ops
  callLog : Store → Context → Node → Args → W → String
  returnLog : Store → Config → Node → W → W → String

def Safe (p : Ops) := ∀ f s (c : Context) n bs ins count snap m start r, Valid c.cfg s →
  p.insts f s c n bs ins count snap m start = .inr r → Valid c.cfg r.2 ∧ Mono s r.2

-- PREFIX

theorem bodyBlocksExact (n : Node) : bodyBlocks n =
    match n.regions.body with | .inl _ => [] | .inr blocks => blocks := by rfl

def logged (msg : String) (s : Store) (c : Context) (n : Node) (a : Snapped) :=
  if c.cfg.trace then recordBlock msg s c.cfg n "body" a.pc a.params else s

def prefixModel (e : Sem) (p : Ops) (msg : String) (f : W) (s : Store) (c : Context)
    (n : Node) (bs : Blocks) (a : Snapped) (m : Measure) (site : W × W) : BodyReply :=
  let code := p.code bs a.pc
  match p.insts (f-1) (logged msg s c n a) c n bs code site.1 a m 0 with
  | .inl err => .inl err
  | .inr r =>
    let inst := p.get code site.1
    let loc := p.coord "body" a.pc (p.dst inst) (p.name 96 (p.mode inst))
    match tickImpl e p.hist r.2 c n loc with
    | .inl err => .inl err
    | .inr z => .inr (.inr (z,r.1,site.1,site.2,m))

theorem prefixExact : prefixImpl = prefixModel := by rfl

def Spent (cfg : Config) (s z : Store) := Valid cfg z ∧ Mono s z ∧ Advances s z

theorem prefixSpent {p : Ops} (safe : Safe p) (e msg f s c n bs a m site u)
    (before : Valid c.cfg s)
    (ok : prefixImpl e p msg f s c n bs a m site = .inr u) :
    ∃ v, u = Sum.inr v ∧ Spent c.cfg s v.1 := by
  have h : Stable s (logged msg s c n a) := by
    unfold logged
    split
    · exact blockStable _ _ _ _ _ _ _
    · exact ⟨rfl,rfl,rfl⟩
  rw [prefixExact] at ok
  unfold prefixModel at ok
  dsimp only at ok
  split at ok
  · contradiction
  · rename_i r hr
    obtain ⟨valid,mono⟩ := safe _ _ c _ _ _ _ _ _ _ r (h.valid before) hr
    split at ok
    · contradiction
    · rename_i z hz
      obtain ⟨after,forward,spent⟩ := tickProgress _ _ _ _ _ _ _ valid hz
      have pre := h.mono.trans mono
      cases ok
      exact ⟨_, rfl, after, pre.trans forward, pre.advances spent⟩

def prepare (p : Ops) := Operands.withReads p.primitives p.operands

def terminator (e : Sem) (p : Ops) (s : Store) (c : Context) (n : Node) (a : Snapped) : Tick :=
  if decide (budgetImpl c.cfg s > 1) then .inr (addImpl s 1)
  else tickImpl e p.hist s c n (p.label n a)

theorem terminatorSpent (e p s c n a z) (before : Valid c.cfg s)
    (ok : terminator e p s c n a = .inr z) : Spent c.cfg s z := by
  unfold terminator at ok
  split at ok
  · rename_i enough
    cases ok
    have room := Int64.lt_iff_toInt_lt.mp (of_decide_eq_true enough)
    obtain ⟨after,mono,exactCost⟩ := addSpent _ _ 1 before (Int.le_of_lt room)
    refine ⟨after,mono,?_⟩
    unfold used at exactCost
    unfold Advances
    have one : (1 : W).toInt = 1 := rfl
    omega
  · exact tickProgress _ _ _ _ _ _ _ before ok

def logBlock (p : Ops) (s : Store) (c : Context) (n : Node) (a : Snapped) (start : W) :=
  if c.cfg.trace && start == 0 then
    recordBlock (p.log s c n a) s c.cfg n a.region a.pc a.params else s

-- All 36 successful store lineages extracted from vm_eval_one_block have
-- one batch, zero to two reads, one charged terminator and zero to two reads.
-- Guard and jump return the edited arena only, never a replacement clock.
def block (e : Sem) (p : Ops) (f : W) (s : Store) (c : Context) (n : Node) (bs : Blocks)
    (dom : List Nat) (a : Snapped) (m : Measure) (q : Frame) : Outcome :=
  if f ≤ 16 then .inl (fail e s c n "E_RESOURCE" a.region) else
  let ins := p.code bs a.pc
  match p.insts (f-1) (logBlock p s c n a q.start) c n bs ins (size ins) a m q.start with
  | .inl err => .inl err
  | .inr pair =>
    match p.guard pair.2 c n bs dom q pair.1 with
    | .inl err => .inl err
    | .inr arena =>
      match terminator e p {pair.2 with arena} c n pair.1 with
      | .inl err => .inl err
      | .inr t =>
        match p.jump t c n bs q pair.1 with
        | .inl err => .inl err
        | .inr (stop,v,ps,slots,measures,last) =>
          .inr ((stop,v,ps,slots,measures),{t with arena := last})

theorem blockSpent {p : Ops} (safe : Safe p) (e f s c n bs dom a m q r)
    (before : Valid c.cfg s) (ok : block e p f s c n bs dom a m q = .inr r) : Spent c.cfg s r.2 := by
  have h : Stable s (logBlock p s c n a q.start) := by
    unfold logBlock
    split
    · exact blockStable _ _ _ _ _ _ _
    · exact ⟨rfl,rfl,rfl⟩
  unfold block at ok
  dsimp only at ok
  split at ok
  · contradiction
  split at ok
  · contradiction
  rename_i pair batchOk
  obtain ⟨valid,mono⟩ := safe _ _ _ _ _ _ _ _ _ _ pair (h.valid before) batchOk
  split at ok
  · contradiction
  split at ok
  · contradiction
  rename_i t termOk
  have charged := terminatorSpent e p _ c n pair.1 t (by exact valid) termOk
  obtain ⟨after,forward,adv⟩ := charged
  split at ok
  · contradiction
  cases ok
  have pre := h.mono.trans mono
  exact ⟨after,pre.trans forward,pre.advances adv⟩

structure Request where
  fuel : W
  c : Context
  node : Node
  blocks : Blocks
  dom : List Nat
  area : String
  args : Args
  result : W
  m : Measure
  tail : Bool

def ticks (c : Context) (s : Store) := Clock.remTicks c.cfg.cap s.steps s.contracts

def loop (e : Sem) (p : Ops) (r : Request) : Nat → Store → Frame → Option BodyReply
  | 0, _, _ => none
  | k+1, s, q =>
    let a : Snapped := ⟨r.area,r.args,r.result,q.params,q.slots,q.pc⟩
    let site := p.site r.blocks q.pc
    if r.tail && decide (site.2 > 0) then
      some (prefixImpl e p (p.log s r.c r.node a) (r.fuel-1) s r.c r.node r.blocks a r.m site)
    else
      match block e p (r.fuel-1) s r.c r.node r.blocks r.dom a r.m q with
      | .inl err => some (.inl err)
      | .inr (out,z) =>
        if out.1 then some (.inr (.inl (out.2.1,z)))
        else loop e p r k z ⟨out.2.1,q.pc,out.2.2.1,out.2.2.2.1,out.2.2.2.2,0⟩

def Accounted (cfg : Config) (s : Store) : BodyReply → Prop
  | .inl _ => True
  | .inr (.inl v) => Spent cfg s v.2
  | .inr (.inr u) => Spent cfg s u.1

theorem earlier {cfg : Config} {s t : Store} {a : BodyReply}
    (h : Mono s t) (ok : Accounted cfg t a) : Accounted cfg s a := by
  rcases a with err | (v | u)
  · trivial
  all_goals
    simp only [Accounted, Spent] at ok ⊢
    exact ⟨ok.1,h.trans ok.2.1,h.advances ok.2.2⟩

theorem loopSafe {p : Ops} (safe : Safe p) (e : Sem) (r : Request) (k : Nat) (s : Store)
    (q : Frame) (before : Valid r.c.cfg s) (room : (ticks r.c s).toInt ≤ k) :
    ∃ a, loop e p r k s q = some a ∧ Accounted r.c.cfg s a := by
  induction k generalizing s q with
  | zero =>
    have bound : 4 ≤ (ticks r.c s).toInt := (Clock.remBounds _ _ _ before).1
    omega
  | succ k ih =>
    rw [loop]
    dsimp only
    split
    · refine ⟨_,rfl,?_⟩
      cases eq : prefixImpl e p (p.log s r.c r.node ⟨r.area,r.args,r.result,q.params,q.slots,q.pc⟩) (r.fuel-1) s r.c r.node r.blocks ⟨r.area,r.args,r.result,q.params,q.slots,q.pc⟩ r.m (p.site r.blocks q.pc) with
      | inl err => trivial
      | inr u =>
        obtain ⟨v,rfl,cost⟩ := prefixSpent safe _ _ _ _ _ _ _ _ _ _ _ before eq
        exact cost
    · split
      · exact ⟨_,rfl,True.intro⟩
      · rename_i out z h
        obtain ⟨valid,forward,spent⟩ := blockSpent safe _ _ _ _ _ _ _ _ _ _ _ before h
        split
        · exact ⟨_,rfl,valid,forward,spent⟩
        · have lt : ticks r.c z < ticks r.c s :=
            Clock.strictDecrease _ _ _ _ _ before valid forward.1 forward.2 spent
          have smaller := Int64.lt_iff_toInt_lt.mp lt
          obtain ⟨reply,ran,bill⟩ := ih z ⟨out.2.1,q.pc,out.2.2.1,out.2.2.2.1,out.2.2.2.2,0⟩ valid (by omega)
          exact ⟨reply,ran,earlier forward bill⟩

def evaluate (e : Sem) (p : Ops) (r : Request) (s : Store) (a : Start) :=
  loop e p r (ticks r.c s).toInt.toNat s ⟨a.1,-1,a.2.1,a.2.2.1,0,a.2.2.2⟩

theorem noTimeout {p : Ops} (safe : Safe p) (e : Sem) (r : Request) (s : Store) (a : Start)
    (before : Valid r.c.cfg s) : ∃ v, evaluate e p r s a = some v ∧ Accounted r.c.cfg s v :=
  loopSafe safe e r _ _ _ before (Int.self_le_toNat _)

attribute [local irreducible] evaluate

def run (e : Sem) (p : Ops) (f : W) (s : Store) (c : Context) (n : Node) (bs : Blocks)
    (dom : List Nat) (area : String) (args : Args) (result : W) (m : Measure) (a : Start)
    (tail : Bool) : BodyReply :=
  (evaluate e p ⟨f,c,n,bs,dom,area,args,result,m,tail⟩ s a).getD (.inl ("E_INTERNAL",s))

theorem extracted {x : Option BodyReply} {cfg : Config} {s : Store}
    (h : ∃ v, x = some v ∧ Accounted cfg s v) :
    Accounted cfg s (x.getD (.inl ("E_INTERNAL",s))) := by
  obtain ⟨v,rfl,ok⟩ := h
  exact ok

theorem runSafe {p : Ops} (safe : Safe p) (e f s c n bs dom area args result m a tail)
    (before : Valid c.cfg s) : Accounted c.cfg s (run e p f s c n bs dom area args result m a tail) :=
  extracted (noTimeout safe e ⟨f,c,n,bs,dom,area,args,result,m,tail⟩ s a before)

attribute [local irreducible] run

-- REGION

theorem plainSafe {v : Done} {x : BodyReply} {cfg : Config} {s : Store}
    (h : Accounted cfg s x) (ok : plain x = .inr v) : Spent cfg s v.2 := by
  rcases x with err | (w | u)
  · contradiction
  · change Sum.inr w = (Sum.inr v : Reply) at ok
    cases ok
    exact h
  · contradiction

theorem regionSafe {p : Ops} (safe : Safe p) (e f s c n bs area args result m v)
    (before : Valid c.cfg s) (ok : region e p f s c n bs area args result m = .inr v) :
    Spent c.cfg s v.2 := by
  unfold region at ok
  dsimp only at ok
  split at ok
  · contradiction
  · exact plainSafe (runSafe safe e _ s c n bs _ area args result m emptyState false before) ok

def semantics (e : Sem) (p : Ops) : Sem :=
  { e with region := region e p, cert := p.primitives.cert,
           onReturn := fun s cfg n d v => recordReturn (p.returnLog s cfg n d v) s cfg n d v }

def dispatch (e : Sem) (p : Ops) : Dispatch := ⟨p.lookup,run e p⟩

def host (e : Sem) (p : Ops) (t : Runtime) : Runtime :=
  { t with budget := budgetImpl, add := addImpl, loop := run e p, plain := plain,
           blocks := bodyBlocks, lookup := p.lookup, instructions := p.code,
           destination := fun ins i => p.dst (p.get ins i), write := p.primitives.write,
           depth := fun c => size c.frames + c.omitted }

def ports (p : Ops) : Transfer.Ports :=
  ⟨fun s c n a d => recordCall (p.callLog s (Transfer.ctx c) n a d) s (Transfer.ctx c) n a d,
   p.get,Nested.callArgs (prepare p)⟩

variable {p : Ops}

theorem returnsSafe (safe : Safe p) (e t) : TailReturn.Safe (semantics e p) (host e p t) where
  budget := rfl
  add := rfl
  region := by
    intro f s c n bs name a result m v before ok
    have h := regionSafe safe e f s c n bs name a result m v before ok
    exact ⟨h.1,h.2.1⟩
  trace := fun s cfg n d v => returnStable (p.returnLog s cfg n d v) s cfg n d v
  loop := by
    intro f s c n bs cache name a result m start v before ok
    have h := plainSafe (runSafe safe e f s c n bs cache name a result m start false before) (v := v) ok
    exact ⟨h.1,h.2.1⟩

theorem entrySafe (safe : Safe p) (e f s c n a skip v)
    (before : Valid c.cfg s)
    (ok : enter (semantics e p) f s c n a skip = .inr v) : Valid c.cfg v.2 ∧ Mono s v.2 := by
  unfold enter at ok
  dsimp only at ok
  split at ok
  · cases ok; exact ⟨before,Mono.refl _⟩
  split at ok
  · cases ok; exact ⟨before,Mono.refl _⟩
  split at ok
  · contradiction
  rename_i r h
  have cost := regionSafe safe e (f-1) (setDepth s (s.depth+1)) c n _ "pre" a (-2) (.inl ()) r before h
  split at ok
  · cases ok; exact ⟨cost.1,cost.2.1⟩
  · contradiction

theorem rankSafe (safe : Safe p) (e f s c n a m v)
    (before : Valid c.cfg s)
    (ok : rank (semantics e p) f s c n a m = .inr v) : Valid c.cfg v.2 ∧ Mono s v.2 := by
  unfold rank at ok
  split at ok
  · cases ok; exact ⟨before,Mono.refl _⟩
  split at ok
  · contradiction
  rename_i r h
  have cost := regionSafe safe e (f-1) (setDepth s (s.depth+1)) c n _ "dec" a (-2) (.inl ()) r before h
  dsimp only at ok
  split at ok
  · cases ok; exact ⟨cost.1,cost.2.1⟩
  split at ok
  · contradiction
  split at ok
  · contradiction
  · cases ok; exact ⟨cost.1,cost.2.1⟩

theorem bodyCost (safe : Safe p) (e f s c n a m pre v)
    (before : Valid c.cfg s)
    (ok : bodyEntry (semantics e p) (dispatch e p) f s c n a m pre = .inr v) :
    Accounted c.cfg s (.inr v) := by
  obtain ⟨_,h,k,hpre,hdec,last⟩ := checkedEntry _ _ _ _ _ _ _ _ _ _ ok
  obtain ⟨hv,hs⟩ := entrySafe safe _ _ _ _ _ _ _ _ before hpre
  obtain ⟨kv,ks⟩ := rankSafe safe _ _ _ _ _ _ _ _ hv hdec
  apply earlier (hs.trans ks)
  unfold regionStart dispatch at last
  dsimp only at last
  split at last <;> rw [← last] <;> exact runSafe safe _ _ _ _ _ _ _ _ _ _ _ _ _ kv

theorem traceStable (p : Ops) (a : Entry) : Stable a.1 (Transfer.traceStart (ports p) a) := by
  unfold Transfer.traceStart
  dsimp only
  split
  · exact callStable _ _ (Transfer.ctx a.2.1) a.2.2.1 a.2.2.2.1 (depth a.2.1)
  · exact ⟨rfl,rfl,rfl⟩

theorem interface (safe : Safe p) (e) : Transfer.Interface (semantics e p) (dispatch e p) (ports p) where
  suspended := by
    intro f a pre u before ok
    have h := traceStable p a
    have cost := bodyCost safe e f _ (Transfer.ctx a.2.1) _ _ _ pre (.inr u) (h.valid before) ok
    have paid : Spent (config a.2.1) a.1 u.1 := earlier (a := .inr (.inr u)) (cfg := config a.2.1) h.mono cost
    exact ⟨paid.1,paid.2.1.1,paid.2.1.2,paid.2.2⟩
  prepared := by
    intro s c n i r m detail a ok
    refine ⟨Nested.callConfig ok,?_⟩
    rw [Nested.callStore ok]
    have keep := Operands.readsSafe p.primitives p.operands s r ((prepare p).operands i) c.2.2.2.1
    exact ⟨keep.1.symm,keep.2.1.symm⟩

def machine (e : Sem) (p : Ops) (t : Runtime) :=
  Transfer.vm (semantics e p) (dispatch e p) (host e p t) (ports p)

def Good (a : Calls) :=
  Transfer.Well a ∧ ∀ x ∈ a.2.1, x.ctx.cfg = config a.1.2.1

theorem nextSafe (safe : Safe p) (e t f s z b) (before : Good s)
    (ok : (machine e p t).turn f s b = .inr z) :
    Good z ∧ config z.1.2.1 = config s.1.2.1 ∧ Mono s.1.1 z.1.1 := by
  have iface := interface safe e
  change Transfer.turnImpl _ _ (host e p t) _ _ _ _ = _ at ok
  have after := (Transfer.transfer iface before.1 ok).1
  rw [Transfer.turnExact] at ok
  unfold Transfer.turn at ok
  dsimp only at ok
  split at ok
  · contradiction
  split at ok
  · contradiction
  rename_i u suspend
  obtain ⟨_,steps,contracts,_⟩ := iface.suspended _ s.1 _ _ before.1 suspend
  unfold Transfer.suspend at ok
  dsimp only at ok
  split at ok
  · contradiction
  rename_i a prepared
  obtain ⟨cfg,sameS,sameC⟩ := iface.prepared _ _ _ _ _ _ _ _ prepared
  have forward : Mono s.1.1 a.1 := by
    unfold Mono
    rw [sameS,sameC]
    exact ⟨steps,contracts⟩
  split at ok <;> cases ok <;> refine ⟨⟨after,?_⟩,cfg,forward⟩
  · intro x mem
    simp only [List.mem_append,List.mem_singleton] at mem
    rw [cfg]
    rcases mem with old | rfl
    · exact before.2 x old
    · rfl
  · rw [cfg]; exact before.2

theorem lastSafe (safe : Safe p) (e t f s b v) (before : Transfer.Well s)
    (ok : (machine e p t).turn f s b = .inl (.inr v)) :
    Valid (config s.1.2.1) v.2 ∧ Mono s.1.1 v.2 := by
  change Transfer.turnImpl _ _ (host e p t) _ _ _ _ = _ at ok
  rw [Transfer.turnExact] at ok
  unfold Transfer.turn at ok
  dsimp only at ok
  split at ok
  · cases ok
  split at ok
  · rename_i pair returned
    have h := traceStable p s.1
    have cost : Spent (config s.1.2.1) (Transfer.traceStart (ports p) s.1) pair.2 :=
      bodyCost safe e _ _ (Transfer.ctx s.1.2.1) _ _ _ _ (.inl pair) (h.valid before) returned
    obtain ⟨valid,mono⟩ := TailReturn.finishSafe (returnsSafe safe e t) _ (Transfer.ctx s.1.2.1) _ _ pair v cost.1 (Sum.inl.inj ok)
    exact ⟨valid,h.mono.trans (cost.2.1.trans mono)⟩
  · unfold Transfer.suspend at ok
    dsimp only at ok
    split at ok
    · cases ok
    split at ok <;> contradiction

theorem pathSafe (safe : Safe p) (e t f b k s z v) (before : Good s)
    (path : Path (machine e p t) f b k s z (.inr v)) :
    Good z ∧ config z.1.2.1 = config s.1.2.1 ∧ Valid (config z.1.2.1) v.2 ∧ Mono s.1.1 v.2 := by
  generalize eq : (Sum.inr v : Reply) = r at path
  induction path with
  | last h =>
    rw [← eq] at h
    exact ⟨before,rfl,lastSafe safe _ _ _ _ _ _ before.1 h⟩
  | more h _ _ _ ih =>
    obtain ⟨good,cfg,mono⟩ := nextSafe safe _ _ _ _ _ _ before h
    obtain ⟨valid,last,bound,run⟩ := ih good eq
    exact ⟨valid,last.trans cfg,bound,mono.trans run⟩

-- Use an arbitrary surplus of proof fuel without changing an observed result.
theorem surplus (g t ret f a s z b k r) (path : Path g f b k s z r)
    (l : Nat) (room : k ≤ l) : chain g t ret f a b l s = chain g t ret f a b k s := by
  induction path generalizing l with
  | last h =>
    cases l with
    | zero => omega
    | succ l => simp [chain,h]
  | more h lo dec _ ih =>
    cases l with
    | zero => omega
    | succ l => simp only [chain,h,lo,dec,and_self,ite_true]; exact ih l (by omega)

def chainRun (e : Sem) (p : Ops) (t : Runtime) (missing : Done → Reply)
    (f : W) (a : Calls) (b : Bool) (k : Nat) :=
  chain (machine e p t) (host e p t) (returns (semantics e p) (host e p t) missing)
    f a b k a

-- Keep the bound symbolic during kernel reduction. noTimeout and allReturns
-- prove that neither default can be reached on the admitted input.
attribute [local irreducible] chainRun

def runner (e : Sem) (p : Ops) (t : Runtime) (missing : Done → Reply) : Runner :=
  fun f a b => (chainRun e p t missing f a b 1800000000000000005).getD (.inr ())

theorem complete (safe : Safe p) (e t missing f a b) (before : Transfer.Well a) (empty : a.2.1 = []) :
    ∃ z r, (∃ k, Path (machine e p t) f b k a z r) ∧
      chainRun e p t missing f a b 1800000000000000005 =
      some (selectRetry a z (z.2.1.reverse.foldl
        (resumeOne (resumed (semantics e p) (host e p t)) (f-1-1))
        (charge (host e p t) (config z.1.2.1) z.2.2 r))) := by
  obtain ⟨k,z,r,bound,path,h⟩ := Transfer.allReturns (interface safe e) (host e p t) missing f b a before empty
  refine ⟨z,r,⟨k,path⟩,?_⟩
  unfold chainRun
  exact (surplus _ _ _ _ _ _ _ _ _ _ path _ bound).trans h

theorem runnerSafe (safe : Safe p) (e t missing) : Nested.RunnerSafe (runner e p t missing) := by
  intro f a b z empty valid ok
  obtain ⟨last,r,⟨k,path⟩,ran⟩ := complete safe e t missing f a b valid empty
  unfold runner at ok
  rw [ran] at ok
  have good : Good a := ⟨valid,by simp [empty]⟩
  have endGood : Good last := by
    clear ran ok empty valid
    induction path with
    | last => exact good
    | more h _ _ _ ih =>
      exact ih (nextSafe safe _ _ _ _ _ _ good h).1
  obtain ⟨v,rfl,finish⟩ := TailReturn.completeSafe (returnsSafe safe e t) a last (f-1-1) r z endGood.2 ok
  obtain ⟨_,cfg,bound,mono⟩ := pathSafe safe _ _ _ _ _ _ _ _ good path
  obtain ⟨after,paid⟩ := finish bound
  rw [cfg] at after
  exact ⟨after,mono.trans paid⟩

-- Each ordinary nested call invokes the preceding interpretation. A depth
-- parameter bounds only the unfolding of ordinary calls. Each layer still
-- runs the entire tail chain, including every resume and diagnostic retry.
structure Parameters where
  sem : Sem
  ops : Ops
  raw : Runtime
  batch : BatchOps
  choices : Ordinary.Choices
  site : TailSite.Ops
  missing : Done → Reply

def link (a : Parameters) (child : Runner) : Ops :=
  let h := prepare a.ops
  let b := Nested.batchOps h child (Ordinary.execute h a.choices) a.sem a.ops.hist
    {a.batch with get := a.ops.get}
  let site := {a.site with code := a.ops.code, get := a.ops.get, dst := h.dst, op := h.op, args := h.operands}
  {a.ops with insts := batch b, site := TailSite.site site, dst := h.dst, mode := h.mode,
              name := h.name, coord := h.coord}

theorem linked (a : Parameters) {child : Runner} (ok : Nested.RunnerSafe child) : Safe (link a child) := by
  have checks := Nested.batchLinked (Operands.readsSafe a.ops.primitives a.ops.operands)
    ok (Ordinary.otherSafe (prepare a.ops) a.choices) a.sem a.ops.hist {a.batch with get := a.ops.get}
  exact batchSafe _ checks

def engineAt (a : Parameters) : Nat → Runner
  | 0 => fun _ s _ => .inl (.inl ("E_RESOURCE",s.1.1))
  | d+1 => runner a.sem (link a (engineAt a d)) a.raw a.missing

theorem everyDepth (a : Parameters) (d : Nat) : Nested.RunnerSafe (engineAt a d) := by
  induction d with
  | zero =>
    intro f s b z _ _ ok
    cases ok
  | succ d ih =>
    rw [engineAt]
    exact runnerSafe (linked a ih) _ _ _

theorem invocation (a : Parameters) (d : Nat) : Nested.InvocationSafe (engineAt a d) :=
  Nested.invocationSafe (everyDepth a d)

-- No caller-supplied monotonicity, variant decrease or successful path.
theorem allTransfers (a : Parameters) (d : Nat) (f : W) (s z : Calls) (b : Bool)
    (valid : Transfer.Well s)
    (next : (machine a.sem (link a (engineAt a d)) a.raw).turn f s b = .inr z) :
    Transfer.Well z ∧ z.2.1.length ≤ s.2.1.length + 1 ∧
    0 ≤ ticks (Transfer.ctx z.1.2.1) z.1.1 ∧
    ticks (Transfer.ctx z.1.2.1) z.1.1 < ticks (Transfer.ctx s.1.2.1) s.1.1 :=
  Transfer.transfer (interface (linked a (everyDepth a d)) a.sem)
    (t := host a.sem (link a (engineAt a d)) a.raw) valid next

end RegionsVM
