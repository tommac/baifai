/- Ordinary nested calls in the pinned interpreter. The snapshot retains
   every register, the subject of the postcheck and the caller identity.
   Instructions, node keys, frames and native maps carry opaque identities.
   Diagnostic prose and details are erased. -/
namespace Nested
open Invocation ChainReplay
set_option maxRecDepth 8192
set_option maxHeartbeats 2000000
set_option linter.unusedVariables false

abbrev Sample := String ⊕ W
abbrev Choice := Unit ⊕ Sample
abbrev Mocks := W × W × Nat
abbrev Bytes := List UInt8
abbrev Opd := W × W
abbrev CallResult := Failure ⊕ Entry
abbrev OneResult := Failure ⊕ (Snapped × Store)
abbrev Tick := Store → Ctx → Node → String → Snapped → Failure ⊕ Store
abbrev Exec := W → Store → Ctx → Node → Blocks → Nat → Snapped → Measure → Reply

def context (c : Ctx) : Context :=
  ⟨c.1, config c, c.2.2.2.2.2.1, c.2.2.2.2.1, c.2.2.1, c.2.2.2.1, hidden c, verbose c⟩

structure Primitives where
  dst : Nat → W
  op : Nat → W
  mode : Nat → W
  operands : Nat → List Opd
  read : Store → Snapped → List Opd → W → Nat → Store × Args
  name : W → W → String
  coord : String → W → W → String → String
  onFailure : Store → Ctx → Node → String → String → Store
  callee : Nat → Node → Nat
  resolve : Nat → Nat → Node
  group : Node → List Nat
  contains : List Nat → W → Nat → Bool
  cert : Nat → Nat → W
  frame : Nat → Args → String → W → W → Nat
  write : Args → W → W → Args
  item : Nat → Nat → Nat
  opName : W → String
  typeID : Nat → Nat → W
  clocks : Nat → Unit ⊕ Args
  randoms : Nat → Unit ⊕ Args
  files : Nat → Nat
  endpoints : Nat → Nat
  count : Nat → W
  lookup : Nat → String → Unit ⊕ Bytes
  seen : Nat → Nat → String → Unit ⊕ Bytes
  change : Nat → Nat → W → String → String → Bytes → Bool → String ⊕ (Nat × Bool)
  display : Nat → W → String
  truth : Nat → W → Bool
  bytes : Nat → W → Bytes
  string : Nat → W → String
  boolHandle : Bool → W
  allocInt : Nat → W → Nat → Nat × W
  allocStr : Nat → String → Nat → Nat × W
  allocBytes : Nat → Bytes → Nat → Nat × W
  allocSum : Nat → W → W → W → Nat × W
  newType : Nat → W → Args → Nat × W
  reg : Snapped → Opd → W

def push {α} (xs : List α) (x : α) := xs ++ [x]

def failure (h : Primitives) (s : Store) (c : Ctx) (n : Node) (code coord : String) : Failure :=
  (code, h.onFailure s c n code coord)

def getOpd (xs : List Opd) (i : W) : Opd :=
  if i < 0 then (0,0) else xs[i.toInt.toNat]?.getD (0,0)

def readAt (xs : Args) (i : W) : Unit ⊕ W :=
  if i < 0 then .inl () else
    match xs[i.toInt.toNat]? with
    | none => .inl ()
    | some w => .inr w

def rebuild (arena x y : Nat) (steps contracts depth : W) (output : String)
    (mocks : Mocks) (_ : Nat) (trace : List String × Nat × W × Bool) : Store :=
  {arena,steps,contracts,depth,output,mocks,trace,rest := x}

def cat3 (a b c : String) := a ++ (b ++ c)

-- Slot constructors and type interning are opaque on the projected pool.
-- The inspected equations force every other field to be copied through.
def allocated (s : Store) (v : Nat × W) := ({s with arena := v.1},v.2)
def makeInt (h : Primitives) (s : Store) (w : W) (types : Nat) :=
  allocated s (h.allocInt s.arena w types)
def makeBytes (h : Primitives) (s : Store) (v : Bytes) (types : Nat) :=
  allocated s (h.allocBytes s.arena v types)
def makeStr (h : Primitives) (s : Store) (v : String) (types : Nat) :=
  allocated s (h.allocStr s.arena v types)
def makeSum (h : Primitives) (s : Store) (tag ty w : W) :=
  allocated s (h.allocSum s.arena tag ty w)
def intern (h : Primitives) (s : Store) (ty : W) (args : Args) :=
  let v := h.newType s.rest ty args
  ({s with rest := v.1},v.2)
def readOperand (h : Primitives) (s : Store) (r : Snapped) (op : Opd) (ty : Nat) :=
  allocated s (if op.1 == 2 then h.allocInt s.arena op.2 ty else (s.arena,h.reg r op))

