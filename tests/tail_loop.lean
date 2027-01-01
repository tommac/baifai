/- One step of the inspected region loop, including the loop back edge.
   The payload and branch decisions still come from the block projection. -/
namespace LoopImage
open Invocation ChainReplay RegionsVM
set_option maxRecDepth 8192
set_option maxHeartbeats 300000
set_option linter.unusedVariables false

-- INSPECTED

def beginSpec (r : Request) (s : Store) (a : Start) : Frame × Store × W :=
  (⟨a.1,-1,a.2.1,a.2.2.1,0,a.2.2.2⟩,s,ticks r.c s)

def lapSpec (e : Sem) (p : Ops) (r : Request) (q : Frame) (s : Store) (_prev : W) :
    BodyReply ⊕ (Frame × Store × W) :=
  let a : Snapped := ⟨r.area,r.args,r.result,q.params,q.slots,q.pc⟩
  let site := p.site r.blocks q.pc
  if r.tail && decide (site.2 > 0) then
    .inl (prefixImpl e p (p.log s r.c r.node a) (r.fuel-1) s r.c r.node r.blocks a r.m site)
  else
    match block e p (r.fuel-1) s r.c r.node r.blocks r.dom a r.m q with
    | .inl err => .inl (.inl err)
    | .inr (out,z) =>
      if out.1 then .inl (.inr (.inl (out.2.1,z)))
      else .inr (⟨out.2.1,q.pc,out.2.2.1,out.2.2.2.1,out.2.2.2.2,0⟩,z,ticks r.c z)

theorem beginExact : beginImpl = beginSpec := by rfl

theorem lapExact (e p r q s prev) : lapImpl e p r q s prev = lapSpec e p r q s prev := by
  unfold lapImpl lapSpec
  cases h : r.tail <;> rfl

abbrev State := Frame × Store × W
def Step (e : Sem) (p : Ops) (r : Request) (x : State) :=
  lapImpl e p r x.1 x.2.1 x.2.2

def Ready (r : Request) (x : State) :=
  TailCost.Valid r.c.cfg x.2.1 ∧ x.2.2 = ticks r.c x.2.1

-- This is a big-step relation over the two exits of a single decoded lap.
-- It takes no clock, bound or order assumption.
inductive Runs (e : Sem) (p : Ops) (r : Request) : State → BodyReply → Prop
  | stop {x v} : Step e p r x = .inl v → Runs e p r x v
  | next {x y v} : Step e p r x = .inr y → Runs e p r y v → Runs e p r x v

theorem unique {e p r x v w} (a : Runs e p r x v) (b : Runs e p r x w) : v = w := by
  induction a with
  | stop h =>
    cases b with
    | stop h' => rw [h] at h'; exact Sum.inl.inj h'
    | next h' _ => rw [h] at h'; contradiction
  | next h _ ih =>
    cases b with
    | stop h' => rw [h] at h'; contradiction
    | next h' t =>
      rw [h] at h'
      cases Sum.inr.inj h'
      exact ih t

attribute [local irreducible] block prefixImpl

theorem edgeFacts {r : Request} {x : State} {z : Store}
    (h : Ready r x) (paid : Spent r.c.cfg x.2.1 z) :
    0 ≤ ticks r.c z ∧ ticks r.c z < x.2.2 := by
  have dec : ticks r.c z < ticks r.c x.2.1 :=
    Clock.strictDecrease _ _ _ _ _ h.1 paid.1 paid.2.1.1 paid.2.1.2 paid.2.2
  have low : 4 ≤ (ticks r.c z).toInt := (Clock.remBounds _ _ _ paid.1).1
  rw [h.2]
  exact ⟨Int64.le_iff_toInt_le.mpr (Int.le_trans (by decide : (0 : W).toInt ≤ 4) low),dec⟩

