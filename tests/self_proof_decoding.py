"""Result tests for bounded signed and unsigned base-128 readers on all typed inputs."""
from self_proof_dispatch import PRELUDE, check_suite, projection, replay
from guarantees import require
from self_proof_results import ident
from self_proof_traversals import WALK

PINS = {
    "bin.read_uleb128": "4be45599a38a9ed46c9f2819d510d2ce96f03d7d31f39c06206ab11912a714c8",
    "bin.read_sleb64": "3b0bc574e1f4f2f7a743dcdfe1ae36b62b27866abd09896b1e9a07d8416e4e3c",
}
SPEC = {
    "bin.read_uleb128": ("unsigned", 'b"8101" 0', '(ok (+ S Pair) (tup 129 2))', (25, 3, 6), 5),
    "bin.read_sleb64": ("signed", 'b"9bF159" 0', '(ok (+ S Pair) (tup -624485 3))', (22, 3, 6), 10),
}

READERS = """
abbrev Response := Sum String (W × W)
abbrev ByteReader := Octets → W → Response
abbrev Consume := W → W × W → Sum Response (W × (W × W))

def consume (byte : ByteReader) (src : Octets) (signed : Bool) : Consume :=
  fun pos state =>
    let value := state.1
    let shift := state.2
    match byte src pos with
    | .inl e => .inl (.inl e)
    | .inr r =>
      let b := r.1
      let invalid := if signed then shift == 63 && (b != 0 && b != 127)
                     else shift == 28 && (b &&& 240) != 0
      if invalid then
        .inl (.inl (if signed then "E_MODULE_DECODE: sleb64 overflow"
                    else "E_MODULE_DECODE: uleb128 overflow"))
      else
        let bits := value ||| ((b &&& 127) <<< (shift.toNat % 64))
        let width := shift + 7
        if (b &&& 128) == 0 then
          let extended := if width.slt 64 && (b &&& 64) != 0 then
                            bits ||| ((-1 : W) <<< (width.toNat % 64))
                          else bits
          .inl (.inr ((if signed then extended else bits), r.2))
        else .inr (r.2,(bits,width))

def ended (signed : Bool) : Response :=
  if signed then .inl "E_MODULE_DECODE: unterminated sleb64" else .inl "E_MODULE_DECODE: unterminated uleb128"

def readGroups (advance : Consume) (last : Response) : Nat → W → W × W → Response
  | 0, _, _ => last
  | n+1, pos, s => match advance pos s with
    | .inl r => r
    | .inr t => readGroups advance last n t.1 t.2

abbrev Machine := W → W × W → W → Sum Response (W × (W × W) × W)

def roundOf (advance : Consume) (last : Response) : Machine := fun i s fuel =>
  if fuel.sle 0 then .inl last else
    match advance i s with
    | .inl r => .inl r
    | .inr t => .inr (t.1,t.2,fuel-1)

theorem countdown (advance : Consume) (last : Response) (body : Machine)
    (fuel : Nat) (pos : W) (s : W × W) (bound : fuel ≤ 10)
    (valid : ∀ i state rank, body i state rank = roundOf advance last i state rank) :
    walk body (fuel + 1) pos s (BitVec.ofNat 64 fuel) = some (readGroups advance last fuel pos s) := by
  induction fuel generalizing pos s with
  | zero =>
    rw [walk,valid]
    rfl
  | succ n ih =>
    have exactN : (BitVec.ofNat 64 (n+1)).toNat = n+1 := by
      rw [BitVec.toNat_ofNat, Nat.mod_eq_of_lt]; omega
    have posN : ¬(BitVec.ofNat 64 (n+1)).sle 0 := by
      rw [BitVec.sle_eq_decide, BitVec.toInt_eq_toNat_of_lt (by omega), exactN]
      simp
    have dec : BitVec.ofNat 64 (n+1) - 1 = BitVec.ofNat 64 n := by
      rw [BitVec.ofNat_add]
      change BitVec.ofNat 64 n + 1 - 1 = _
      exact BitVec.add_sub_cancel _ _
    rw [walk, valid, readGroups]
    simp only [roundOf, ite_eq_right posN, dec]
    cases h : advance pos s with
    | inl r => rfl
    | inr t => exact ih t.1 t.2 (by omega)
"""


def kernel_test(root, nodes):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    lines = [PRELUDE, WALK, READERS]
    claims = {"countdown"}
    for name, (claim, _, _, _, bound) in SPEC.items():
        body, dependencies = projection(nodes[name], refs, (1, bound))
        reader, = dependencies
        require(reader["bind"] == "bin.read_u8", reader["bind"])
        flag = "true" if claim == "signed" else "false"
        lines.append(f"""def observed_{ident(name)} (bin_read_u8 : ByteReader) (x0 : Octets) (x1 : W) : Option Response :=
  {body}

theorem {claim} (byte : ByteReader) (src : Octets) (pos : W) :
    observed_{ident(name)} byte src pos =
    some (readGroups (consume byte src {flag}) (ended {flag}) {bound} pos (0,0)) := by
  unfold observed_{ident(name)}
  apply countdown
  · decide
  · intro i state rank
    cases h : byte src i <;>
      simp only [roundOf, consume, ended, h, Bool.false_eq_true, ite_false, ite_true]
    all_goals repeat' first | rfl | split
""")
        claims.add(claim)
    lines.extend("#print axioms " + n for n in sorted(claims))
    return replay(root, "ReadGroups", lines, claims, "bounded_group_decoding_over_shared_byte_reader_and_word_operations")


def check_decoding(cli, guest, root, module, lean):
    return check_suite(cli, guest, root, module, lean, SPEC, PINS, kernel_test, "readgroups", __file__)
