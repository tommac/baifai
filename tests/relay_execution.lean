/- Successful execution of the strict artifact with enabled contracts,
   authorized integer output and sufficient output space. State contains
   mathematical counts. We bound their signed representation separately. -/
namespace RelayExecution
open LoadedEffects
set_option linter.unusedVariables false
abbrev W := Int64

structure State where
  output : List Int
  steps : Nat
  contracts : Nat

abbrev Answer := Option (W × State)
abbrev Call := W → W → State → Answer

def step (s : State) := {s with steps := s.steps+1}
def contract (s : State) := {s with contracts := s.contracts+1}
def emit (s : State) (v : W) := {s with output := s.output ++ [v.toInt]}
def checkedSub (x y : W) : Option W :=
  if -(2^63) ≤ x.toInt - y.toInt ∧ x.toInt - y.toInt < 2^63 then some (x-y) else none

-- REGIONS

theorem relayPreExact (x v : W) (s : State) :
    relayPre x v s = (decide (x ≥ 0), {s with contracts := s.contracts+2}) := by rfl

theorem relayDecExact (x v : W) (s : State) :
    relayDec x v s = (x, {s with contracts := s.contracts+1}) := by rfl

theorem relayPostExact (x v r : W) (s : State) :
    relayPost x v r s = (decide (r = v), {s with contracts := s.contracts+2}) := by rfl

theorem callerPreExact (x v : W) (s : State) :
    callerPre x v s = (decide (x ≥ 0), {s with contracts := s.contracts+2}) := by rfl

theorem callerPostExact (x v r : W) (s : State) :
    callerPost x v r s = (decide (r = v), {s with contracts := s.contracts+2}) := by rfl

theorem relayBodyExact (child : Call) (x v : W) (s : State) :
    relayBody child x v s =
      if decide (x ≤ 0) then some (v,{s with steps := s.steps+5})
      else
        match checkedSub x 1 with
        | none => none
        | some k =>
          match child k v {s with steps := s.steps+5, output := s.output ++ [x.toInt]} with
          | none => none
          | some (r,z) => some (r,{z with steps := z.steps+3}) := by rfl

theorem callerBodyExact (child : Call) (x v : W) (s : State) :
    callerBody child x v s =
      match child x v {s with steps := s.steps+1} with
      | none => none
      | some (r,z) => some (r,{z with steps := z.steps+2, output := z.output ++ [r.toInt]}) := by rfl

def admitted (prior : Option W) (rank : W) : Bool :=
  match prior with
  | none => true
  | some p => decide (0 ≤ rank ∧ rank < p)

-- Depth counts logical calls. Each ordinary or self call evaluates its
-- callee at one less depth. The child runs between the call and its suffix.
def relayRun : Nat → Option W → Call
  | 0, _ => fun _ _ _ => none
  | d+1, prior => fun x v s =>
    let (ok, s) := relayPre x v s
    if ok then
      let (rank, s) := relayDec x v s
      if admitted prior rank then
        match relayBody (relayRun d (some rank)) x v s with
        | none => none
        | some (r, s) =>
          let (met, s) := relayPost x v r s
          if met then some (r,s) else none
      else none
    else none

def callerRun : Nat → Call
  | 0 => fun _ _ _ => none
  | d+1 => fun x v s =>
    let (ok,s) := callerPre x v s
    if ok then
      match callerBody (relayRun d none) x v s with
      | none => none
      | some (r,s) =>
        let (met,s) := callerPost x v r s
        if met then some (r,s) else none
    else none

def word (n : Nat) := Int64.ofInt n

theorem signed (n : Nat) (fit : n < 2^63) : (word n).toInt = n := by
  apply Int64.toInt_ofInt_of_le <;> omega

theorem decrement (n : Nat) (fit : n+1 < 2^63) :
    checkedSub (word (n+1)) 1 = some (word n) := by
  have one : (1 : W).toInt = 1 := by rfl
  have k := signed _ fit
  have t := signed n (by omega)
  unfold checkedSub
  rw [ite_eq_left (by omega), Option.some.injEq, ← Int64.toInt_inj]
  rw [Int64.toInt_sub, Int.bmod_eq_of_le] <;> omega

theorem nonnegative (n : Nat) (fit : n < 2^63) : word n ≥ 0 := by
  rw [GE.ge, Int64.le_iff_toInt_le, signed n fit, show (0 : W).toInt = 0 by rfl]
  omega

theorem relayRunExact (n : Nat) (v : W) (d : Nat) (prior : Option W) (s : State)
    (fit : n < 2^63) (room : n < d) (rank : admitted prior (word n) = true) :
    relayRun d prior (word n) v s =
      some (v,⟨s.output ++ countdown n,s.steps+(8*n+5),s.contracts+(5*n+5)⟩) := by
  induction n generalizing d prior s with
  | zero =>
    cases d with
    | zero => omega
    | succ d =>
      have base : word 0 ≤ 0 := by decide +kernel
      simp [relayRun, relayPreExact, relayDecExact, relayBodyExact, relayPostExact,
            rank, nonnegative 0 fit, base, countdown]
  | succ n ih =>
    cases d with
    | zero => omega
    | succ d =>
      have k := signed _ fit
      have smaller := signed n (by omega)
      have pos : ¬ word (n+1) ≤ 0 := by
        rw [Int64.le_iff_toInt_le, show (0 : W).toInt = 0 by rfl]
        omega
      have decrease : admitted (some (word (n+1))) (word n) = true := by
        simp only [admitted, decide_eq_true_eq, Int64.le_iff_toInt_le,
          Int64.lt_iff_toInt_lt, show (0 : W).toInt = 0 by rfl]
        omega
      simp only [relayRun, relayPreExact, relayDecExact, relayBodyExact, rank,
        nonnegative _ fit, pos, decide_true, decide_false, ite_true, Bool.false_eq_true,
        ite_false, decrement n fit]
      rw [ih d _ _ (by omega) (by omega) decrease]
      simp [relayPostExact, k, countdown, List.append_assoc, State.mk.injEq] <;> omega