theorem backEdge {p : Ops} (safe : Safe p) {e r x y}
    (ready : Ready r x) (h : Step e p r x = .inr y) :
    Ready r y ∧ y.1.previous = x.1.pc ∧ y.1.start = 0 ∧ 0 ≤ y.2.2 ∧ y.2.2 < x.2.2 := by
  unfold Step at h
  rw [lapExact] at h
  unfold lapSpec at h
  dsimp only at h
  split at h
  · cases h
  split at h
  · cases h
  rename_i out z ok
  split at h
  · cases h
  have paid := blockSpent safe _ _ _ _ _ _ _ _ _ _ _ ready.1 ok
  have yIs := Sum.inr.inj h
  rw [← yIs]
  unfold Ready
  dsimp only
  exact ⟨⟨paid.1,rfl⟩,rfl,rfl,edgeFacts ready paid⟩

theorem oneLap (e p r k) (x : State) :
    loop e p r (k+1) x.2.1 x.1 =
      match Step e p r x with
      | .inl v => some v
      | .inr y => loop e p r k y.2.1 y.1 := by
  rw [loop, Step, lapExact]
  unfold lapSpec
  dsimp only
  split
  · rfl
  cases block e p (r.fuel-1) x.2.1 r.c r.node r.blocks r.dom
      ⟨r.area,r.args,r.result,x.1.params,x.1.slots,x.1.pc⟩ r.m x.1 with
  | inl err => rfl
  | inr pair =>
    rcases pair with ⟨out,z⟩
    dsimp only
    cases h : out.1 <;> rfl

theorem total {p : Ops} (safe : Safe p) (e : Sem) (r : Request) (k : Nat) (x : State)
    (ready : Ready r x) (room : x.2.2.toInt ≤ k) :
    ∃ v, Runs e p r x v ∧ loop e p r k x.2.1 x.1 = some v := by
  induction k generalizing x with
  | zero =>
    have h : 4 ≤ (ticks r.c x.2.1).toInt := (Clock.remBounds _ _ _ ready.1).1
    rw [ready.2] at room
    omega
  | succ k ih =>
    rw [oneLap]
    cases h : Step e p r x with
    | inl v => exact ⟨v,.stop h,rfl⟩
    | inr y =>
      obtain ⟨valid,_,_,_,decrease⟩ := backEdge safe ready h
      have lt := Int64.lt_iff_toInt_lt.mp decrease
      obtain ⟨v,done,eq⟩ := ih y valid (by omega)
      exact ⟨v,.next h done,eq⟩

theorem runExact {p : Ops} (safe : Safe p) (e : Sem) (r : Request) (s : Store) (start : Start) (v : BodyReply)
    (before : TailCost.Valid r.c.cfg s) :
    Runs e p r (beginImpl r s start) v ↔
      run e p r.fuel s r.c r.node r.blocks r.dom r.area r.args r.result r.m start r.tail = v := by
  rw [beginExact]
  let x := beginSpec r s start
  have ready : Ready r x := by
    unfold Ready x beginSpec
    dsimp only
    exact ⟨before,rfl⟩
  obtain ⟨out,done,eq⟩ := total safe e r x.2.2.toInt.toNat x ready (Int.self_le_toNat x.2.2.toInt)
  have res : run e p r.fuel s r.c r.node r.blocks r.dom r.area r.args r.result r.m start r.tail = out := by
    unfold run
    change (evaluate e p r s start).getD _ = _
    unfold evaluate
    unfold x beginSpec at eq
    dsimp only at eq
    rw [eq]
    rfl
  rw [res]
  exact ⟨fun h => unique done h,fun h => h ▸ done⟩

-- Instantiate all child calls with the unique recursive solution.
theorem simulation (a : Parameters) (r : Request) (s : Store) (start : Start) (v : BodyReply)
    (before : TailCost.Valid r.c.cfg s) :
    let p := link a (DepthVM.closed a)
    Runs a.sem p r (beginImpl r s start) v ↔
      run a.sem p r.fuel s r.c r.node r.blocks r.dom r.area r.args r.result r.m start r.tail = v :=
  runExact (linked a (everyDepth a (2^64))) a.sem r s start v before

end LoopImage
