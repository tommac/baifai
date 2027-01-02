/- The two inspected definitions form one mutual recursion group. This
   model counts logical calls. It introduces no machine clock or stack
   limit and does not assume the postconditions of recursive calls. -/
namespace PairProof
set_option autoImplicit false

abbrev W := BitVec 64
inductive Side where | left | right
inductive Action where
  | done (value : W)
  | call (callee : Side) (next payload : W)
  | overflow

def opposite : Side → Side
  | .left => .right
  | .right => .left

-- INSPECTED

def requiredLeft (n v : W) : Action :=
  if n.sle 0 then .done v
  else if n.ssubOverflow 1 then .overflow
  else .call .right (n-1) v

def requiredRight (n v : W) : Action :=
  if n.slt 1 then .done v
  else if n.ssubOverflow 1 then .overflow
  else .call .left (n-1) v

theorem leftExact : leftBody = requiredLeft := by rfl
theorem rightExact : rightBody = requiredRight := by rfl
theorem leftMeasureExact (n v : W) : leftMeasure n v = n := by rfl
theorem rightMeasureExact (n v : W) : rightMeasure n v = n := by rfl
theorem leftPostExact (n v r : W) : leftPost n v r = (r == v) := by rfl
theorem rightPostExact (n v r : W) : rightPost n v r = (r == v) := by rfl

def body : Side → W → W → Action
  | .left => leftBody
  | .right => rightBody

def measure : Side → W → W → W
  | .left => leftMeasure
  | .right => rightMeasure

def post : Side → W → W → W → Bool
  | .left => leftPost
  | .right => rightPost

theorem measureExact (s : Side) (n v : W) : measure s n v = n := by
  cases s <;> simp only [measure,leftMeasureExact,rightMeasureExact]

theorem postExact (s : Side) (n v r : W) : post s n v r = true ↔ r = v := by
  cases s <;> simp only [post,leftPostExact,rightPostExact,beq_iff_eq]

theorem decrement (n : W) (pos : 0 < n.toInt) :
    n.ssubOverflow 1 = false ∧ (n-1).toInt = n.toInt - 1 := by
  have bound := n.toInt_lt
  have one : (1 : W).toInt = 1 := by decide
  constructor
  · simp only [BitVec.ssubOverflow,one,Bool.or_eq_false_iff,decide_eq_false_iff_not]
    omega
  · rw [BitVec.toInt_sub,one,Int.bmod_eq_of_le] <;> omega

theorem turn (s : Side) (n v : W) :
    body s n v =
      if n.toInt ≤ 0 then .done v else .call (opposite s) (n-1) v := by
  have zero : (0 : W).toInt = 0 := by decide
  have one : (1 : W).toInt = 1 := by decide
  cases s <;> simp only [body,leftExact,rightExact,requiredLeft,requiredRight,
    BitVec.sle_eq_decide,BitVec.slt_eq_decide,zero,one,decide_eq_true_eq,
    show n.toInt < 1 ↔ n.toInt ≤ 0 by omega,opposite] <;>
    split <;> first | rfl | (rename_i pos; rw [(decrement n (by omega)).1]; rfl)

def descends (s t : Side) (n v k w : W) : Prop :=
  0 ≤ (measure t k w).toInt ∧ (measure t k w).toInt < (measure s n v).toInt

theorem child (s t : Side) (n v k w : W) (h : body s n v = .call t k w) :
    t = opposite s ∧ w = v ∧ descends s t n v k w ∧ k.toInt.toNat + 1 = n.toInt.toNat := by
  rw [turn] at h
  split at h
  · contradiction
  · rename_i positive
    cases h
    have eq := (decrement n (by omega)).2
    simp only [descends,measureExact]
    exact ⟨trivial, trivial, ⟨by omega, by omega⟩, by omega⟩

def alternating : Side → Nat → List Side
  | s, 0 => [s]
  | s, k+1 => s :: alternating (opposite s) k

theorem callCount (s : Side) (k : Nat) : (alternating s k).length = k+1 := by
  induction k generalizing s <;> simp [alternating, *]

abbrev Out := Option (W × List Side)

def finish (s : Side) (n v r : W) (tail : List Side) : Out :=
  if post s n v r then some (r,s::tail) else none

def run : Nat → Side → W → W → Out
  | 0, _, _, _ => none
  | fuel+1, s, n, v =>
    match body s n v with
    | .overflow => none
    | .done value => finish s n v value []
    | .call t k w =>
      if 0 ≤ (measure t k w).toInt ∧ (measure t k w).toInt < (measure s n v).toInt then
        match run fuel t k w with
        | none => none
        | some (r,trail) => finish s n v r trail
      else none

theorem callBoundary (fuel : Nat) (s : Side) (n v : W) :
    run fuel s n v =
      if n.toInt.toNat < fuel then some (v,alternating s n.toInt.toNat) else none := by
  induction fuel generalizing s n with
  | zero => simp [run]
  | succ fuel ih =>
    rw [run,turn]
    by_cases terminal : n.toInt ≤ 0
    · rw [ite_eq_left terminal,show n.toInt.toNat = 0 by omega]
      simp only [finish,postExact,alternating,Nat.zero_lt_succ,↓reduceIte]
    · have sub := (decrement n (by omega)).2
      have len : n.toInt.toNat = (n-1).toInt.toNat + 1 := by omega
      rw [ite_eq_right terminal]
      simp only [measureExact,ih,len,Nat.add_lt_add_iff_right,alternating]
      rw [ite_eq_left (by omega)]
      by_cases enough : (n-1).toInt.toNat < fuel <;>
        simp only [enough, ↓reduceIte, finish, postExact]

theorem complete (s : Side) (n v : W) :
    run (n.toInt.toNat+1) s n v = some (v,alternating s n.toInt.toNat) := by
  rw [callBoundary,ite_eq_left (Nat.lt_succ_self _)]

theorem oneShort (s : Side) (n v : W) :
    run n.toInt.toNat s n v = none := by simp [callBoundary]

-- The independent result does not rely on enabling runtime postchecks.
-- Every solution of the two body equations must return the payload.
def solves (f : Side → W → W → Option W) :=
  ∀ s n v, f s n v =
    match body s n v with
    | .overflow => none
    | .done r => some r
    | .call t k w => f t k w

theorem solution : solves (fun _ _ v => some v) := by
  intro s n v
  rw [turn]
  by_cases done : n.toInt ≤ 0 <;> simp only [done,↓reduceIte]

theorem unique (f : Side → W → W → Option W) (law : solves f)
    (s : Side) (n v : W) : f s n v = some v := by
  generalize h : n.toInt.toNat = k
  induction k generalizing s n with
  | zero => rw [law,turn,ite_eq_left (by omega)]
  | succ k ih =>
    have sub := (decrement n (by omega)).2
    rw [law,turn,ite_eq_right (by omega)]
    exact ih _ _ (by omega)

end PairProof