def wordAt (xs : Args) (i : W) := if i < 0 then 0 else xs[i.toInt.toNat]?.getD 0
def isSmall (w : W) := ((w <<< 1) >>> 1) == w
def small (w : W) := (w <<< 1) ||| 1
def booleanHandle (b : Bool) : W := if b then 4 else 2

-- EQUATIONS

def operands (h : Primitives) (s : Store) (c : Ctx) (i : Nat) (r : Snapped) :=
  h.read s r (h.operands i) (size (h.operands i)) c.2.2.2.1

def sameGroup (h : Primitives) (n : Node) (i : Nat) : Bool :=
  if h.mode i != 0 then true else
    let key := h.callee i n
    (key == n.key) || h.contains (h.group n) (size (h.group n)) key

def child (h : Primitives) (c : Ctx) (n : Node) (i : Nat) (r : Snapped) (detail : Bool) : Ctx :=
  let stack := c.2.2.2.2.2.1
  let frame := h.frame n.key r.args r.region r.pc (h.dst i)
  (c.1,config c,c.2.2.1,c.2.2.2.1,c.2.2.2.2.1,if detail then push stack frame else stack,
   if detail then hidden c else hidden c + 1,verbose c)

def prepared (h : Primitives) (s : Store) (c : Ctx) (n : Node) (i : Nat) (r : Snapped)
    (m : Measure) (detail : Bool) : Entry :=
  let v := operands h s c i r
  let target := if h.mode i == 1 then n else h.resolve c.1 (h.callee i n)
  (v.1,child h c n i r detail,target,v.2,if sameGroup h n i then m else .inl (),h.cert c.1 n.key == 1)

def callModel (h : Primitives) (s : Store) (c : Ctx) (n : Node) (i : Nat) (r : Snapped)
    (m : Measure) (detail : Bool) : CallResult :=
  if decide (depth c + 1 ≥ (config c).limit) then
    .inl (failure h (operands h s c i r).1 c n "E_RESOURCE"
      (h.coord r.region r.pc (h.dst i) (h.name 96 (h.mode i))))
  else .inr (prepared h s c n i r m detail)

theorem argsExact : callArgs = callModel := by rfl

variable {h : Primitives} {s : Store} {c : Ctx} {n : Node} {i : Nat} {r : Snapped}
         {m : Measure} {detail : Bool} {e : Entry}

theorem accepted (ok : callArgs h s c n i r m detail = .inr e) :
    e = prepared h s c n i r m detail ∧ depth c + 1 < (config c).limit := by
  rw [argsExact] at ok
  unfold callModel at ok
  split at ok
  · contradiction
  · exact ⟨(Sum.inr.inj ok).symm, Int64.not_le.mp (of_decide_eq_false (Bool.eq_false_iff.mpr ‹¬ decide _ = true›))⟩

theorem callConfig (ok : callArgs h s c n i r m detail = .inr e) :
    config e.2.1 = config c := by rw [(accepted ok).1]; rfl

theorem callStore (ok : callArgs h s c n i r m detail = .inr e) :
    e.1 = (h.read s r (h.operands i) (size (h.operands i)) c.2.2.2.1).1 := by
  rw [(accepted ok).1]
  rfl

theorem callMeasure (ok : callArgs h s c n i r m detail = .inr e) :
    e.2.2.2.2.1 = if sameGroup h n i then m else .inl () := by rw [(accepted ok).1]; rfl

theorem depthRefusal (denied : depth c + 1 ≥ (config c).limit) :
    callArgs h s c n i r m detail = .inl (failure h (operands h s c i r).1 c n
      "E_RESOURCE" (h.coord r.region r.pc (h.dst i) (h.name 96 (h.mode i)))) := by
  simp [argsExact,callModel,denied]

theorem frameDepth (ok : callArgs h s c n i r m detail = .inr e) :
    depth e.2.1 = depth c + 1 ∧ depth e.2.1 < (config e.2.1).limit := by
  have growth : depth e.2.1 = depth c + 1 := by
    rw [(accepted ok).1]
    cases detail <;> simp [prepared,child,depth,push,hidden,size,Int64.add_assoc,Int64.ofInt_add]
    rw [Int64.add_comm 1]
  exact ⟨growth, by rw [growth,callConfig ok]; exact (accepted ok).2⟩

def location (h : Primitives) (i : Nat) (r : Snapped) :=
  h.coord r.region r.pc (h.dst i) (h.name (h.op i) (h.mode i))

def applyReply (h : Primitives) (i : Nat) (r : Snapped) : Reply → OneResult
  | .inl err => .inl err
  | .inr v => .inr ({r with slots := h.write r.slots (h.dst i) v.1},v.2)

