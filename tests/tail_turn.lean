
namespace Transfer
open Invocation ChainReplay
set_option maxRecDepth 8192
set_option maxHeartbeats 4000000
set_option linter.unusedVariables false

abbrev Turn := Reply ⊕ Calls

def ctx (c : Ctx) : Context :=
  ⟨c.1, config c, c.2.2.2.2.2.1, c.2.2.2.2.1, c.2.2.1, c.2.2.2.1, hidden c, verbose c⟩

def skip (e : Sem) (c : Ctx) := canSkip e (ctx c)
def body (e : Sem) (d : Dispatch) (f : W) (s : Store) (c : Ctx) :=
  bodyEntry e d f s (ctx c)
def finishBody (e : Sem) (t : Runtime) (f : W) (c : Ctx) :=
  finishImpl e t f (ctx c)

structure Ports where
  record : Store → Ctx → Node → Args → W → Store
  inst : List Nat → W → Nat
  prepare : Store → Ctx → Node → Nat → Snapped → Measure → Bool → Failure ⊕ Entry

-- TURN_EQUATIONS

def addDebt (due fee : W) : W :=
  if decide (fee > 0) then
    if decide (due > 9223372036854775807 - fee) then 9223372036854775807 else due + fee
  else if decide (fee < 0) then
    if decide (due < -9223372036854775808 - fee) then -9223372036854775808 else due + fee
  else due

def traceStart (p : Ports) (a : Entry) :=
  let c := a.2.1
  if (config c).trace then p.record a.1 c a.2.2.1 a.2.2.2.1 (depth c) else a.1

def suspend (e : Sem) (t : Runtime) (p : Ports) (s : Calls) (detail : Bool)
    (u : Suspension) : Turn :=
  let c := s.1.2.1
  let n := s.1.2.2.1
  let snap := u.2.1
  let i := u.2.2.1
  let inst := p.inst (t.instructions (t.blocks n) snap.pc) i
  let save := detail || (!skip e c n && n.regions.ensures != .inl ())
  match p.prepare u.1 c n inst snap u.2.2.2.2 save with
  | .inl err => .inl (.inl err)
  | .inr next =>
    if save then .inr (next, s.2.1 ++ [⟨ctx c,n,snap,i,s.2.2⟩],0)
    else .inr (next,s.2.1,addDebt s.2.2 u.2.2.2.1)

def turn (e : Sem) (d : Dispatch) (t : Runtime) (p : Ports)
    (f : W) (s : Calls) (detail : Bool) : Turn :=
  let a := s.1
  let c := a.2.1
  let n := a.2.2.1
  let args := a.2.2.2.1
  let pre := skip e c n && a.2.2.2.2.2
  match bodyEntry e d (f-1) (traceStart p a) (ctx c) n args a.2.2.2.2.1 pre with
  | .inl err => .inl (.inl err)
  | .inr out =>
    match out with
    | .inl done => .inl (finishImpl e t (f-1) (ctx c) n args done)
    | .inr u => suspend e t p s detail u

section
attribute [local irreducible] Int64.add Int64.sub Int64.neg Int64.lt Int64.decLt Int64.ofNat
theorem turnExact : turnImpl = turn := by rfl
end

-- The two checked subtractions cannot fault. The wrapping additions agree
-- with mathematical addition on their reachable branches, even at MIN.
theorem saturation (due fee : W) :
    (0 < fee → ((9223372036854775807 : W) - fee).toInt = 9223372036854775807 - fee.toInt) ∧
    (fee < 0 → ((-9223372036854775808 : W) - fee).toInt = -9223372036854775808 - fee.toInt) ∧
    (addDebt due fee).toInt = max (-9223372036854775808) (min 9223372036854775807 (due.toInt + fee.toInt)) := by
  have hi : (9223372036854775807 : W).toInt = 9223372036854775807 := by decide +kernel
  have lo : (-9223372036854775808 : W).toInt = -9223372036854775808 := by decide +kernel
  have zero : (0 : W).toInt = 0 := by decide +kernel
  have fl := fee.le_toInt
  have fh := fee.toInt_lt
  have dl := due.le_toInt
  have dh := due.toInt_lt
  have hp : 0 < fee → ((9223372036854775807 : W) - fee).toInt = 9223372036854775807 - fee.toInt := by
    rw [Int64.lt_iff_toInt_lt, Int64.toInt_sub, hi, zero]
    intro h
    apply Int.bmod_eq_of_le <;> omega
  have hn : fee < 0 → ((-9223372036854775808 : W) - fee).toInt = -9223372036854775808 - fee.toInt := by
    rw [Int64.lt_iff_toInt_lt, Int64.toInt_sub, lo, zero]
    intro h
    apply Int.bmod_eq_of_le <;> omega
  refine ⟨hp,hn,?_⟩
  simp only [addDebt, decide_eq_true_eq, GT.gt]
  split
  · rename_i h
    specialize hp h
    rw [Int64.lt_iff_toInt_lt,zero] at h
    split <;> rename_i htest <;> rw [Int64.lt_iff_toInt_lt,hp] at htest
    · omega
    · rw [Int64.toInt_add, Int.bmod_eq_of_le] <;> omega
  · rename_i h
    rw [Int64.lt_iff_toInt_lt,zero] at h
    split
    · rename_i h'
      specialize hn h'
      rw [Int64.lt_iff_toInt_lt,zero] at h'
      split <;> rename_i htest <;> rw [Int64.lt_iff_toInt_lt,hn] at htest
      · omega
      · rw [Int64.toInt_add, Int.bmod_eq_of_le] <;> omega
    · rename_i h'
      rw [Int64.lt_iff_toInt_lt,zero] at h'
      omega

