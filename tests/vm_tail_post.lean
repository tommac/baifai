
/- The source pins select the separate tail-call interpreter. The stack
   theorem concerns postchecks only. Charges, depth and error replay are
   separate obligations. -/
-- TAIL_EQUATIONS

theorem elisionExact : canSkip = bypass := by
  funext e c n
  unfold canSkip bypass
  cases h : c.cfg.trust <;> simp [h]

theorem postExact : postImpl =
    fun e f s c n a v => leave e f s c n a v (bypass e c n) := by
  rw [← elisionExact]
  rfl

structure Pending where
  fuel : W
  ctx : Context
  node : Node
  args : Args
  detailed : Bool

def hasPost (p : Pending) : Bool :=
  match p.node.regions.ensures with | .inl _ => false | .inr _ => true

def runPost (e : Sem) (p : Pending) : Reply → Reply
  | .inl err => .inl err
  | .inr out => postImpl e p.fuel out.2 p.ctx p.node p.args out.1

-- TAIL_GUARD

theorem saved (e : Sem) (p : Pending)
    (unchecked : p.ctx.cfg.trust = false ∨ e.cert p.ctx.library p.node.key ≠ 1)
    (declared : hasPost p = true) : retain e p = true := by
  simp only [retain, elisionExact, bypass, declared]
  rcases unchecked with h | h <;> simp [h]

theorem droppedIdentity (e : Sem) (p : Pending) (drop : retain e p = false)
    (r : Reply) : runPost e p r = r := by
  cases r with
  | inl _ => rfl
  | inr out =>
    simp only [retain, elisionExact] at drop
    simp only [runPost, postExact, leave]
    cases h : bypass e p.ctx p.node
    · cases he : p.node.regions.ensures <;> simp [hasPost,h,he] at drop ⊢
    · rfl

-- The input order is the order of returns, innermost frame first.
theorem everyReturn (e : Sem) (stack : List Pending) (r : Reply) :
    (stack.filter (retain e)).foldl (fun v p => runPost e p v) r =
    stack.foldl (fun v p => runPost e p v) r := by
  induction stack generalizing r with
  | nil => rfl
  | cons p tail ih =>
    cases h : retain e p with
    | false => simp [h, ih, droppedIdentity e p h]
    | true => simp [h, ih]

-- Eight blocks of vm_unwind in the pinned image. Nat counts the maximum
-- remaining back edges for the model. The branch, index and decrement all
-- use the guest's signed word. The proof excludes running out of edges or
-- hitting vm_missing_return for every representable stack.
abbrev Done := W × Store
abbrev Resume (α : Type) := W → α → Done → Reply

def resumeOne (resume : Resume α) (fuel : W) (r : Reply) (p : α) : Reply :=
  match r with
  | .inl err => .inl err
  | .inr v => resume (fuel-1) p v

def unwindLoop (resume : Resume α) (missing : Done → Reply) (fuel : W)
    (stack : List α) : Nat → W → Reply → Option Reply
  | 0, i, r => if i ≤ 0 then some r else none
  | n+1, i, r =>
    if i ≤ 0 then some r else
    match r with
    | .inl err => some (.inl err)
    | .inr v =>
      let j := i - 1
      match stack[j.toInt.toNat]? with
      | none => some (missing v)
      | some p => unwindLoop resume missing fuel stack n j (resume (fuel-1) p v)

theorem failed (resume : Resume α) (fuel : W) (stack : List α) (err : Failure) :
    stack.foldl (resumeOne resume fuel) (.inl err) = .inl err := by
  induction stack with
  | nil => rfl
  | cons _ _ ih => exact ih

theorem unwindPrefix (resume : Resume α) (missing : Done → Reply) (fuel : W)
    (stack : List α) (n : Nat) (i : W) (r : Reply)
    (count : i.toInt = n) (bound : n ≤ stack.length) :
    unwindLoop resume missing fuel stack n i r =
      some ((stack.take n).reverse.foldl (resumeOne resume fuel) r) := by
  have zero : (0 : W).toInt = 0 := rfl
  induction n generalizing i r with
  | zero =>
    have stop : i ≤ 0 := Int64.le_iff_toInt_le.mpr (by omega)
    simp [unwindLoop, stop]
  | succ n ih =>
    have more : ¬ i ≤ 0 := by rw [Int64.le_iff_toInt_le]; omega
    have one : (1 : W).toInt = 1 := rfl
    have max := i.toInt_lt
    have next : (i-1).toInt = n := by
      rw [Int64.toInt_sub, one, Int.bmod_eq_of_le] <;> omega
    have ok : n < stack.length := bound
    simp only [unwindLoop, ite_eq_right more]
    cases r with
    | inl err => rw [failed]
    | inr out =>
      rw [List.take_succ_eq_append_getElem ok, List.reverse_append]
      simp only [next, Int.toNat_natCast, List.getElem?_eq_getElem ok,
                 List.reverse_singleton, List.cons_append, List.nil_append, List.foldl_cons]
      exact ih (i-1) _ next (Nat.le_of_lt ok)

def unwind (resume : Resume α) (missing : Done → Reply) (fuel : W)
    (stack : List α) (r : Reply) :=
  unwindLoop resume missing fuel stack stack.length (size stack) r

theorem returnOrder (resume : Resume α) (missing : Done → Reply) (fuel : W)
    (stack : List α) (r : Reply) (fits : stack.length < 2^63) :
    unwind resume missing fuel stack r = some (stack.reverse.foldl (resumeOne resume fuel) r) := by
  have count : (size stack).toInt = stack.length := by
    apply Int64.toInt_ofInt_of_le <;> omega
  unfold unwind
  rw [unwindPrefix _ _ _ _ _ _ _ count (Nat.le_refl _), List.take_length]