def evalModel (h : Primitives) (tick : Tick) (exec : Exec) (f : W) (s : Store) (c : Ctx)
    (n : Node) (b : Blocks) (i : Nat) (r : Snapped) (m : Measure) : OneResult :=
  let loc := location h i r
  match tick s c n loc r with
  | .inl err => .inl err
  | .inr z =>
    if decide (f ≤ 16) then .inl (failure h z c n "E_RESOURCE" loc)
    else applyReply h i r (exec (f-1) z c n b i r m)

theorem evalExact : evalOne = evalModel := by rfl

variable {tick : Tick} {exec : Exec} {f : W} {b : Blocks}

theorem tickRefusal {err : Failure} (stop : tick s c n (location h i r) r = .inl err) :
    evalOne h tick exec f s c n b i r m = .inl err := by simp [evalExact,evalModel,stop]

theorem fuelRefusal {z : Store} (ok : tick s c n (location h i r) r = .inr z) (empty : f ≤ 16) :
    evalOne h tick exec f s c n b i r m = .inl (failure h z c n "E_RESOURCE" (location h i r)) := by
  simp [evalExact,evalModel,ok,empty]

-- Only the nine indicated opcode paths are specialized. Every earlier
-- opcode comparison in the dispatch chain is checked before projection.
def guard (h : Primitives) (opcode : W) (f : W) (s : Store) (c : Ctx) (n : Node) (i : Nat)
    (r : Snapped) (body : Reply) : Reply :=
  if decide (f ≤ 16) then .inl (failure h s c n "E_RESOURCE"
    (h.coord r.region r.pc (h.dst i) (h.name opcode (h.mode i)))) else body

def denied (h : Primitives) (s : Store) (c : Ctx) (n : Node) (i : Nat)
    (r : Snapped) (kind : String) : Reply :=
  .inl (failure h s c n "E_CAPABILITY" (h.coord r.region r.pc (h.dst i) kind))

def read (h : Primitives) (s : Store) (c : Ctx) (i : Nat) (r : Snapped) (k : W) :=
  readOperand h s r (getOpd (h.operands i) k) c.2.2.2.1

def reply (out : Store × W) : Reply := .inr (out.2, out.1)

def call (h : Primitives) (runner : Runner) : Exec := fun f s c n _ i r m =>
  guard h 96 f s c n i r <|
    match callArgs h s c n i r m true with
    | .inl err => .inl err
    | .inr e => invokeImpl232 runner (f-1) e.1 e.2.1 e.2.2.1 e.2.2.2.1 e.2.2.2.2.1 e.2.2.2.2.2

theorem callExact : op96 = call := by rfl

theorem outputExact (s : Store) (str : String) :
    appendImpl s str = {s with output := s.output ++ (str ++ "\n")} := by rfl

def emit (h : Primitives) : Exec := fun f s c n _ i r _ =>
  guard h 112 f s c n i r <|
    if (config c).emit == false then denied h s c n i r "emit" else
    let a := read h s c i r 0
    .inr (0,appendImpl a.1 (h.display a.1.arena a.2))

theorem emitExact (h : Primitives) (runner : Runner) : op112 h runner = emit h := by rfl

def advance (m : Mocks) (kind : String) : Mocks :=
  if kind == "clock" then (m.1+1,m.2.1,m.2.2) else (m.1,m.2.1+1,m.2.2)

def sample (s : Store) (a : Unit ⊕ Args) (kind : String) : Choice × Store :=
  match a with
  | .inl _ => (.inl (),s)
  | .inr xs =>
    let cursor := if kind == "clock" then s.mocks.1 else s.mocks.2.1
    let v : Sample := match readAt xs cursor with
      | .inl _ => .inl ""
      | .inr w => .inr w
    (.inr v,{s with mocks := advance s.mocks kind})

theorem sampleExact : nextImpl = sample := by
  funext s a kind
  cases a <;> cases h : kind == "clock" <;> simp [nextImpl,sample,advance,h,rebuild]

def consume (h : Primitives) (opcode : W) (src : Nat → Unit ⊕ Args) (kind loc : String) : Exec :=
  fun f s c n _ i r _ =>
  guard h opcode f s c n i r <|
    let out := nextImpl s (src c.2.2.1) kind
    let val : Sample := match out.1 with | .inl _ => .inl "" | .inr v => v
    match val with
    | .inl _ => denied h out.2 c n i r loc
    | .inr w => reply (makeInt h out.2 w c.2.2.2.1)

theorem clockExact (h : Primitives) (runner : Runner) : op113 h runner =
    consume h 113 h.clocks "clock" "clock_now" := by rfl

theorem randomExact (h : Primitives) (runner : Runner) : op114 h runner =
    consume h 114 h.randoms "rand" "rand_i64" := by rfl