def vm (e : Sem) (d : Dispatch) (t : Runtime) (p : Ports) : Engine :=
  ⟨turnImpl e d t p, Config.cap, Store.steps, Store.contracts⟩

def Well (s : Calls) := Clock.Bounded (config s.1.2.1).cap s.1.1.steps s.1.1.contracts

-- Requirements at the body and operand interfaces. Neither assumes a
-- successful chain, a finite stack nor a decrease of the loop variant.
structure Interface (e : Sem) (d : Dispatch) (p : Ports) : Prop where
  suspended : ∀ f (a : Entry) pre (u : Suspension),
    Clock.Bounded (config a.2.1).cap a.1.steps a.1.contracts →
    body e d f (traceStart p a) a.2.1 a.2.2.1 a.2.2.2.1 a.2.2.2.2.1 pre = .inr (.inr u) →
    Clock.Bounded (config a.2.1).cap u.1.steps u.1.contracts ∧
    a.1.steps.toInt ≤ u.1.steps.toInt ∧ a.1.contracts.toInt ≤ u.1.contracts.toInt ∧
    (a.1.steps.toInt < u.1.steps.toInt ∨ a.1.contracts.toInt < u.1.contracts.toInt)
  prepared : ∀ s c n i r m detail a, p.prepare s c n i r m detail = .inr a →
    config a.2.1 = config c ∧ a.1.steps = s.steps ∧ a.1.contracts = s.contracts

variable {e : Sem} {d : Dispatch} {t : Runtime} {p : Ports}

theorem transfer (safe : Interface e d p) {f : W} {s z : Calls} {detail : Bool}
    (before : Well s) (ok : turnImpl e d t p f s detail = .inr z) :
    Well z ∧ z.2.1.length ≤ s.2.1.length + 1 ∧
    0 ≤ left (vm e d t p) z ∧ left (vm e d t p) z < left (vm e d t p) s := by
  rw [turnExact] at ok
  unfold turn at ok
  dsimp only at ok
  split at ok
  · contradiction
  · split at ok
    · contradiction
    · rename_i u suspended
      obtain ⟨valid,steps,contracts,spent⟩ := safe.suspended _ s.1 _ u before suspended
      unfold suspend at ok
      dsimp only at ok
      split at ok
      · contradiction
      · rename_i a ha
        obtain ⟨cfg,ss,cc⟩ := safe.prepared _ _ _ _ _ _ _ _ ha
        have bound : Clock.Bounded (config a.2.1).cap a.1.steps a.1.contracts := by
          rwa [cfg,ss,cc]
        have dec : ∀ stack debt, 0 ≤ left (vm e d t p) (a,stack,debt) ∧
            left (vm e d t p) (a,stack,debt) < left (vm e d t p) s := by
          intro stack debt
          apply progress (vm e d t p) s (a,stack,debt) _ before bound
          all_goals simp only [vm, cfg, ss, cc]
          all_goals assumption
        split at ok <;> cases ok <;> exact ⟨bound,by simp,dec _ _⟩

-- Induct on remaining mathematical fuel, not on a supplied list of turns.
-- The stack can grow at most once per transfer, so the unwind index fits.
theorem boundedRun (safe : Interface e d p) (t : Runtime) (f : W) (detail : Bool)
    (k : Nat) (s : Calls) (before : Well s) (room : (left (vm e d t p) s).toInt ≤ k) :
    ∃ n z r, Path (vm e d t p) f detail n s z r ∧
      z.2.1.length ≤ s.2.1.length + k ∧ n ≤ k + 1 := by
  induction k generalizing s with
  | zero =>
    have h : 4 ≤ (left (vm e d t p) s).toInt := (Clock.remBounds _ _ _ before).1
    omega
  | succ k ih =>
    cases step : turnImpl e d t p (f-1) s detail with
    | inl r => exact ⟨1,s,r,.last step,by omega,by omega⟩
    | inr next =>
      obtain ⟨well,growth,lo,lt⟩ := transfer safe before step
      have h := Int64.lt_iff_toInt_lt.mp lt
      obtain ⟨n,z,r,path,stack,bound⟩ := ih next well (by omega)
      exact ⟨n+1,z,r,.more step lo lt path,by omega,by omega⟩

theorem allReturns (safe : Interface e d p) (t : Runtime) (missing : Done → Reply)
    (f : W) (detail : Bool) (initial : Calls) (before : Well initial)
    (empty : initial.2.1 = []) :
    ∃ n z r, n ≤ 1800000000000000005 ∧
      Path (vm e d t p) f detail n initial z r ∧
      chain (vm e d t p) t (returns e t missing) f initial detail n initial =
        some (selectRetry initial z (z.2.1.reverse.foldl (resumeOne (resumed e t) (f-1-1))
          (charge t (config z.1.2.1) z.2.2 r))) := by
  obtain ⟨n,z,r,path,stack,bound⟩ := boundedRun safe t f detail 1800000000000000004
    initial before (Clock.remBounds _ _ _ before).2
  rw [empty, List.length_nil] at stack
  exact ⟨n,z,r,bound,path,finishPath _ _ _ _ _ _ _ _ _ _ path (by omega)⟩

end Transfer
