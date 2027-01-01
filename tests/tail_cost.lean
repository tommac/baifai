namespace TailCost
open Invocation ChainReplay
set_option maxRecDepth 8192
set_option maxHeartbeats 1500000
set_option linter.unusedVariables false

abbrev Trace := List String × Nat × W × Bool
abbrev Histogram := Store → Context → Node → W → Nat
abbrev Tick := Failure ⊕ Store
-- Tag 206 here is the guest's tick response. The shared translator names
-- this tag Rank in the 2.3.1 invocation projection.
abbrev Rank := Tick

def pack (a x y : Nat) (s c d : W) (o : String) (m : W × W × Nat) (_ : Nat) (t : Trace) : Store :=
  {arena := a, depth := d, steps := s, contracts := c, output := o, mocks := m, trace := t, rest := x}
def stepsCap (cfg : Config) := Clock.stepCap cfg.cap
def contractsCap (cfg : Config) := Clock.contractCap cfg.cap
def push (events : List String) (msg : String) := events ++ [msg]

-- COST_EQUATIONS

def engine (turn : W → Calls → Bool → Reply ⊕ Calls) : Engine :=
  ⟨turn, Config.cap, Store.steps, Store.contracts⟩

def runtime (t : Runtime) : Runtime := {t with budget := budgetImpl, add := addImpl}

def Valid (cfg : Config) (s : Store) := Clock.Bounded cfg.cap s.steps s.contracts
def Mono (s z : Store) := s.steps.toInt ≤ z.steps.toInt ∧ s.contracts.toInt ≤ z.contracts.toInt
def Advances (s z : Store) := s.steps.toInt < z.steps.toInt ∨ s.contracts.toInt < z.contracts.toInt
def Stable (s z : Store) := s.steps = z.steps ∧ s.contracts = z.contracts ∧ s.depth = z.depth
def used (s : Store) := s.steps.toInt + s.contracts.toInt

-- The inspected vm_state_new has a fresh arena, two input fields, empty
-- trace, output, mocks and stack. The harness checks the ten-field tuple.
def initial (arena inputs mockMap histogram : Nat) : Store :=
  ⟨arena,0,0,0,"",(0,0,mockMap),([],histogram,0,false),inputs⟩

theorem initialValid (cfg : Config) (arena inputs mockMap histogram : Nat) :
    Valid cfg (initial arena inputs mockMap histogram) := by
  have lo := (Clock.stepBounds cfg.cap).1
  have base := (Clock.contractBounds cfg.cap).1
  exact ⟨Int.le_refl 0,lo,Int.le_refl 0,Int.le_trans (by decide +kernel : (0 : Int) ≤ 500000) base⟩

theorem depthStable (s : Store) (d : W) (cfg : Config) (h : Valid cfg s) :
    Valid cfg (setDepth s d) ∧ Mono s (setDepth s d) := ⟨h,Int.le_refl _,Int.le_refl _⟩

theorem Mono.refl (s : Store) : Mono s s := ⟨Int.le_refl _, Int.le_refl _⟩
theorem Mono.trans {s t z : Store} (h : Mono s t) (k : Mono t z) : Mono s z :=
  ⟨Int.le_trans h.1 k.1, Int.le_trans h.2 k.2⟩
theorem Mono.advances {s t z : Store} (h : Mono s t) (k : Advances t z) : Advances s z := by
  unfold Mono at h
  unfold Advances at *
  omega
theorem Advances.mono {s t z : Store} (h : Advances s t) (k : Mono t z) : Advances s z := by
  unfold Mono at k
  unfold Advances at *
  omega
theorem Stable.valid {cfg : Config} {s z : Store} (h : Stable s z) (b : Valid cfg s) : Valid cfg z := by
  unfold Valid
  rwa [← h.1, ← h.2.1]
theorem Stable.mono {s z : Store} (h : Stable s z) : Mono s z := by
  simp [Mono, h.1, h.2.1]

def eventModel (s : Store) (enabled : Bool) (message : String) : Store :=
  if enabled == false then s else
  let t := s.trace
  let after := if decide (size t.1 < 2048) then
    (t.1 ++ [message], t.2.1, t.2.2.1, t.2.2.2)
    else (t.1, t.2.1, t.2.2.1, true)
  {s with trace := after}

theorem eventExact : recordEvent = eventModel := by rfl

