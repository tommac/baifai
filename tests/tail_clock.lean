import Std

namespace Clock

-- Projected inputs are VmCfg.4, VmSt.3 and VmSt.4. Each operation below
-- has signed 64-bit operands. Int only appears in the specification and proofs.
def stepCap (cfg : Int64) : Int64 :=
  if cfg < 0 then 0
  else if cfg > 200000000000000000 then 200000000000000000 else cfg

def contractCap (cfg : Int64) : Int64 :=
  let scaled := stepCap cfg * 8
  if scaled < 500000 then 500000 else scaled

def posOr0 (x : Int64) : Int64 := if x < 0 then 0 else x

def remTicks (cfg steps contracts : Int64) : Int64 :=
  posOr0 (((stepCap cfg + contractCap cfg) + 4) - (steps + contracts))

def Bounded (cfg steps contracts : Int64) : Prop :=
  0 ≤ steps.toInt ∧ steps.toInt ≤ (stepCap cfg).toInt ∧
  0 ≤ contracts.toInt ∧ contracts.toInt ≤ (contractCap cfg).toInt

theorem stepExact (cfg : Int64) :
    (stepCap cfg).toInt = max 0 (min cfg.toInt 200000000000000000) := by
  unfold stepCap
  have z : (0 : Int64).toInt = 0 := by decide +kernel
  have m : (200000000000000000 : Int64).toInt = 200000000000000000 := by decide +kernel
  simp only [GT.gt, Int64.lt_iff_toInt_lt, z, m]
  split <;> first | omega | split <;> omega

theorem stepBounds (cfg : Int64) :
    0 ≤ (stepCap cfg).toInt ∧ (stepCap cfg).toInt ≤ 200000000000000000 := by
  rw [stepExact]
  omega

private theorem noWrap {n : Int} (lo : 0 ≤ n) (hi : n ≤ 1800000000000000004) :
    n.bmod (2 ^ 64) = n := by
  apply Int.bmod_eq_of_le <;> omega

theorem scaleExact (cfg : Int64) :
    (stepCap cfg * 8).toInt = (stepCap cfg).toInt * 8 := by
  have h := stepBounds cfg
  rw [Int64.toInt_mul, show (8 : Int64).toInt = 8 by decide +kernel]
  exact noWrap (by omega) (by omega)

theorem contractExact (cfg : Int64) :
    (contractCap cfg).toInt = max 500000 ((stepCap cfg).toInt * 8) := by
  unfold contractCap
  have exactScale := scaleExact cfg
  have k : (500000 : Int64).toInt = 500000 := by decide +kernel
  simp only [Int64.lt_iff_toInt_lt, scaleExact, k]
  split <;> omega

theorem contractBounds (cfg : Int64) :
    500000 ≤ (contractCap cfg).toInt ∧ (contractCap cfg).toInt ≤ 1600000000000000000 := by
  have h := stepBounds cfg
  rw [contractExact]
  omega

-- All four intermediate signed arithmetic results coincide with mathematical
-- integers. In particular, no wrap followed by clamping to zero is possible.
theorem intermediates (cfg s c : Int64) (h : Bounded cfg s c) :
    (stepCap cfg + contractCap cfg).toInt = (stepCap cfg).toInt + (contractCap cfg).toInt ∧
    (stepCap cfg + contractCap cfg + 4).toInt = (stepCap cfg).toInt + (contractCap cfg).toInt + 4 ∧
    (s + c).toInt = s.toInt + c.toInt ∧
    ((stepCap cfg + contractCap cfg + 4) - (s + c)).toInt =
      (stepCap cfg).toInt + (contractCap cfg).toInt + 4 - (s.toInt + c.toInt) := by
  have a := stepBounds cfg
  have b := contractBounds cfg
  unfold Bounded at h
  have caps : (stepCap cfg + contractCap cfg).toInt = (stepCap cfg).toInt + (contractCap cfg).toInt := by
    rw [Int64.toInt_add]
    exact noWrap (by omega) (by omega)
  have total : (stepCap cfg + contractCap cfg + 4).toInt =
      (stepCap cfg).toInt + (contractCap cfg).toInt + 4 := by
    rw [Int64.toInt_add, caps, show (4 : Int64).toInt = 4 by decide +kernel]
    exact noWrap (by omega) (by omega)
  have used : (s + c).toInt = s.toInt + c.toInt := by
    rw [Int64.toInt_add]
    exact noWrap (by omega) (by omega)
  refine ⟨caps, total, used, ?_⟩
  rw [Int64.toInt_sub, total, used]
  exact noWrap (by omega) (by omega)