def fetch (h : Primitives) (opcode : W) (ty : Nat) (src : Nat → Nat) (loc : String)
    (lookup : Nat → Nat → String → Unit ⊕ Bytes)
    (absent : Store → String → Nat → Store × W) : Exec :=
  fun f s c n _ i r _ =>
  guard h opcode f s c n i r <|
    let a := read h s c i r 0
    let key := h.string a.1.arena a.2
    let repo := src c.2.2.1
    let types := c.2.2.2.1
    let t := h.typeID ty types
    if decide (h.count repo > 0) then
      match lookup a.1.mocks.2.2 repo key with
      | .inl _ =>
        let miss := absent a.1 key types
        reply (makeSum h miss.1 0 t miss.2)
      | .inr data =>
        let value := makeBytes h a.1 data types
        reply (makeSum h value.1 1 t value.2)
    else denied h a.1 c n i r loc

theorem fileExact (h : Primitives) (runner : Runner) : op115 h runner =
    fetch h 115 6 h.files "fs_read" h.seen (fun z _ _ => (z,0)) := by rfl

theorem netExact (h : Primitives) (runner : Runner) : op116 h runner =
    fetch h 116 8 h.endpoints "net_call" (fun _ => h.lookup)
      (fun z key types => makeStr h z (cat3 "unmocked endpoint '" key "'") types) := by rfl

def modifyFiles (h : Primitives) (opcode : W) : Exec := fun f s c n _ i r _ =>
  guard h opcode f s c n i r <|
    let a := read h s c i r 0
    let b := read h a.1 c i r 1
    let d := read h b.1 c i r 2
    let z := d.1
    let repo := h.files c.2.2.1
    if decide (h.count repo > 0) then
      let t := c.2.2.2.1
      let next := intern h z 17 [h.typeID 4 t,h.typeID 1 t]
      let path := h.string z.arena a.2
      let second := if opcode == 118 then h.string z.arena b.2 else ""
      let binary := if opcode == 117 then h.bytes z.arena b.2 else []
      let replace := if opcode == 117 then h.truth z.arena d.2 else false
      match h.change z.mocks.2.2 repo opcode path second binary replace with
      | .inl msg =>
        let err := makeStr h next.1 msg t
        reply (makeSum h err.1 0 next.2 err.2)
      | .inr v =>
        let updated := {next.1 with mocks := (z.mocks.1,z.mocks.2.1,v.1)}
        reply (makeSum h updated 1 next.2 (h.boolHandle v.2))
    else denied h z c n i r (h.opName opcode)

theorem writeExact (h : Primitives) (runner : Runner) : op117 h runner = modifyFiles h 117 := by rfl
theorem renameExact (h : Primitives) (runner : Runner) : op118 h runner = modifyFiles h 118 := by rfl
theorem removeExact (h : Primitives) (runner : Runner) : op119 h runner = modifyFiles h 119 := by rfl



-- Check consumption through the observable results, including exhaustion,
-- without assuming a cursor fits in a signed word after increment.
theorem absentMock (s : Store) (kind : String) :
    nextImpl s (.inl ()) kind = (.inl (),s) := by rfl

theorem consumeMock (s : Store) (kind : String) (xs : Args) (w : W)
    (ok : readAt xs (if kind == "clock" then s.mocks.1 else s.mocks.2.1) = .inr w) :
    nextImpl s (.inr xs) kind = (.inr (.inr w),{s with mocks := advance s.mocks kind}) := by
  simp only [sampleExact,sample,ok]

theorem exhaustedMock (s : Store) (kind : String) (xs : Args)
    (empty : readAt xs (if kind == "clock" then s.mocks.1 else s.mocks.2.1) = .inl ()) :
    nextImpl s (.inr xs) kind = (.inr (.inl ""),{s with mocks := advance s.mocks kind}) := by
  simp only [sampleExact,sample,empty]

theorem noOutput (runner : Runner) (refused : (config c).emit = false) (room : 16 < f) :
    op112 h runner f s c n b i r m = denied h s c n i r "emit" := by
  simp [emitExact,emit,guard,refused,Int64.not_le.mpr room]

theorem hasOutput (runner : Runner) (ok : (config c).emit = true) (room : 16 < f) :
    op112 h runner f s c n b i r m =
      let a := read h s c i r 0
      .inr (0,{a.1 with output := s.output ++ (h.display a.1.arena a.2 ++ "\n")}) := by
  simp only [emitExact,emit,guard,ok,Int64.not_le.mpr room,decide_false,Bool.false_eq_true,ite_false]
  rfl

theorem noFileChange (opcode : W) (refused : ¬ h.count (h.files c.2.2.1) > 0)
    (room : 16 < f) : modifyFiles h opcode f s c n b i r m =
      let a := read h s c i r 0
      let v := read h a.1 c i r 1
      let z := read h v.1 c i r 2
      denied h z.1 c n i r (h.opName opcode) := by
  simp [modifyFiles,guard,Int64.not_le.mpr room,refused]

open TailCost (Valid Mono Advances Stable)