theorem eventBound (s : Store) (enabled : Bool) (msg : String) (h : s.trace.1.length ≤ 2048) :
    (recordEvent s enabled msg).trace.1.length ≤ 2048 := by
  have n : (size s.trace.1).toInt = s.trace.1.length := by
    apply Int64.toInt_ofInt_of_le <;> omega
  rw [eventExact]
  unfold eventModel
  split
  · exact h
  · simp only [decide_eq_true_eq, Int64.lt_iff_toInt_lt, n,
      show (2048 : W).toInt = 2048 by decide +kernel]
    split
    · simp only [List.length_append, List.length_cons, List.length_nil]; omega
    · exact h

theorem callExact (msg s c n a d) : recordCall msg s c n a d =
    (if c.cfg.trace == false then s else recordEvent s true msg) := by rfl

theorem blockExact (msg s c n r pc a) : recordBlock msg s c n r pc a =
    (if c.trace == false then s else recordEvent s true msg) := by rfl

theorem returnExact (msg s c n d v) : recordReturn msg s c n d v =
    (if c.trace == false then s else recordEvent s true msg) := by rfl

theorem callStable (msg s c n a d) : Stable s (recordCall msg s c n a d) := by
  rw [callExact, eventExact]
  split <;> exact ⟨rfl, rfl, rfl⟩

theorem blockStable (msg s c n r pc a) : Stable s (recordBlock msg s c n r pc a) := by
  rw [blockExact, eventExact]
  split <;> exact ⟨rfl, rfl, rfl⟩

theorem returnStable (msg s c n d v) : Stable s (recordReturn msg s c n d v) := by
  rw [returnExact, eventExact]
  split <;> exact ⟨rfl, rfl, rfl⟩

def tickModel (e : Sem) (trace : Histogram) (s : Store) (c : Context) (n : Node) (coord : String) : Tick :=
  if decide (s.depth > 0) then
    let u := {s with contracts := s.contracts + 1}
    if decide (u.contracts > contractsCap c.cfg) then .inl (fail e u c n "E_RESOURCE" coord)
    else .inr u
  else
    let count := s.steps + 1
    let t := if c.cfg.trace then (s.trace.1, trace s c n count, count, s.trace.2.2.2) else s.trace
    let u := {s with steps := count, trace := t}
    if decide (u.steps > stepsCap c.cfg) then .inl (fail e u c n "E_RESOURCE" coord)
    else .inr u

theorem tickExact : tickImpl = tickModel := by rfl

-- vm_tick increments before comparing. Bound the increment on the refusal
-- path as well as the success path, including the very last available tick.
theorem increments (cfg : Config) (s : Store) (h : Valid cfg s) :
    (s.steps+1).toInt = s.steps.toInt + 1 ∧ (s.contracts+1).toInt = s.contracts.toInt + 1 := by
  have a := Clock.stepBounds cfg.cap
  have b := Clock.contractBounds cfg.cap
  unfold Valid Clock.Bounded at h
  constructor <;> rw [Int64.toInt_add, show (1 : W).toInt = 1 by rfl, Int.bmod_eq_of_le] <;> omega

theorem tickSpent (e : Sem) (trace : Histogram) (s : Store) (c : Context) (n : Node)
    (coord : String) (z : Store) (before : Valid c.cfg s) (ok : tickImpl e trace s c n coord = .inr z) :
    Valid c.cfg z ∧ Mono s z ∧ used z = used s + 1 := by
  have inc := increments c.cfg s before
  rw [tickExact] at ok
  unfold Valid Clock.Bounded at before
  simp only [tickModel, decide_eq_true_eq, GT.gt, Int64.lt_iff_toInt_lt, stepsCap, contractsCap] at ok
  split at ok <;> split at ok <;> first | contradiction | skip
  all_goals
    injection ok with eq
    subst z
    simp only [Valid, Clock.Bounded, Mono, used]
    omega

theorem tickProgress (e : Sem) (trace : Histogram) (s : Store) (c : Context) (n : Node)
    (coord : String) (z : Store) (before : Valid c.cfg s) (ok : tickImpl e trace s c n coord = .inr z) :
    Valid c.cfg z ∧ Mono s z ∧ Advances s z := by
  obtain ⟨v, m, h⟩ := tickSpent e trace s c n coord z before ok
  refine ⟨v, m, ?_⟩
  unfold used at h
  unfold Advances
  omega