theorem remExact (cfg s c : Int64) (h : Bounded cfg s c) :
    (remTicks cfg s c).toInt =
      (stepCap cfg).toInt + (contractCap cfg).toInt + 4 - (s.toInt + c.toInt) := by
  have exactSub := (intermediates cfg s c h).2.2.2
  unfold Bounded at h
  unfold remTicks posOr0
  have live : ¬ ((stepCap cfg + contractCap cfg + 4) - (s + c) < 0) := by
    rw [Int64.lt_iff_toInt_lt, exactSub, show (0 : Int64).toInt = 0 by decide +kernel]
    omega
  rw [ite_eq_right live, exactSub]

theorem remBounds (cfg s c : Int64) (h : Bounded cfg s c) :
    4 ≤ (remTicks cfg s c).toInt ∧ (remTicks cfg s c).toInt ≤ 1800000000000000004 := by
  have a := stepBounds cfg
  have b := contractBounds cfg
  rw [remExact _ _ _ h]
  unfold Bounded at h
  omega

-- The configuration is unchanged and neither counter moves backward. These
-- are obligations on a continuing vm_turn, not postulates about arbitrary runs.
theorem strictDecrease (cfg s c s' c' : Int64)
    (before : Bounded cfg s c) (after : Bounded cfg s' c')
    (noBackSteps : s.toInt ≤ s'.toInt) (noBackContracts : c.toInt ≤ c'.toInt)
    (advanced : s.toInt < s'.toInt ∨ c.toInt < c'.toInt) :
    remTicks cfg s' c' < remTicks cfg s c := by
  rw [Int64.lt_iff_toInt_lt, remExact _ _ _ after, remExact _ _ _ before]
  omega

-- A positive charge may apply to either counter or both. Check available
-- room before adding. Testing the wrapped result would lose this guarantee.
theorem charge (cfg s c ds dc : Int64) (before : Bounded cfg s c)
    (steps : 0 ≤ ds.toInt) (contracts : 0 ≤ dc.toInt)
    (progress : 0 < ds.toInt + dc.toInt)
    (stepRoom : ds.toInt ≤ (stepCap cfg).toInt - s.toInt)
    (contractRoom : dc.toInt ≤ (contractCap cfg).toInt - c.toInt) :
    (s + ds).toInt = s.toInt + ds.toInt ∧
    (c + dc).toInt = c.toInt + dc.toInt ∧
    Bounded cfg (s + ds) (c + dc) ∧
    (remTicks cfg (s + ds) (c + dc)).toInt =
      (remTicks cfg s c).toInt - (ds.toInt + dc.toInt) ∧
    remTicks cfg (s + ds) (c + dc) < remTicks cfg s c := by
  have a := stepBounds cfg
  have b := contractBounds cfg
  have start := before
  unfold Bounded at start
  have stepAdd : (s + ds).toInt = s.toInt + ds.toInt := by
    rw [Int64.toInt_add]
    exact noWrap (by omega) (by omega)
  have contractAdd : (c + dc).toInt = c.toInt + dc.toInt := by
    rw [Int64.toInt_add]
    exact noWrap (by omega) (by omega)
  have after : Bounded cfg (s + ds) (c + dc) := by
    unfold Bounded
    omega
  refine ⟨stepAdd, contractAdd, after, ?_, ?_⟩
  · rw [remExact _ _ _ after, remExact _ _ _ before]
    omega
  · exact strictDecrease _ _ _ _ _ before after (by omega) (by omega) (by omega)

example : stepCap (-9223372036854775808) = 0 := by decide +kernel
example : contractCap 62499 = 500000 := by decide +kernel
example : contractCap 62501 = 500008 := by decide +kernel
example : remTicks 9223372036854775807 0 0 = 1800000000000000004 := by decide +kernel
example : remTicks 9223372036854775807 200000000000000000 1600000000000000000 = 4 :=
  by decide +kernel

#print axioms stepExact
#print axioms scaleExact
#print axioms contractExact
#print axioms intermediates
#print axioms remExact
#print axioms remBounds
#print axioms strictDecrease
#print axioms charge
end Clock
