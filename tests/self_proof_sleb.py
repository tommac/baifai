"""Check signed LEB128 against the canonical integer decomposition and inverse."""
from copy import deepcopy

from guarantees import require
from self_proof_dispatch import PRELUDE, check_suite, projection, replay
from self_proof_traversals import WALK

NAME = "bin.sleb64"
PINS = {NAME: "4ae83db04bdc7f980e7b091a86ac90eb9d26379b5ecb95a1ff1eb481231d7d85"}
U8 = "490121cf9c89521841a94fc8f50c11fed517296459673909611d7dadd5ae4de3"
CASES = {NAME: ("encodeSigned", "-624485", 'b"9bf159"', (16, 3, 0))}

SIGNED = """
def last (x : Int) : Prop := -64 ≤ x ∧ x < 64
instance (x : Int) : Decidable (last x) := by unfold last; infer_instance
def low (x : Int) := (x % 128).toNat

def groups (x : Int) : Octets :=
  if last x then [BitVec.ofNat 8 (low x)]
  else BitVec.ofNat 8 (low x + 128) :: groups (x/128)
termination_by x.natAbs
decreasing_by unfold last at *; omega

def stop (x : W) : Bool :=
  let mark := (x &&& 127) &&& 64
  (arithmeticShift x == 0 && mark == 0) || (arithmeticShift x == -1 && mark != 0)

def stage (x : W) (s : Octets) (k : W) : Sum Octets (W × Octets × W) :=
  if stop x then .inl (s ++ bin_u8 (x &&& 127))
  else .inr (arithmeticShift x, s ++ bin_u8 ((x &&& 127) ||| 128), k-1)

theorem lowSeven (x : W) : (x &&& 127).toNat = low x.toInt := by
  rw [BitVec.toNat_and, show (127 : W).toNat = 2^7-1 by decide, Nat.and_two_pow_sub_one_eq_mod]
  unfold low
  have eq := congrArg BitVec.toNat (BitVec.ofInt_toInt (x:=x))
  rw [BitVec.toNat_ofInt] at eq
  omega

theorem terminal (x : W) : stop x = true ↔ last x.toInt := by
  have sign : (x &&& 127) &&& 64 = 0 ↔ low x.toInt < 64 := by
    have h : ∀ v : Fin 128, v.val &&& 64 = 0 ↔ v.val < 64 := by decide +kernel
    rw [← BitVec.toNat_inj, BitVec.toNat_and, lowSeven]
    exact h ⟨low x.toInt, by unfold low; omega⟩
  have z : arithmeticShift x = 0 ↔ x.toInt / 128 = 0 := by
    rw [← BitVec.toInt_inj, arithmeticShift, BitVec.toInt_sshiftRight, Int.shiftRight_eq_div_pow]
    rfl
  have m : arithmeticShift x = -1 ↔ x.toInt / 128 = -1 := by
    rw [← BitVec.toInt_inj, arithmeticShift, BitVec.toInt_sshiftRight, Int.shiftRight_eq_div_pow]
    rfl
  simp only [stop, Bool.or_eq_true, Bool.and_eq_true, beq_iff_eq, bne_iff_ne, Ne, sign,z,m,low,last]
  omega

theorem lastByte (x : W) : bin_u8 (x &&& 127) = [BitVec.ofNat 8 (low x.toInt)] := by
  unfold bin_u8
  congr 1
  apply BitVec.eq_of_toNat_eq
  rw [BitVec.toNat_setWidth, lowSeven, BitVec.toNat_ofNat]

theorem nextByte (x : W) : bin_u8 ((x &&& 127) ||| 128) = [BitVec.ofNat 8 (low x.toInt + 128)] := by
  unfold bin_u8
  congr 1
  apply BitVec.eq_of_toNat_eq
  rw [BitVec.toNat_setWidth,BitVec.toNat_or, lowSeven, BitVec.toNat_ofNat,
      show (128 : W).toNat = 2^7 by decide, Nat.or_two_pow_eq_add_of_lt (by unfold low; omega)]

theorem groupsFit (fuel : Nat) (x rank : W) (s : Octets)
    (lo : -(64 * 128^fuel) ≤ x.toInt) (hi : x.toInt < 64 * 128^fuel) :
    walk stage (fuel+4) x s rank = some (s ++ groups x.toInt) ∧ (groups x.toInt).length ≤ fuel+1 := by
  induction fuel generalizing x rank s with
  | zero =>
    have h : last x.toInt := by unfold last; simpa using And.intro lo hi
    rw [walk, stage, groups, ite_eq_left h, ite_eq_left ((terminal x).mpr h), lastByte]
    exact ⟨rfl,by simp⟩
  | succ fuel ih =>
    rw [walk, stage, groups]
    by_cases h : last x.toInt
    · rw [ite_eq_left h, ite_eq_left ((terminal x).mpr h), lastByte]
      exact ⟨rfl,by simp⟩
    have next : (arithmeticShift x).toInt = x.toInt / 128 := by
      rw [arithmeticShift, BitVec.toInt_sshiftRight, Int.shiftRight_eq_div_pow]
      rfl
    rw [ite_eq_right h, ite_eq_right (mt (terminal x).mp h), nextByte]
    rw [Int.pow_succ] at lo hi
    obtain ⟨eq,sz⟩ := ih (arithmeticShift x) (rank-1) (s ++ [BitVec.ofNat 8 (low x.toInt+128)])
      (by rw [next]; omega) (by rw [next]; omega)
    rw [next,List.append_assoc] at eq
    rw [next] at sz
    exact ⟨eq,by simp; omega⟩

theorem encodeSigned (x : W) :
    observed x = some (groups x.toInt) ∧ (groups x.toInt).length ≤ 10 := by
  have := BitVec.toInt_lt (x:=x)
  have := BitVec.le_toInt x
  exact groupsFit 9 x 12 [] (by omega) (by omega)

-- A mathematical inverse. This does not assume any guest decoding routine.
def interpret : Octets → Int
  | [] => 0
  | b::bs => if b.toNat < 64 then b.toNat
             else if b.toNat < 128 then (b.toNat : Int) - 128
             else ((b.toNat : Int) - 128) + 128 * interpret bs

theorem decodeSigned (x : Int) : interpret (groups x) = x := by
  rw [groups]
  split
  · rename_i h
    unfold last at h
    rw [interpret, BitVec.toNat_ofNat]
    unfold low
    split <;> (try split) <;> omega
  · rw [interpret, BitVec.toNat_ofNat, decodeSigned (x/128)]
    unfold low
    split <;> (try split) <;> omega
termination_by x.natAbs
decreasing_by unfold last at *; omega

theorem signedRoundTrip (x : W) : (observed x).map interpret = some x.toInt := by
  rw [(encodeSigned x).1,Option.map_some,decodeSigned]
"""