theorem tickExhausted (e : Sem) (trace : Histogram) (s : Store) (c : Context) (n : Node)
    (coord : String) (before : Valid c.cfg s) :
    (∃ z, tickImpl e trace s c n coord = .inl ("E_RESOURCE", z)) ↔
      (if s.depth > 0 then s.contracts.toInt = (contractsCap c.cfg).toInt
       else s.steps.toInt = (stepsCap c.cfg).toInt) := by
  have inc := increments c.cfg s before
  unfold Valid Clock.Bounded at before
  rw [tickExact]
  simp only [tickModel, decide_eq_true_eq, GT.gt, Int64.lt_iff_toInt_lt, stepsCap, contractsCap, fail]
  split <;> split <;> simp <;> omega

def budget (cfg : Config) (s : Store) : W :=
  if cfg.trace then 0 else if decide (s.depth > 0) then contractsCap cfg - s.contracts
  else stepsCap cfg - s.steps

def add (s : Store) (n : W) : Store :=
  if decide (n ≤ 0) then s else
  if decide (s.depth > 0) then {s with contracts := s.contracts + n}
  else {s with steps := s.steps + n}

theorem budgetExact : budgetImpl = budget := by rfl

theorem addExact : addImpl = add := by rfl

theorem budgetRoom (cfg : Config) (s : Store) (h : Valid cfg s) :
    (budgetImpl cfg s).toInt =
      if cfg.trace then 0 else if s.depth > 0 then (contractsCap cfg).toInt - s.contracts.toInt
      else (stepsCap cfg).toInt - s.steps.toInt := by
  have a := Clock.stepBounds cfg.cap
  have b := Clock.contractBounds cfg.cap
  unfold Valid Clock.Bounded at h
  rw [budgetExact]
  simp only [budget, decide_eq_true_eq, stepsCap, contractsCap]
  split
  · rfl
  · split <;> rw [Int64.toInt_sub, Int.bmod_eq_of_le] <;> omega

theorem budgetBound (cfg : Config) (s : Store) (h : Valid cfg s) :
    0 ≤ (budgetImpl cfg s).toInt ∧ (budgetImpl cfg s).toInt ≤ 1600000000000000000 := by
  have a := Clock.stepBounds cfg.cap
  have b := Clock.contractBounds cfg.cap
  rw [budgetRoom _ _ h]
  unfold Valid Clock.Bounded at h
  unfold stepsCap contractsCap
  split <;> first | omega | split <;> omega

theorem addSpent (cfg : Config) (s : Store) (due : W) (h : Valid cfg s)
    (room : due.toInt ≤ (budgetImpl cfg s).toInt) :
    Valid cfg (addImpl s due) ∧ Mono s (addImpl s due) ∧
    used (addImpl s due) = used s + max 0 due.toInt := by
  have a := Clock.stepBounds cfg.cap
  have b := Clock.contractBounds cfg.cap
  rw [budgetRoom _ _ h] at room
  unfold stepsCap contractsCap at room
  unfold Valid Clock.Bounded at h
  rw [addExact]
  simp only [add, decide_eq_true_eq, Int64.le_iff_toInt_le, show (0 : W).toInt = 0 by rfl]
  split
  · unfold Valid Clock.Bounded Mono used
    omega
  · split at room
    · omega
    · split at room
      · rename_i d
        rw [ite_eq_left d]
        have inc : (s.contracts + due).toInt = s.contracts.toInt + due.toInt := by
          rw [Int64.toInt_add, Int.bmod_eq_of_le] <;> omega
        simp only [Valid, Clock.Bounded, Mono, used, inc]
        omega
      · rename_i d
        rw [ite_eq_right d]
        have inc : (s.steps + due).toInt = s.steps.toInt + due.toInt := by
          rw [Int64.toInt_add, Int.bmod_eq_of_le] <;> omega
        simp only [Valid, Clock.Bounded, Mono, used, inc]
        omega

theorem chargeSpent (t : Runtime) (cfg : Config) (s : Store) (due value : W) (z : Done)
    (before : Valid cfg s) (ok : chargeImpl (runtime t) cfg due (.inr (value,s)) = .inr z) :
    z.1 = value ∧ Valid cfg z.2 ∧ Mono s z.2 ∧ used z.2 = used s + max 0 due.toInt := by
  rw [chargeExact] at ok
  simp only [charge, runtime, beq_iff_eq, decide_eq_true_eq, GT.gt, Int64.lt_iff_toInt_lt] at ok
  split at ok
  · rename_i eq
    subst due
    injection ok with eq
    subst z
    exact ⟨rfl, before, Mono.refl s, by simp⟩
  · split at ok
    · contradiction
    · rename_i room
      injection ok with eq
      subst z
      exact ⟨rfl, addSpent cfg s due before (by omega)⟩