-- Specialize the callback to its postcondition component. This does not
-- model the suspended caller's instructions, deferred charge or tracing.
theorem savedOrder (e : Sem) (missing : Done → Reply) (fuel : W)
    (stack : List Pending) (r : Reply) (fits : stack.length < 2^63) :
    unwind (fun _ p out => runPost e p (.inr out)) missing fuel (stack.filter (retain e)) r =
      some (stack.reverse.foldl (fun v p => runPost e p v) r) := by
  have bound : (stack.filter (retain e)).length < 2^63 :=
    Nat.lt_of_le_of_lt (List.length_filter_le _ _) fits
  rw [returnOrder _ _ _ _ _ bound, ← List.filter_reverse]
  have eq : resumeOne (fun _ p out => runPost e p (.inr out)) fuel =
      fun v p => runPost e p v := by
    funext v p
    cases v <;> rfl
  rw [eq, everyReturn]


structure Snapped where
  region : String
  args : Args
  result : W
  params : Args
  slots : Args
  pc : W

structure Saved where
  ctx : Context
  node : Node
  entry : Snapped
  index : W
  debt : W

abbrev LoopReply := Failure ⊕ (Done ⊕ (Store × Snapped × W × W × Measure))

structure Runtime where
  budget : Config → Store → W
  add : Store → W → Store
  depth : Context → W
  blocks : Node → Blocks
  instructions : Blocks → W → List Nat
  destination : List Nat → W → W
  write : Args → W → W → Args
  lookup : Nat → Nat → Unit ⊕ List Nat
  loop : W → Store → Context → Node → Blocks → List Nat → String → Args → W →
    Measure → (W × Args × Args × W) → Bool → LoopReply
  plain : LoopReply → Reply

-- RESUME_EQUATIONS

def charge (t : Runtime) (cfg : Config) (due : W) (r : Reply) : Reply :=
  if due == 0 then r else
  match r with
  | .inl err => .inl err
  | .inr v =>
    if decide (due > t.budget cfg v.2) then .inl ("E_RESOURCE",v.2)
    else .inr (v.1,t.add v.2 due)

def finish (e : Sem) (t : Runtime) (f : W) (c : Context) (n : Node) (args : Args)
    (v : Done) : Reply :=
  match leave e (f-1) v.2 c n args v.1 (bypass e c n) with
  | .inl err => .inl err
  | .inr out =>
    if c.cfg.trace then .inr (out.1,e.onReturn out.2 c.cfg n (t.depth c) out.1)
    else .inr out

-- The caller restores its saved block and params, writes the callee result,
-- resumes at the next instruction, then checks, traces and charges that return.
def restore (t : Runtime) (f : W) (p : Saved) (v : Done) : Reply :=
  let blocks := t.blocks p.node
  let snap := p.entry
  let dest := t.destination (t.instructions blocks snap.pc) p.index
  let slots := t.write snap.slots dest v.1
  let cache := match t.lookup p.ctx.rest p.node.key with
    | .inl _ => []
    | .inr l => l
  t.plain (t.loop (f-1) v.2 p.ctx p.node blocks cache "body" snap.args (-2)
    (.inl ()) (snap.pc,snap.params,slots,p.index+1) false)

def resumed (e : Sem) (t : Runtime) (f : W) (p : Saved) (v : Done) : Reply :=
  match restore t f p v with
  | .inl err => .inl err
  | .inr out => charge t p.ctx.cfg p.debt (finish e t (f-1) p.ctx p.node p.entry.args out)

theorem chargeExact : chargeImpl = charge := by rfl

theorem finishExact : finishImpl = finish := by
  unfold finishImpl
  rw [postExact]
  rfl

theorem resumeExact : resumeImpl = resumed := by
  unfold resumeImpl
  rw [chargeExact,finishExact]
  funext e t f p v
  unfold resumed restore
  dsimp only
  cases t.lookup p.ctx.rest p.node.key <;> rfl

theorem chargeFailure (t : Runtime) (cfg : Config) (due : W) (err : Failure) :
    chargeImpl t cfg due (.inl err) = .inl err := by
  rw [chargeExact]
  unfold charge
  split <;> rfl

theorem overBudget (t : Runtime) (cfg : Config) (due : W) (out : Done)
    (positive : 0 < due) (over : due > t.budget cfg out.2) :
    chargeImpl t cfg due (.inr out) = .inl ("E_RESOURCE",out.2) := by
  rw [chargeExact]
  have nz : due ≠ 0 := by intro h; rw [h] at positive; contradiction
  simp [charge,nz,over]

theorem stackResult (e : Sem) (t : Runtime) (missing : Done → Reply) (fuel : W)
    (stack : List Saved) (r : Reply) (fits : stack.length < 2^63) :
    unwind (resumeImpl e t) missing fuel stack r =
      some (stack.reverse.foldl (resumeOne (resumed e t) fuel) r) := by
  rw [resumeExact,returnOrder _ _ _ _ _ fits]

end Invocation

#print axioms Invocation.elisionExact
#print axioms Invocation.postExact
#print axioms Invocation.saved
#print axioms Invocation.droppedIdentity
#print axioms Invocation.everyReturn
#print axioms Invocation.failed
#print axioms Invocation.unwindPrefix
#print axioms Invocation.returnOrder
#print axioms Invocation.savedOrder
#print axioms Invocation.chargeExact
#print axioms Invocation.finishExact
#print axioms Invocation.resumeExact
#print axioms Invocation.chargeFailure
#print axioms Invocation.overBudget
#print axioms Invocation.stackResult