def kernel_test(root, nodes):
    fn = deepcopy(nodes[NAME])
    shift, = [i for b in fn["body"]["b"] for i in b["i"] if i[1] == "shr"]
    require(shift == [5, "shr", "%1", 7], "changed signed right shift")
    # The shared translator covers logical shifts. Represent this single
    # additional opcode as an application of the exact signed operation below.
    shift[1:] = ["call", "shift", "%1"]
    refs = {"#" + U8: nodes["bin.u8"], "shift": dict(bind="arithmeticShift", **{"in": ["i64"], "out": "i64"})}
    body, deps = projection(fn, refs, (1, 12))
    require({d["bind"] for d in deps} == {"bin.u8", "arithmeticShift"}, "lost signed encoding calls")
    lines = [PRELUDE, WALK.split("def positions")[0],
             "def arithmeticShift (x : W) := x.sshiftRight 7",
             "def bin_u8 (x : W) : Octets := [x.setWidth 8]",
             f"def observed (x0 : W) : Option Octets := {body}", SIGNED]
    claims = {"lowSeven", "terminal", "lastByte", "nextByte", "groupsFit", "encodeSigned",
              "decodeSigned", "signedRoundTrip"}
    lines.extend("#print axioms " + n for n in sorted(claims))
    return replay(root, "SignedGroups", lines, claims, "inspected_signed_shift_and_low_byte_semantics")


def check_sleb(cli, guest, root, module, lean, closure):
    require("bin.u8" in closure["proved_functions"] and module["aliases"]["bin.u8"] == "#" + U8,
            "missing signed encoding low-byte dependency")
    return check_suite(cli, guest, root, module, lean, CASES, PINS, kernel_test, "sleb", __file__, closure)