def Preserves (exec : Exec) : Prop := ∀ f s c n bs i a m z,
  exec f s c n bs i a m = .inr z → Stable s z.2

theorem emitStable (h : Primitives) : Preserves (emit h) := by
  intro f s c n bs i a m z ok
  unfold emit guard at ok
  split at ok
  · contradiction
  · split at ok
    · contradiction
    · rw [← Sum.inr.inj ok]
      exact ⟨rfl,rfl,rfl⟩

theorem mockStable (h opcode src kind loc) : Preserves (consume h opcode src kind loc) := by
  intro f s c n bs i a m z ok
  unfold consume guard at ok
  split at ok
  · contradiction
  · dsimp only at ok
    split at ok
    · contradiction
    · unfold reply at ok
      rw [← Sum.inr.inj ok,sampleExact]
      cases src c.2.2.1 <;> exact ⟨rfl,rfl,rfl⟩

theorem fetchStable (h : Primitives) (op ty src loc lookup absent)
    (holds : ∀ s path types, Stable s (absent s path types).1) :
    Preserves (fetch h op ty src loc lookup absent) := by
  intro f s c n bs i a m z ok
  unfold fetch guard at ok
  split at ok
  · contradiction
  · dsimp only at ok
    split at ok
    · split at ok
      · dsimp only [reply] at ok
        rw [← Sum.inr.inj ok]
        exact holds (read h s c i a 0).1 _ _
      · dsimp only [reply] at ok
        rw [← Sum.inr.inj ok]
        exact ⟨rfl,rfl,rfl⟩
    · contradiction

theorem modifyStable (h opcode) : Preserves (modifyFiles h opcode) := by
  intro f s c n bs i a m z ok
  unfold modifyFiles guard at ok
  split at ok
  · contradiction
  · dsimp only at ok
    split at ok
    · split at ok <;> dsimp only [reply] at ok <;> rw [← Sum.inr.inj ok] <;> exact ⟨rfl,rfl,rfl⟩
    · contradiction

def Safe (exec : Exec) : Prop := ∀ f s c n bs i a m z, Valid (config c) s →
  exec f s c n bs i a m = .inr z → Valid (config c) z.2 ∧ Mono s z.2

theorem Preserves.safe {run : Exec} (kept : Preserves run) : Safe run := by
  intro f s c n bs i a m z valid ok
  have h := kept f s c n bs i a m z ok
  exact ⟨h.valid valid,h.mono⟩

def ReadSafe (h : Primitives) : Prop :=
  ∀ s r ops ty, Stable s (h.read s r ops (size ops) ty).1

def InvocationSafe (runner : Runner) : Prop := ∀ f s c n args prev skip z, Valid (config c) s →
  invokeImpl232 runner f s c n args prev skip = .inr z → Valid (config c) z.2 ∧ Mono s z.2

theorem callSafe {runner : Runner} (reads : ReadSafe h) (nested : InvocationSafe runner) :
    Safe (op96 h runner) := by
  intro f s c n bs i a m z valid ok
  rw [callExact] at ok
  unfold call guard at ok
  split at ok
  · contradiction
  · split at ok
    · contradiction
    · rename_i e args
      have kept : Stable s e.1 := by rw [callStore args]; exact reads _ _ _ _
      have v := kept.valid valid
      rw [← callConfig args] at v
      obtain ⟨bounded,mono⟩ := nested _ _ _ _ _ _ _ _ v ok
      rw [callConfig args] at bounded
      exact ⟨bounded,kept.mono.trans mono⟩


-- Successful chains preserve the counters even when diagnostic mode
-- restarts execution. The retry must be related to the original store.
def RunnerSafe (runner : Runner) : Prop := ∀ f (initial : Calls) detail z,
  initial.2.1 = [] →
  Valid (config initial.1.2.1) initial.1.1 →
  runner f initial detail = .inl (.inr z) →
  Valid (config initial.1.2.1) z.2 ∧ Mono initial.1.1 z.2

theorem invocationSafe {runner : Runner} (runs : RunnerSafe runner) : InvocationSafe runner := by
  intro f s c n args prev skip z valid ok
  by_cases denied : f ≤ 16 ∨ depth c ≥ (config c).limit
  · rw [depthGuard _ _ _ _ _ _ _ _ denied] at ok
    contradiction
  have room : 16 < f := Int64.not_le.mp (fun x => denied (.inl x))
  have allow : depth c < (config c).limit := Int64.not_le.mp (fun x => denied (.inr x))
  rw [invokeExact _ _ _ _ _ _ _ _ room allow] at ok
  split at ok
  · rename_i v first
    rw [ok] at first
    exact runs _ (ChainReplay.start s c n args prev skip) _ z rfl valid first
  · unfold reportImpl at ok
    split at ok
    · rename_i v retry
      rw [ok] at retry
      exact runs _ (detailed (ChainReplay.start s c n args prev skip)) true z rfl valid retry
    · contradiction