theorem callerRunExact (n : Nat) (v : W) (d : Nat) (s : State)
    (fit : n < 2^63) (room : n+1 < d) :
    callerRun d (word n) v s =
      some (v,⟨s.output ++ (countdown n ++ [v.toInt]),s.steps+(8*n+8),s.contracts+(5*n+9)⟩) := by
  cases d with
  | zero => omega
  | succ d =>
    simp only [callerRun, callerPreExact, callerBodyExact, nonnegative _ fit, decide_true, ite_true]
    rw [relayRunExact n v d none _ fit (by omega) rfl]
    simp [callerPostExact, List.append_assoc, State.mk.injEq] <;> omega

def initial : State := ⟨[],0,0⟩

def observe (a : Answer) : Option Completed :=
  a.map fun (r,s) => ⟨r.toInt,s.output,s.steps,s.contracts⟩

theorem relayBridge (n : Nat) (v : W) (d : Nat) (fit : n < 2^63) (room : n < d) :
    observe (relayRun d none (word n) v initial) = some (relay v.toInt n) := by
  rw [relayRunExact n v d none initial fit room rfl, relayCosts]
  simp [initial, observe]

theorem callerBridge (n : Nat) (v : W) (d : Nat) (fit : n < 2^63) (room : n+1 < d) :
    observe (callerRun d (word n) v initial) = some (caller n v.toInt) := by
  rw [callerRunExact n v d initial fit room, callerCosts]
  simp [initial, observe]

theorem relayShallow (n : Nat) (v : W) (d : Nat) (prior : Option W) (s : State)
    (fit : n < 2^63) (short : d ≤ n) : relayRun d prior (word n) v s = none := by
  induction d generalizing n prior s with
  | zero => rfl
  | succ d ih =>
    cases n with
    | zero => omega
    | succ n =>
      have k := signed _ fit
      have pos : ¬ word (n+1) ≤ 0 := by
        rw [Int64.le_iff_toInt_le, show (0 : W).toInt = 0 by rfl]
        omega
      simp only [relayRun, relayPreExact, relayDecExact, relayBodyExact,
        nonnegative _ fit, pos, decide_true, decide_false, ite_true,
        Bool.false_eq_true, ite_false, decrement n fit]
      rw [ih n _ _ (by omega) (by omega)]
      simp

theorem callerShallow (n : Nat) (v : W) (d : Nat) (s : State)
    (fit : n < 2^63) (short : d ≤ n+1) : callerRun d (word n) v s = none := by
  cases d with
  | zero => rfl
  | succ d =>
    simp only [callerRun, callerPreExact, callerBodyExact, nonnegative _ fit, decide_true, ite_true]
    rw [relayShallow n v d none _ fit (by omega)]

-- Successful traces have monotonically increasing counters. Check the total
-- for admission. This predicate deliberately forgets any partial failure trace.
def within (cap : W) (a : Answer) : Option Completed :=
  match observe a with
  | none => none
  | some z =>
    if (z.steps : Int) ≤ (Clock.stepCap cap).toInt ∧
       (z.contracts : Int) ≤ (Clock.contractCap cap).toInt then some z else none

theorem exactBoundary (n : Nat) (v cap depth : W) (fit : n < 2^63) :
    within cap (callerRun depth.toInt.toNat (word n) v initial) =
      if (n : Int)+2 ≤ depth.toInt ∧ 8*(n : Int)+8 ≤ (Clock.stepCap cap).toInt
      then some ⟨v.toInt,countdown n ++ [v.toInt],8*n+8,5*n+9⟩ else none := by
  by_cases room : n+1 < depth.toInt.toNat
  · unfold within
    rw [callerBridge n _ _ fit room, callerCosts]
    simp only [Clock.contractExact]
    split <;> split <;> first | rfl | omega
  · rw [callerShallow n _ _ _ fit (by omega), ite_eq_right (by omega)]
    rfl

-- Every prefix bounded by the exact two totals also fits the signed clock.
-- No arithmetic or limit test here converts a value to a wrapping word first.
theorem signedPrefix (n steps contracts : Nat) (cap : W)
    (paid : 8*(n : Int)+8 ≤ (Clock.stepCap cap).toInt)
    (s : steps ≤ 8*n+8) (c : contracts ≤ 5*n+9) :
    (word steps).toInt = steps ∧ (word contracts).toInt = contracts ∧
    Clock.Bounded cap (word steps) (word contracts) := by
  have maxStep := Clock.stepBounds cap
  unfold Clock.Bounded
  rw [signed steps (by omega), signed contracts (by omega), Clock.contractExact]
  omega

theorem exactCharge (n : Nat) (cap : W)
    (paid : 8*(n : Int)+8 ≤ (Clock.stepCap cap).toInt) :
    (Clock.remTicks cap (word (8*n+8)) (word (5*n+9))).toInt =
      (Clock.remTicks cap 0 0).toInt - (13*(n : Int)+17) := by
  obtain ⟨s,c,b⟩ := signedPrefix n (8*n+8) (5*n+9) cap paid (by omega) (by omega)
  have z : (0 : W).toInt = 0 := by rfl
  have initialBound : Clock.Bounded cap 0 0 := by
    have hs := Clock.stepBounds cap
    have hc := Clock.contractBounds cap
    unfold Clock.Bounded
    omega
  rw [Clock.remExact cap _ _ b, Clock.remExact cap _ _ initialBound]
  omega

end RelayExecution
