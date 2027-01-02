abbrev Byte := BitVec 8
def pack (a b c d : Byte) : W :=
  (((a.zeroExtend 64) <<< 24) ||| ((b.zeroExtend 64) <<< 16)) |||
  (((c.zeroExtend 64) <<< 8) ||| d.zeroExtend 64)
theorem digits (a b c d : Byte) :
    pack a b c d = (a ++ b ++ c ++ d).zeroExtend 64 := by
  unfold pack
  apply BitVec.eq_of_getLsbD_eq
  intro i hi
  simp only [BitVec.getLsbD_or, BitVec.getLsbD_shiftLeft, BitVec.zeroExtend, BitVec.getLsbD_setWidth, BitVec.getLsbD_append]
  split <;> try split
  all_goals try split
  all_goals simp (disch := omega) only [Nat.sub_sub, BitVec.getLsbD_of_ge, decide_eq_true, decide_eq_false, Bool.not_false, Bool.not_true, Bool.true_and, Bool.false_and, Bool.or_false, Bool.false_or]
theorem exactTargets (x : W) :
    (BitVec.sle 1 x && BitVec.sle x 3) = true ↔ x = 1 ∨ x = 2 ∨ x = 3 := by
  simp only [BitVec.sle_eq_decide, Bool.and_eq_true, decide_eq_true_eq, ← BitVec.toInt_inj]
  change 1 ≤ x.toInt ∧ x.toInt ≤ 3 ↔ x.toInt = 1 ∨ x.toInt = 2 ∨ x.toInt = 3
  omega

def padded (xs : Octets) (pos : W) : Byte := (readAt xs pos).getD 0

theorem paddedRead (xs : Octets) (pos : W) :
    bin_byte_u xs pos = (padded xs pos).zeroExtend 64 := by
  unfold bin_byte_u octet padded
  cases readAt xs pos <;> rfl

theorem bigEndian (xs : Octets) (pos : W) :
    bin_read_u32_be_u xs pos =
      (padded xs pos ++ padded xs (pos + 1) ++ padded xs (pos + 2) ++
        padded xs (pos + 3)).zeroExtend 64 := by
  unfold bin_read_u32_be_u
  simp only [paddedRead]
  exact digits _ _ _ _

theorem destinations (tag : W) (arg : W × W) (edges : List (W × List (W × W))) (s : String) :
    check_term_targets (tag, arg, edges, s) =
      if tag = 1 ∨ tag = 2 ∨ tag = 3 then edges else [] := by
  simp only [check_term_targets, exactTargets]