def run (h : Primitives) (runner : Runner) (other : Exec) : Exec := fun f s c n bs i a m =>
  let code := h.op i
  if code == 96 then op96 h runner f s c n bs i a m else
  if code == 112 then op112 h runner f s c n bs i a m else
  if code == 113 then op113 h runner f s c n bs i a m else
  if code == 114 then op114 h runner f s c n bs i a m else
  if code == 115 then op115 h runner f s c n bs i a m else
  if code == 116 then op116 h runner f s c n bs i a m else
  if code == 117 then op117 h runner f s c n bs i a m else
  if code == 118 then op118 h runner f s c n bs i a m else
  if code == 119 then op119 h runner f s c n bs i a m else
  other f s c n bs i a m

def OtherSafe (h : Primitives) (other : Exec) : Prop := ∀ f s c n bs i a m z,
  h.op i ∉ ([96,112,113,114,115,116,117,118,119] : List W) →
  Valid (config c) s → other f s c n bs i a m = .inr z → Valid (config c) z.2 ∧ Mono s z.2

theorem dispatchSafe {runner : Runner} {other : Exec} (reads : ReadSafe h)
    (runs : RunnerSafe runner) (outside : OtherSafe h other) : Safe (run h runner other) := by
  intro f s c n bs i a m z valid ok
  unfold run at ok
  dsimp only at ok
  split at ok
  · exact callSafe reads (invocationSafe runs) f s c n bs i a m z valid ok
  split at ok
  · rw [emitExact] at ok
    exact (emitStable h).safe f s c n bs i a m z valid ok
  split at ok
  · rw [clockExact] at ok
    exact (mockStable _ _ _ _ _).safe f s c n bs i a m z valid ok
  split at ok
  · rw [randomExact] at ok
    exact (mockStable _ _ _ _ _).safe f s c n bs i a m z valid ok
  split at ok
  · rw [fileExact] at ok
    exact (fetchStable h _ _ _ _ _ (fun v _ _ => (v,0)) (fun _ _ _ => ⟨rfl,rfl,rfl⟩)).safe
      f s c n bs i a m z valid ok
  split at ok
  · rw [netExact] at ok
    exact (fetchStable h _ _ _ _ _ (fun v key types => makeStr h v (cat3 "unmocked endpoint '" key "'") types)
      (fun _ _ _ => ⟨rfl,rfl,rfl⟩)).safe f s c n bs i a m z valid ok
  split at ok
  · rw [writeExact] at ok
    exact (modifyStable _ _).safe f s c n bs i a m z valid ok
  split at ok
  · rw [renameExact] at ok
    exact (modifyStable _ _).safe f s c n bs i a m z valid ok
  split at ok
  · rw [removeExact] at ok
    exact (modifyStable _ _).safe f s c n bs i a m z valid ok
  rename_i n96 n112 n113 n114 n115 n116 n117 n118 n119
  simp only [beq_iff_eq] at n96 n112 n113 n114 n115 n116 n117 n118 n119
  exact outside f s c n bs i a m z (by simp [n96,n112,n113,n114,n115,n116,n117,n118,n119]) valid ok

def counted (sem : Sem) (hist : TailCost.Histogram) : Tick :=
  fun s c n loc _ => TailCost.tickImpl sem hist s (context c) n loc

theorem evalProgress (sem : Sem) (hist : TailCost.Histogram)
    (safe : Safe exec) (before : Valid (config c) s) {z : Snapped × Store}
    (ok : evalOne h (counted sem hist) exec f s c n b i r m = .inr z) :
    Valid (config c) z.2 ∧ Mono s z.2 ∧ Advances s z.2 := by
  rw [evalExact] at ok
  unfold evalModel at ok
  dsimp only at ok
  split at ok
  · contradiction
  · rename_i q seen
    obtain ⟨v,k,d⟩ := TailCost.tickProgress sem hist s (context c) n _ q before seen
    split at ok
    · contradiction
    · unfold applyReply at ok
      split at ok
      · contradiction
      · rename_i out ran
        obtain ⟨bounds,mono⟩ := safe (f-1) q c n b i r m out v ran
        rw [← Sum.inr.inj ok]
        exact ⟨bounds,k.trans mono,d.mono mono⟩

def expand (c : Context) : Ctx :=
  (c.library,c.cfg,c.literals,c.types,c.rest,c.frames,c.omitted,c.verbose)

theorem ctxExact (c : Context) : context (expand c) = c := by rfl

