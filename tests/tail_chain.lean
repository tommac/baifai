/- Projected control for the separately pinned tail-call interpreter.
   Preserve every caller field in the replay tuple. Opaque fields have Nat
   identities. The theorem is conditional on the supplied turn transitions
   and callbacks, including the signed progress check for each transfer. -/
namespace ChainReplay
open Invocation
set_option maxRecDepth 8192
set_option maxHeartbeats 2000000
set_option linter.unusedVariables false

abbrev Ctx := Nat × Config × Nat × Nat × Nat × List Nat × W × Bool
abbrev Entry := Store × Ctx × Node × Args × Measure × Bool
abbrev Calls := Entry × List Saved × W
abbrev Retry := Reply ⊕ Unit
abbrev Runner := W → Calls → Bool → Retry
abbrev Returner := W → List Saved → Reply → Reply
def hidden (c : Ctx) := c.2.2.2.2.2.2.1
def verbose (c : Ctx) := c.2.2.2.2.2.2.2
def config (c : Ctx) := c.2.1
def depth (c : Ctx) := size c.2.2.2.2.2.1 + hidden c
def detailed (s : Calls) : Calls :=
  let (e, saved, _) := s
  let (store, c, node, args, prev, flag) := e
  let (a,b,d,g,h,i,j,_) := c
  ((store,(a,b,d,g,h,i,j,true),node,args,prev,flag), saved, 0)

-- Body entry either returns an error, finishes a value or suspends at a
-- tail transfer. The region loop has the type of a callback. Its execution
-- and the validity of the prior recursive measure are separate obligations.
abbrev Suspension := Store × Snapped × W × W × Measure
abbrev BodyReply := Failure ⊕ (Done ⊕ Suspension)
structure Dispatch where
  lookup : Nat → Nat → Unit ⊕ List Nat
  loop : W → Store → Context → Node → Blocks → List Nat → String → Args → W →
    Measure → (W × Args × Args × W) → Bool → BodyReply

def emptyState : W × Args × Args × W := (0,[],[],0)

-- ENTRY_EQUATIONS

def regionStart (d : Dispatch) (f : W) (s : Store) (c : Context) (n : Node)
    (a : Args) (k : Measure) : BodyReply :=
  let code := match n.regions.body with | .inl _ => [] | .inr blocks => blocks
  match d.lookup c.rest n.key with
  | .inl _ => d.loop (f-2) s c n code [] "body" a (-2) k emptyState true
  | .inr cache => d.loop (f-2) s c n code cache "body" a (-2) k emptyState true

def bodyModel (e : Sem) (d : Dispatch) (f : W) (s : Store) (c : Context) (n : Node)
    (a : Args) (prior : Measure) (skip : Bool) : BodyReply :=
  if decide (f ≤ 16) then .inl (fail e s c n "E_RESOURCE" "entry") else
    match enter e f s c n a skip with
    | .inl err => .inl err
    | .inr r =>
      match rank e f r.2 c n a prior with
      | .inl err => .inl err
      | .inr k => regionStart d f k.2 c n a k.1

theorem bodyExact232 : bodyEntry = bodyModel := by rfl

theorem checkedEntry (e : Sem) (d : Dispatch) (f : W) (s : Store) (c : Context) (n : Node)
    (a : Args) (prior : Measure) (skip : Bool) (r : Done ⊕ Suspension)
    (returned : bodyEntry e d f s c n a prior skip = .inr r) :
    16 < f ∧ ∃ h k, enter e f s c n a skip = .inr h ∧ rank e f h.2 c n a prior = .inr k ∧
      regionStart d f k.2 c n a k.1 = .inr r := by
  rw [bodyExact232] at returned
  unfold bodyModel at returned
  split at returned
  · contradiction
  · rename_i enough
    have space : 16 < f := by simpa using enough
    split at returned
    · contradiction
    · rename_i h pre
      split at returned
      · contradiction
      · rename_i k dec
        exact ⟨space,h,k,pre,dec,returned⟩