abbrev Result := Failure ⊕ (Snapped × Store)

structure BatchOps where
  get : List Nat → W → Nat
  dst : Nat → W
  write : Args → W → W → Args
  fast : Nat → Args → Args → W → Args → Nat → W
  exec : W → Store → Context → Node → Blocks → Nat → Snapped → Measure → Reply
  one : W → Store → Context → Node → Blocks → Nat → Snapped → Measure → Result

structure BatchSafe (p : BatchOps) : Prop where
  exec : ∀ f s (c : Context) n bs i a m r, Valid c.cfg s → p.exec f s c n bs i a m = .inr r →
    Valid c.cfg r.2 ∧ Mono s r.2
  one : ∀ f s (c : Context) n bs i a m r, Valid c.cfg s → p.one f s c n bs i a m = .inr r →
    Valid c.cfg r.2 ∧ Mono s r.2 ∧ Advances s r.2

structure Cursor where
  pc : W
  slots : Args
  state : Store
  due : W
  budget : W
  decrease : W

abbrev Lap := Result ⊕ Cursor

def more (pc : W) (slots : Args) (s : Store) (due room measure : W) : Lap :=
  .inr ⟨pc, slots, s, due, room, measure⟩
def done (r : Result) : Lap := .inl r

-- BATCH_EQUATIONS


def lap (p : BatchOps) (f : W) (_ : Store) (c : Context) (n : Node) (bs : Blocks)
    (ins : List Nat) (count : W) (snap : Snapped) (m : Measure) (_ : W) (q : Cursor) : Lap :=
  let a := {snap with slots := q.slots}
  let i := p.get ins q.pc
  let pc := q.pc + 1
  let measure := Clock.posOr0 (count - pc)
  if decide (q.pc ≥ count) then done (.inr (a, addImpl q.state q.due))
  else if decide (q.budget > q.due + 1) then
    let v := p.fast q.state.arena snap.args snap.params snap.result q.slots i
    if v != -4 then
      more pc (p.write q.slots (p.dst i) v) q.state (q.due+1) q.budget measure
    else
      match p.exec (f-1) (addImpl q.state (q.due+1)) c n bs i a m with
      | .inl err => done (.inl err)
      | .inr z => more pc (p.write q.slots (p.dst i) z.1) z.2 0 (budgetImpl c.cfg z.2) measure
  else
    match p.one (f-1) (addImpl q.state q.due) c n bs i a m with
    | .inl err => done (.inl err)
    | .inr z => more pc z.1.slots z.2 0 (budgetImpl c.cfg z.2) measure

theorem beginExact (p f s c n bs ins count snap m start) :
    beginImpl p f s c n bs ins count snap m start =
      ⟨start,snap.slots,s,0,budgetImpl c.cfg s,Clock.posOr0 count⟩ := by rfl

theorem lapExact : lapImpl = lap := by rfl

theorem lapNext (p f s c n bs ins count snap m start q z)
    (step : lapImpl p f s c n bs ins count snap m start q = .inr z) :
    q.pc.toInt < count.toInt ∧ z.pc.toInt = q.pc.toInt + 1 ∧
    z.decrease = Clock.posOr0 (count - z.pc) := by
  rw [lapExact] at step
  simp only [lap, decide_eq_true_eq, done, more, GE.ge, Int64.le_iff_toInt_le] at step
  split at step
  · contradiction
  · have lo := q.pc.le_toInt
    have hi := count.toInt_lt
    have inc : (q.pc+1).toInt = q.pc.toInt + 1 := by
      rw [Int64.toInt_add, show (1 : W).toInt = 1 by rfl, Int.bmod_eq_of_le] <;> omega
    repeat' first | split at step | contradiction
    all_goals
      injection step with eq
      subst z
      exact ⟨by omega, inc, rfl⟩

def distance (count : W) (q : Cursor) := (count.toInt - q.pc.toInt).toNat

def runBatch (p : BatchOps) (f : W) (s : Store) (c : Context) (n : Node) (bs : Blocks)
    (ins : List Nat) (count : W) (snap : Snapped) (m : Measure) (start : W) (q : Cursor) : Result :=
  match h : lapImpl p f s c n bs ins count snap m start q with
  | .inl r => r
  | .inr z => runBatch p f s c n bs ins count snap m start z