-- Signed depth is exact on the incoming edge admitted by vm_invoke_fn
-- or by the preceding successful call preparation. frameDepth then
-- supplies the same strict upper bound for the next edge.
theorem frameDepthNat (ok : callArgs h s c n i r m detail = .inr e)
    (room : depth c < (config c).limit) :
    (depth e.2.1).toInt = (depth c).toInt + 1 ∧ depth e.2.1 < (config e.2.1).limit := by
  refine ⟨?_,(frameDepth ok).2⟩
  have lo := (depth c).le_toInt
  have hi := (config c).limit.toInt_lt
  rw [Int64.lt_iff_toInt_lt] at room
  rw [(frameDepth ok).1,Int64.toInt_add,show (1 : W).toInt = 1 by rfl,Int.bmod_eq_of_le] <;> omega

def fastInputModel (args params : Args) (result : W) (slots : Args) (op : Opd) : W :=
  if op.1 == 0 then 0 else if op.1 == 1 then booleanHandle (op.2 != 0)
  else if op.1 == 2 then (if isSmall op.2 then small op.2 else -4)
  else if op.1 == 3 then wordAt args op.2
  else if op.1 == 4 then result
  else if op.1 == 5 then wordAt params op.2
  else wordAt slots op.2

theorem fastInputExact : fastInput = fastInputModel := by rfl

def effectOrCall (op : W) : Prop := op ∈ ([96,112,113,114,115,116,117,118,119] : List W)

-- An arbitrary value supplied for a successful fast instruction cannot
-- suppress a call or effect. Both miss routes produce the same sentinel.
theorem mustDispatch (h : Primitives) (raw : TailCost.BatchOps) (arena args params result slots i)
    (selected : effectOrCall (h.op i)) :
    fastImpl h raw arena args params result slots i = -4 := by
  simp only [effectOrCall,List.mem_cons,List.not_mem_nil,or_false] at selected
  unfold fastImpl
  rcases selected with eq | eq | eq | eq | eq | eq | eq | eq | eq <;> rw [eq]
  all_goals
    change (if fastInput args params result slots (getOpd (h.operands i) 0) == -4
      then (-4 : W) else -4) = -4
    split <;> rfl

def batchOps (h : Primitives) (runner : Runner) (other : Exec)
    (sem : Sem) (hist : TailCost.Histogram) (raw : TailCost.BatchOps) : TailCost.BatchOps :=
  {raw with
    dst := h.dst
    write := h.write
    fast := fastImpl h raw
    exec := fun f s c => run h runner other f s (expand c)
    one := fun f s c => evalOne h (counted sem hist) (run h runner other) f s (expand c)}

theorem batchLinked {runner : Runner} {other : Exec} (reads : ReadSafe h)
    (runs : RunnerSafe runner) (outside : OtherSafe h other)
    (sem : Sem) (hist : TailCost.Histogram) (raw : TailCost.BatchOps) :
    TailCost.BatchSafe (batchOps h runner other sem hist raw) := by
  have safe := dispatchSafe reads runs outside
  constructor
  · intro f s c n bs i a m z valid ok
    exact safe f s (expand c) n bs i a m z valid ok
  · intro f s c n bs i a m z valid ok
    exact evalProgress (f := f) (s := s) (c := expand c) (n := n) (b := bs) (i := i) (r := a) (m := m) (h := h) sem hist safe valid ok

-- Specializing to the actual entry and return projections removes the
-- unstructured invocation callback from the caller's register update.
def first (e : Entry) : Calls := (e,[],0)
def logging (e : Entry) := (config e.2.1).trace || verbose e.2.1

def replay (runner : Runner) (fuel : W) (e : Entry) : Reply :=
  match runner fuel (first e) (logging e) with
  | .inl result => result
  | .inr _ => reportImpl (runner fuel (detailed (first e)) true) e.1

theorem nestedRoute (runner : Runner) (other : Exec) {q : Store}
    (opcode : h.op i = 96) (room : 16 < f) (space : 16 < f - 1) (enter : 16 < f - 1 - 1)
    (paid : tick s c n (location h i r) r = .inr q)
    (args : callArgs h q c n i r m true = .inr e) :
    evalOne h tick (run h runner other) f s c n b i r m =
      applyReply h i r (replay runner (f-1-1-1) e) := by
  have edge : run h runner other (f-1) q c n b i r m =
      op96 h runner (f-1) q c n b i r m := by simp [run,opcode]
  rw [evalExact]
  simp only [evalModel,paid,Int64.not_le.mpr room,decide_false,Bool.false_eq_true,
    ite_false,edge,callExact,call,guard,Int64.not_le.mpr space,args]
  rw [invokeExact _ _ _ _ _ _ _ _ enter (frameDepth args).2]
  rfl

-- A Nat height supplies proof fuel for the chain equation. Both results
-- below require an actual path at that height, so its fallback is dead.
abbrev Height := W → Calls → Bool → Nat
def traced (sem : Sem) (g : Engine) (t : Runtime) (missing : Done → Reply) (height : Height) :
    Runner := fun fuel entry detail =>
  (chain g t (returns sem t missing) fuel entry detail (height fuel entry detail) entry).getD (.inr ())