theorem recursiveEntry (e : Sem) (d : Dispatch) (f : W) (s : Store) (c : Context)
    (n : Node) (a : Args) (prior : W) (p : Blocks) (skip : Bool) (r : Done ⊕ Suspension)
    (declared : n.regions.variant = .inr p)
    (returned : bodyEntry e d f s c n a (.inr prior) skip = .inr r) :
    ∃ w t, 0 ≤ w ∧ w < prior ∧ regionStart d f t c n a (.inr w) = .inr r := by
  obtain ⟨_, _, ⟨k,t⟩, _, ok, result⟩ := checkedEntry e d f s c n a _ skip r returned
  dsimp only at result
  unfold rank at ok
  rw [declared] at ok
  simp at ok
  split at ok
  · contradiction
  · split at ok
    · contradiction
    · split at ok
      · contradiction
      · simp at ok
        rw [← ok.1] at result
        exact ⟨_,t,Int64.not_lt.mp (by assumption),Int64.not_le.mp (by assumption),result⟩

-- CONTROL

theorem restartExact : restartImpl = detailed := by rfl

theorem doubleRetry (s : Store) :
    reportImpl (.inr ()) s = .inl ("E_INTERNAL",s) := by rfl

theorem depthGuard (runner : Runner) (f : W) (s : Store) (c : Ctx) (n : Node) (args : Args)
    (prev : Measure) (flag : Bool)
    (denied : f ≤ 16 ∨ depth c ≥ (config c).limit) :
    invokeImpl232 runner f s c n args prev flag = .inl ("E_RESOURCE",s) := by
  unfold invokeImpl232
  rcases denied with h | h
  · simp [h]
  · unfold config at h
    simp [h]

def start (s : Store) (c : Ctx) (n : Node) (a : Args) (m : Measure) (b : Bool) : Calls :=
  ((s,c,n,a,m,b),[],0)

-- Re-run on the original store, empty continuation stack and original
-- arguments. The failed speculative store cannot enter a replay.
theorem invokeExact (runner : Runner) (f : W) (s : Store) (c : Ctx) (n : Node) (a : Args)
    (m : Measure) (b : Bool) (room : 16 < f) (allow : depth c < (config c).limit) :
    invokeImpl232 runner f s c n a m b =
      match runner (f-1) (start s c n a m b) ((config c).trace || verbose c) with
      | .inl r => r
      | .inr _ => reportImpl (runner (f-1) (detailed (start s c n a m b)) true) s := by
  have hf : ¬ f ≤ 16 := by rw [Int64.lt_iff_toInt_lt] at room; rw [Int64.le_iff_toInt_le]; omega
  have hc : ¬ depth c ≥ (config c).limit := by
    rw [Int64.lt_iff_toInt_lt] at allow
    change ¬ (config c).limit ≤ depth c
    rw [Int64.le_iff_toInt_le]
    omega
  unfold invokeImpl232
  unfold config at hc
  simp only [hf,hc,decide_false,Bool.false_or, Bool.false_eq_true, ite_false, restartExact]
  rfl

def selectRetry (first now : Calls) (r : Reply) : Retry :=
  match r with
  | .inl _ =>
    if (hidden first.1.2.1 == 0) && decide (hidden now.1.2.1 > 0)
    then .inr () else .inl r
  | .inr _ => .inl r

def finishCall (t : Runtime) (ret : Returner) (fuel : W) (now : Calls) (out : Reply) (first : Calls) : Retry :=
  let cfg := config now.1.2.1
  let charged := charge t cfg now.2.2 out
  let r := if size now.2.1 == 0 then charged else ret (fuel-1) now.2.1 charged
  selectRetry first now r

theorem finishExact232 : completeImpl = finishCall := by
  unfold completeImpl
  rw [chargeExact]
  rfl

def returns (e : Sem) (t : Runtime) (missing : Done → Reply) : Returner :=
  fun f stack r =>
    let fallback := match r with
      | .inl err => .inl err
      | .inr v => .inl ("E_RESOURCE", v.2)
    (unwind (resumeImpl e t) missing f stack r).getD fallback

theorem resumeStack (e : Sem) (t : Runtime) (missing : Done → Reply)
    (fuel : W) (stack : List Saved) (r : Reply) (fits : stack.length < 2^63) :
    returns e t missing fuel stack r = stack.reverse.foldl (resumeOne (resumed e t) fuel) r := by
  unfold returns
  rw [stackResult e t missing fuel stack r fits]
  rfl

structure Engine where
  turn : W → Calls → Bool → Reply ⊕ Calls
  cap : Config → W
  steps : Store → W
  contracts : Store → W

def left (g : Engine) (s : Calls) :=
  Clock.remTicks (g.cap (config s.1.2.1)) (g.steps s.1.1) (g.contracts s.1.1)