termination_by distance count q
decreasing_by
  have decrease := lapNext _ _ _ _ _ _ _ _ _ _ _ _ _ h
  unfold distance
  omega

def batch (p : BatchOps) (f : W) (s : Store) (c : Context) (n : Node) (bs : Blocks)
    (ins : List Nat) (count : W) (snap : Snapped) (m : Measure) (start : W) : Result :=
  runBatch p f s c n bs ins count snap m start (beginImpl p f s c n bs ins count snap m start)

-- From any nonnegative start the signed measure on the very first edge is
-- posOr0 count. Every subsequent edge computes count - pc without overflow.
def Ranked (count : W) (q : Cursor) :=
  0 ≤ q.pc.toInt ∧ count.toInt - q.pc.toInt ≤ q.decrease.toInt ∧ 0 ≤ q.decrease.toInt

theorem initialRank (p f s c n bs ins count snap m start) (h : 0 ≤ start.toInt) :
    Ranked count (beginImpl p f s c n bs ins count snap m start) := by
  simp only [beginExact, Ranked, Clock.posOr0, Int64.lt_iff_toInt_lt, show (0 : W).toInt = 0 by rfl]
  have z : (0 : W).toInt = 0 := by rfl
  split <;> omega

theorem batchDecrease (p f s c n bs ins count snap m start q z)
    (h : Ranked count q) (step : lapImpl p f s c n bs ins count snap m start q = .inr z) :
    Ranked count z ∧ z.decrease < q.decrease := by
  have ⟨go, inc, delta⟩ := lapNext _ _ _ _ _ _ _ _ _ _ _ _ _ step
  have hi := count.toInt_lt
  unfold Ranked at *
  have exactSub : (count - z.pc).toInt = count.toInt - z.pc.toInt := by
    rw [Int64.toInt_sub, Int.bmod_eq_of_le] <;> omega
  rw [Int64.lt_iff_toInt_lt, delta]
  simp only [Clock.posOr0, Int64.lt_iff_toInt_lt, exactSub, show (0 : W).toInt = 0 by rfl]
  split <;> omega

-- Fast instructions defer charges. The cursor keeps the budget of its store
-- and never has more unpaid work than can be charged without wrapping.
def Funded (cfg : Config) (q : Cursor) :=
  Valid cfg q.state ∧ q.budget = budgetImpl cfg q.state ∧ 0 ≤ q.due.toInt ∧ q.due.toInt ≤ q.budget.toInt

def bill (q : Cursor) := used q.state + q.due.toInt

theorem resetFunded (cfg : Config) (s : Store) (pc : W) (a : Args) (d : W) (h : Valid cfg s) :
    Funded cfg ⟨pc, a, s, 0, budgetImpl cfg s, d⟩ :=
  ⟨h, rfl, Int.le_refl 0, (budgetBound cfg s h).1⟩

theorem flush (cfg : Config) (q : Cursor) (h : Funded cfg q) :
    Valid cfg (addImpl q.state q.due) ∧ Mono q.state (addImpl q.state q.due) ∧
    used (addImpl q.state q.due) = bill q := by
  obtain ⟨v,b,n,r⟩ := h
  rw [b] at r
  simpa only [bill, show max 0 q.due.toInt = q.due.toInt by omega] using addSpent cfg q.state q.due v r