def outcome (sem : Sem) (t : Runtime) (fuel : W) (entry z : Calls) (out : Reply) : Retry :=
  selectRetry entry z (z.2.1.reverse.foldl (resumeOne (resumed sem t) (fuel-1-1))
    (charge t (config z.1.2.1) z.2.2 out))

variable {sem : Sem} {g : Engine} {t : Runtime} {height : Height} {other : Exec}
         {q : Store} {z final : Calls} {out retried : Reply} {v : Done}

theorem nestedReturn (missing : Done → Reply) (opcode : h.op i = 96) (room : 16 < f)
    (space : 16 < f - 1) (enter : 16 < f - 1 - 1)
    (paid : tick s c n (location h i r) r = .inr q)
    (args : callArgs h q c n i r m true = .inr e)
    (path : Path g (f-1-1-1) (logging e) (height (f-1-1-1) (first e) (logging e)) (first e) z out)
    (fits : z.2.1.length < 2^63)
    (done : outcome sem t (f-1-1-1) (first e) z out = .inl (.inr v)) :
    evalOne h tick (run h (traced sem g t missing height) other) f s c n b i r m =
      .inr ({r with slots := h.write r.slots (h.dst i) v.1},v.2) := by
  rw [nestedRoute _ other opcode room space enter paid args]
  unfold replay traced
  unfold outcome at done
  rw [finishPath sem g t missing _ _ _ _ _ _ path fits,done]
  rfl

theorem nestedReplay (missing : Done → Reply) (opcode : h.op i = 96) (room : 16 < f)
    (space : 16 < f - 1) (enter : 16 < f - 1 - 1)
    (paid : tick s c n (location h i r) r = .inr q)
    (args : callArgs h q c n i r m true = .inr e)
    (path : Path g (f-1-1-1) (logging e) (height (f-1-1-1) (first e) (logging e)) (first e) z out)
    (fits : z.2.1.length < 2^63)
    (retry : outcome sem t (f-1-1-1) (first e) z out = .inr ())
    (again : Path g (f-1-1-1) true (height (f-1-1-1) (detailed (first e)) true)
      (detailed (first e)) final retried)
    (fitsAgain : final.2.1.length < 2^63)
    (done : outcome sem t (f-1-1-1) (detailed (first e)) final retried = .inl (.inr v)) :
    evalOne h tick (run h (traced sem g t missing height) other) f s c n b i r m =
      .inr ({r with slots := h.write r.slots (h.dst i) v.1},v.2) := by
  rw [nestedRoute _ other opcode room space enter paid args]
  unfold replay traced
  unfold outcome at retry done
  rw [finishPath sem g t missing _ _ _ _ _ _ path fits,retry,
      finishPath sem g t missing _ _ _ _ _ _ again fitsAgain,done]
  rfl

-- In a live batch iteration the fast route flushes pending ticks plus
-- this instruction before exec. Otherwise the ordinary tick path runs.
open TailCost (lapImpl lapExact lap addImpl done more budgetImpl)
theorem noBypass (h : Primitives) (runner : Runner) (other : Exec)
    (sem : Sem) (hist : TailCost.Histogram) (raw : TailCost.BatchOps)
    (f s c n bs ins count snap m start) (q : TailCost.Cursor)
    (live : q.pc < count) (selected : effectOrCall (h.op (raw.get ins q.pc))) :
    lapImpl (batchOps h runner other sem hist raw) f s c n bs ins count snap m start q =
      let p := batchOps h runner other sem hist raw
      let a := {snap with slots := q.slots}
      let i := raw.get ins q.pc
      let k := q.pc+1
      let measure := Clock.posOr0 (count-k)
      if decide (q.budget > q.due+1) then
        match p.exec (f-1) (addImpl q.state (q.due+1)) c n bs i a m with
        | .inl err => done (.inl err)
        | .inr z => more k (h.write q.slots (h.dst i) z.1) z.2 0 (budgetImpl c.cfg z.2) measure
      else
        match p.one (f-1) (addImpl q.state q.due) c n bs i a m with
        | .inl err => done (.inl err)
        | .inr z => more k z.1.slots z.2 0 (budgetImpl c.cfg z.2) measure := by
  have notDone : ¬ q.pc ≥ count := Int64.not_le.mpr live
  let p := batchOps h runner other sem hist raw
  have miss : p.fast q.state.arena snap.args snap.params snap.result q.slots (p.get ins q.pc) = -4 :=
    mustDispatch h raw _ _ _ _ _ _ selected
  rw [lapExact]
  unfold lap
  dsimp only
  rw [ite_eq_right (show ¬ decide (q.pc ≥ count) = true by simpa only [decide_eq_true_eq] using notDone)]
  rw [miss]
  rfl

end Nested