theorem progress (g : Engine) (s z : Calls)
    (stable : g.cap (config z.1.2.1) = g.cap (config s.1.2.1))
    (before : Clock.Bounded (g.cap (config s.1.2.1)) (g.steps s.1.1) (g.contracts s.1.1))
    (after : Clock.Bounded (g.cap (config z.1.2.1)) (g.steps z.1.1) (g.contracts z.1.1))
    (step : (g.steps s.1.1).toInt ≤ (g.steps z.1.1).toInt)
    (post : (g.contracts s.1.1).toInt ≤ (g.contracts z.1.1).toInt)
    (spent : (g.steps s.1.1).toInt < (g.steps z.1.1).toInt ∨
             (g.contracts s.1.1).toInt < (g.contracts z.1.1).toInt) :
    0 ≤ left g z ∧ left g z < left g s := by
  unfold left
  rw [stable] at after ⊢
  have low := (Clock.remBounds _ _ _ after).1
  have zero : (0 : W).toInt = 0 := rfl
  exact ⟨Int64.le_iff_toInt_le.mpr (by omega),
    Clock.strictDecrease _ _ _ _ _ before after step post spent⟩

def chain (g : Engine) (t : Runtime) (ret : Returner) (fuel : W)
    (initial : Calls) (detail : Bool) : Nat → Calls → Option Retry
  | 0, _ => none
  | k+1, s =>
    match g.turn (fuel-1) s detail with
    | .inl r => some (completeImpl t ret (fuel-1) s r initial)
    | .inr next =>
      if 0 ≤ left g next ∧ left g next < left g s then chain g t ret fuel initial detail k next
      else none

-- The length of the sequence is proof fuel only. No transition may advance
-- on an equal or increasing measure. Preserve initial across every iteration.
inductive Path (g : Engine) (fuel : W) (detail : Bool) : Nat → Calls → Calls → Reply → Prop
  | last {s r} : g.turn (fuel-1) s detail = .inl r → Path g fuel detail 1 s s r
  | more {s s' k z r} : g.turn (fuel-1) s detail = .inr s' →
      0 ≤ left g s' → left g s' < left g s → Path g fuel detail k s' z r →
      Path g fuel detail (k+1) s z r

theorem chainExact (g : Engine) (t : Runtime) (ret : Returner) (fuel : W)
    (initial s z : Calls) (detail : Bool) (n : Nat) (r : Reply)
    (ok : Path g fuel detail n s z r) :
    chain g t ret fuel initial detail n s =
      some (finishCall t ret (fuel-1) z r initial) := by
  induction ok with
  | last h => simp [chain,h,finishExact232]
  | more h nonneg dec _ ih => simp [chain,h,nonneg,dec,ih]

theorem stalled (g : Engine) (t : Runtime) (ret : Returner) (fuel : W)
    (initial s next : Calls) (detail : Bool) (n : Nat)
    (ok : g.turn (fuel-1) s detail = .inr next) (same : left g next = left g s) :
    chain g t ret fuel initial detail (n+1) s = none := by
  simp [chain,ok,same]

-- Finish every admitted path against the actual suspended-frame fold,
-- regardless of how many frames the turn engine accumulated.
theorem finishPath (e : Sem) (g : Engine) (t : Runtime) (missing : Done → Reply)
    (fuel : W) (initial z : Calls) (detail : Bool) (n : Nat) (r : Reply)
    (ok : Path g fuel detail n initial z r) (fits : z.2.1.length < 2^63) :
    chain g t (returns e t missing) fuel initial detail n initial =
      some (selectRetry initial z (z.2.1.reverse.foldl (resumeOne (resumed e t) (fuel-1-1))
        (charge t (config z.1.2.1) z.2.2 r))) := by
  rw [chainExact _ _ _ _ _ _ _ _ _ _ ok]
  unfold finishCall
  dsimp only
  rw [resumeStack _ _ _ _ _ _ fits]
  split
  · rename_i empty
    have count : (size z.2.1).toInt = z.2.1.length := by
      apply Int64.toInt_ofInt_of_le <;> omega
    have eq : size z.2.1 = 0 := beq_iff_eq.mp empty
    have zero : (0 : W).toInt = 0 := rfl
    rw [eq,zero] at count
    have none : z.2.1 = [] := List.length_eq_zero_iff.mp (by omega)
    rw [none]
    rfl
  · rfl

theorem replayOnlyFailure (initial z : Calls) (v : Done) :
    selectRetry initial z (.inr v) = .inl (.inr v) := by rfl

end ChainReplay