theorem lapBudget (p : BatchOps) (safe : BatchSafe p) (f s) (c : Context) (n bs ins count snap m start q z)
    (h : Funded c.cfg q) (step : lapImpl p f s c n bs ins count snap m start q = .inr z) :
    Funded c.cfg z ∧ Mono q.state z.state ∧ bill q + 1 ≤ bill z := by
  have flushed := flush _ _ h
  obtain ⟨v,b,n0,r⟩ := h
  have bound := budgetBound _ _ v
  rw [← b] at bound
  have inc : (q.due+1).toInt = q.due.toInt + 1 := by
    rw [Int64.toInt_add, show (1 : W).toInt = 1 by rfl, Int.bmod_eq_of_le] <;> omega
  rw [lapExact] at step
  simp only [lap, decide_eq_true_eq, done, more, GT.gt, Int64.lt_iff_toInt_lt] at step
  split at step
  · contradiction
  · split at step
    · rename_i room
      split at step
      · injection step with eq
        subst z
        exact ⟨⟨v, b, by simpa only [inc] using (show 0 ≤ q.due.toInt + 1 by omega),
                 by simpa only using Int.le_of_lt room⟩, Mono.refl _, by simp only [bill,inc]; omega⟩
      · have pay := addSpent c.cfg q.state (q.due+1) v (by rw [← b]; omega)
        split at step
        · contradiction
        · rename_i out exec
          obtain ⟨valid, mono⟩ := safe.exec _ _ _ _ _ _ _ _ _ pay.1 exec
          injection step with eq
          subst z
          refine ⟨resetFunded _ _ _ _ _ valid, pay.2.1.trans mono, ?_⟩
          have debit := pay.2.2
          unfold used at debit
          unfold Mono at mono
          simp only [bill, used, show (0 : W).toInt = 0 by rfl]
          omega
    · split at step
      · contradiction
      · rename_i out one
        obtain ⟨valid,mono,adv⟩ := safe.one _ _ _ _ _ _ _ _ _ flushed.1 one
        injection step with eq
        subst z
        refine ⟨resetFunded _ _ _ _ _ valid, flushed.2.1.trans mono, ?_⟩
        rw [← flushed.2.2]
        unfold Mono at mono
        unfold Advances at adv
        simp only [bill, used, show (0 : W).toInt = 0 by rfl]
        omega

theorem finalFlush (p f s) (c : Context) (n bs ins count snap m start q r) (h : Funded c.cfg q)
    (step : lapImpl p f s c n bs ins count snap m start q = .inl (.inr r)) :
    count.toInt ≤ q.pc.toInt ∧ Valid c.cfg r.2 ∧ Mono q.state r.2 ∧ used r.2 = bill q := by
  rw [lapExact] at step
  simp only [lap, decide_eq_true_eq, done, more, GE.ge, Int64.le_iff_toInt_le] at step
  split at step
  · rename_i stop
    injection step with eq
    injection eq with eq
    subst r
    exact ⟨stop, flush _ _ h⟩
  · repeat' first | split at step | contradiction
    all_goals simp at step

theorem runSpent (p : BatchOps) (safe : BatchSafe p) (f s) (c : Context) (n bs ins count snap m start q r)
    (h : Funded c.cfg q) (ok : runBatch p f s c n bs ins count snap m start q = .inr r) :
    Valid c.cfg r.2 ∧ Mono q.state r.2 ∧ bill q + max 0 (count.toInt - q.pc.toInt) ≤ used r.2 := by
  rw [runBatch] at ok
  split at ok
  · rename_i res step
    subst res
    obtain ⟨stop,v,mn,paid⟩ := finalFlush _ _ _ _ _ _ _ _ _ _ _ _ _ h step
    exact ⟨v,mn,by omega⟩
  · rename_i z step
    have move := lapNext _ _ _ _ _ _ _ _ _ _ _ _ _ step
    obtain ⟨hz,mn,b⟩ := lapBudget p safe _ _ _ _ _ _ _ _ _ _ _ _ h step
    obtain ⟨v,mn',paid⟩ := runSpent p safe f s c n bs ins count snap m start z r hz ok
    exact ⟨v,mn.trans mn',by omega⟩
termination_by distance count q
decreasing_by
  unfold distance
  omega

theorem batchSpent (p : BatchOps) (safe : BatchSafe p) (f s) (c : Context) (n bs ins count snap m start r)
    (before : Valid c.cfg s) (ok : batch p f s c n bs ins count snap m start = .inr r) :
    Valid c.cfg r.2 ∧ Mono s r.2 ∧ used s + max 0 (count.toInt - start.toInt) ≤ used r.2 := by
  unfold batch at ok
  rw [beginExact] at ok
  have paid := runSpent p safe _ _ _ _ _ _ _ _ _ _ _ _ (resetFunded _ _ _ _ _ before) ok
  simpa only [bill, show (0 : W).toInt = 0 by rfl, Int.add_zero] using paid

theorem batchSafe (p : BatchOps) (safe : BatchSafe p) (f s) (c : Context) (n bs ins count snap m start r)
    (before : Valid c.cfg s) (ok : batch p f s c n bs ins count snap m start = .inr r) :
    Valid c.cfg r.2 ∧ Mono s r.2 :=
  let h := batchSpent p safe _ _ _ _ _ _ _ _ _ _ _ before ok
  ⟨h.1, h.2.1⟩

end TailCost
