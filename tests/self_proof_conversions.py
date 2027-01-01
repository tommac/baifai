"""Exact product, signed decimal, and byte-pair equations for inspected compiler SSA.

The compiler closure supplies strict safety. These result tests independently
project the typed branches, loop transitions and lookup operations. The VM
operation semantics and the low-byte result of the separately checked bin.u8
are shared with the specifications.
"""
from guarantees import require
from self_proof_dispatch import PRELUDE, check_suite, projection, replay
from self_proof_traversals import WALK

PINS = {
    "vm.checked_mul": "31a7f8d897cfa63a9283d9b08a35cb3593b889f6586d5fe0d187309086f9cf32",
    "vm.i64_to_str": "80f43318244cea254836e942718f2f470acfe2d89f1fc9cd6263458f4cf5e3b3",
    "bin.i64_to_str": "bb10e693478fc589e1c0e18d684c89e01489938977eab1ed802d887090e52358",
    "bin.hex_to_bytes": "29955f7966a5e2f6e5b699ac738c16117753cae8f5f3ca80246b3b4bf9b0e776",
}
HELPERS = {
    "bin.byte_u": "83668b6d78185615964da88eeb9da0808c949fa3dfe71e1fe18ecf97355a8787",
    "bin.hex_nibble": "148081cba581b5d83ef3b0a953c763155e407affcf1a2ff3a6f9bd1dc11676ec",
    "bin.u8": "490121cf9c89521841a94fc8f50c11fed517296459673909611d7dadd5ae4de3",
}
CASES = {
    "vm.checked_mul": ("checkedProduct", "4611686018427387904 3",
                       """(err (+ S I) "E_OVERFLOW: signed 64-bit overflow in 'mul'")""", (16, 1, "ne")),
    "vm.i64_to_str": ("vmDisplay", "-12345", '"-12345"', (19, 3, 9)),
    "bin.i64_to_str": ("binDisplay", "9223372036854775807", '"9223372036854775807"', (18, 2, 47)),
    "bin.hex_to_bytes": ("hexAnswer", '"Aa19"', '(ok (+ S Bytes) b"aa19")', (23, 3, 3)),
}

PRODUCT = """
def fits (x : Int) : Prop := -9223372036854775808 ≤ x ∧ x < 9223372036854775808
instance (x : Int) : Decidable (fits x) := by unfold fits; infer_instance

theorem range64 (x : W) : fits x.toInt := by
  have := BitVec.toInt_lt (x:=x)
  have := BitVec.le_toInt x
  unfold fits
  omega

theorem unchanged (x : Int) (h : fits x) : x.bmod (2^64) = x := by
  unfold fits at h
  apply Int.bmod_eq_of_le <;> omega

theorem noSpurious (x y z : Int) (hz : z = (x*y).bmod (2^64)) (zy : z.tdiv y = x)
    (h : fits y) (ny : y ≠ 0) : z = x*y := by
  have rem := Int.tmod_add_tdiv_mul z y
  rw [zy] at rem
  have lt : (z.tmod y).natAbs < y.natAbs := by
    rw [Int.natAbs_tmod]
    apply Nat.mod_lt
    omega
  rw [Int.bmod_def] at hz
  unfold fits at h
  split at hz <;> omega

theorem recovered (x y : W) (ny : y.toInt ≠ 0)
    (safe : ¬ (x.toInt = -9223372036854775808 ∧ y.toInt = -1)) :
    (x*y).sdiv y = x ↔ fits (x.toInt*y.toInt) := by
  have hx := range64 x
  have hy := range64 y
  have hz := range64 (x*y)
  constructor
  · intro h
    by_cases unit : y.toInt.natAbs < 2
    · have : y.toInt = 1 ∨ y.toInt = -1 := by omega
      rcases this with pos | neg
      · rwa [pos, Int.mul_one]
      · rw [neg, Int.mul_neg_one]
        unfold fits at *
        omega
    have small : ((x*y).toInt.tdiv y.toInt).natAbs < 2^63 := by
      rw [Int.natAbs_tdiv]
      apply (Nat.div_lt_iff_lt_mul (by omega : 0 < y.toInt.natAbs)).mpr
      unfold fits at hz
      omega
    have q := congrArg BitVec.toInt h
    rw [BitVec.toInt_sdiv, unchanged _ (by unfold fits; omega)] at q
    rw [← noSpurious _ _ _ (BitVec.toInt_mul x y) q hy ny]
    exact hz
  · intro h
    apply BitVec.eq_of_toInt_eq
    rw [BitVec.toInt_sdiv, BitVec.toInt_mul, unchanged _ h, Int.mul_tdiv_cancel _ ny, unchanged _ hx]

def overflow : Sum String W := .inl "E_OVERFLOW: signed 64-bit overflow in 'mul'"
def product (x y : W) : Sum String W :=
  if fits (x.toInt*y.toInt) then .inr (BitVec.ofInt 64 (x.toInt*y.toInt)) else overflow

theorem checkedProduct (x y : W) : observed x y = product x y := by
  have zero : (0 : W).toInt = 0 := by decide
  have minus : (-1 : W).toInt = -1 := by decide
  have low : ((1 : W) <<< 63).toInt = -9223372036854775808 := by decide
  unfold observed product
  dsimp only
  simp only [Bool.or_eq_true, Bool.and_eq_true, beq_iff_eq]
  split
  · rename_i h
    rcases h with rfl | rfl <;> simp only [zero, Int.zero_mul, Int.mul_zero] <;> rfl
  · rename_i h
    split
    · rename_i bad
      rcases bad with ⟨rfl,rfl⟩ | ⟨rfl,rfl⟩ <;> decide +kernel
    · rename_i good
      have ny : y.toInt ≠ 0 := by unfold Ne; rw [← zero, BitVec.toInt_inj]; exact fun e => h (.inr e)
      have noBad : ¬ (x.toInt = -9223372036854775808 ∧ y.toInt = -1) := by
        rw [← low, ← minus, BitVec.toInt_inj, BitVec.toInt_inj]
        exact fun e => good (.inl e)
      simp only [recovered x y ny noBad]
      split
      · congr 1
        apply BitVec.eq_of_toInt_eq
        rw [BitVec.toInt_mul, BitVec.toInt_ofInt]
      · rfl
"""


ASCII = """
theorem appendUTF (a b : String) : encodeUtf8 (a ++ b) = encodeUtf8 a ++ encodeUtf8 b := by
  simp [encodeUtf8, String.toByteArray_append, ByteArray.data_append]

theorem decodeEncode (a : String) : decodeUtf8 (encodeUtf8 a) = some a := by
  have h : (fun b : UInt8 => UInt8.ofNat b.toBitVec.toNat) = id := by
    funext b
    exact UInt8.ofNat_toNat
  unfold decodeUtf8 encodeUtf8
  rw [List.map_map, show (fun b : BitVec 8 => UInt8.ofNat b.toNat) ∘ UInt8.toBitVec = id from h]
  simp [String.fromUTF8?]
  exact a.isValidUTF8

def sliceText (s : String) (i j : W) : Option String :=
  let bytes := encodeUtf8 s
  if 0 ≤ i.toInt ∧ i.toInt ≤ j.toInt ∧ j.toInt ≤ bytes.length then
    decodeUtf8 ((bytes.take j.toNat).drop i.toNat)
  else none

def bin_u8 (x : W) : Octets := [x.setWidth 8]
def digit (n : Nat) : String := String.singleton (Char.ofNat (48+n))
theorem digitFacts (d : Nat) (hd : d < 10) :
    let x := BitVec.ofInt 64 d
    sliceText "0123456789" x (x+1) = some (digit d) ∧
    bin_u8 (48+x) = encodeUtf8 (digit d) := by
  have cases : d = 0 ∨ d = 1 ∨ d = 2 ∨ d = 3 ∨ d = 4 ∨ d = 5 ∨ d = 6 ∨ d = 7 ∨ d = 8 ∨ d = 9 := by omega
  rcases cases with rfl|rfl|rfl|rfl|rfl|rfl|rfl|rfl|rfl|rfl <;> decide +kernel

def decimal (n : Nat) : String :=
  if n = 0 then "" else decimal (n/10) ++ digit (n%10)
termination_by n
decreasing_by omega

def signed (negative : Bool) (s : String) := if negative then "-" ++ s else s
def display (x : Int) : String :=
  if x = 0 then "0" else signed (decide (x < 0)) (decimal x.natAbs)
"""


DECIMAL = """
abbrev Stage (A : Type) := W → A → W → Sum String (W × A × W)

def vmStep (neg : Bool) : Stage String := fun i state k =>
  if i.sle 0 || k.sle 0 then .inl (signed neg state)
  else
    let d := i.srem 10
    match sliceText "0123456789" d (d+1) with
    | none => .inl state
    | some c => .inr (i.sdiv 10, c ++ state, k-1)

def binStep (neg : Bool) : Stage Octets := fun i state k =>
  if i.sle 0 then
    match decodeUtf8 (if neg then [45] ++ state else state) with
    | none => .inl "0"
    | some s => .inl s
  else .inr (i.sdiv 10, bin_u8 (48 + i.srem 10) ++ state, k-1)

def Decodes {A : Type} (step : Stage A) (enc : String → A) (neg : Bool) : Prop :=
  (∀ (s : String) (k : W), step 0 (enc s) k = .inl (signed neg s)) ∧
  (∀ (s : String) (i k : W) (n : Nat), 0 < n → 0 < k.toInt → i.toInt = n →
    step i (enc s) k = .inr (i.sdiv 10, enc (digit (n%10) ++ s), k-1))

theorem divTen (i : W) (n : Nat) (v : i.toInt = n) :
    (i.sdiv 10).toInt = (n/10 : Nat) ∧ i.srem 10 = BitVec.ofInt 64 (n%10 : Nat) := by
  have ten : (10 : W).toInt = ((10 : Nat) : Int) := by decide
  have b := range64 i
  unfold fits at b
  constructor
  · rw [BitVec.toInt_sdiv, v, ten, ← Int.ofNat_tdiv n 10, unchanged _ (by unfold fits; omega)]
  · apply BitVec.eq_of_toInt_eq
    rw [BitVec.toInt_srem, v, ten, ← Int.ofNat_tmod n 10, BitVec.toInt_ofInt, unchanged _ (by unfold fits; omega)]

theorem vmDigits (neg : Bool) : Decodes (vmStep neg) id neg := by
  constructor
  · intros; rfl
  · intro s i k n pos fuel v
    have zero : (0 : W).toInt = 0 := by decide
    have a : i.sle 0 = false := by rw [BitVec.sle_eq_decide,zero]; simp; omega
    have b : k.sle 0 = false := by rw [BitVec.sle_eq_decide,zero]; simp; omega
    unfold vmStep
    rw [a,b,(divTen i n v).2]
    dsimp only
    rw [(digitFacts (n%10) (by omega)).1]
    rfl

theorem binDigits (neg : Bool) : Decodes (binStep neg) encodeUtf8 neg := by
  constructor
  · intro s k
    have h : [45] = encodeUtf8 "-" := by rfl
    cases neg <;> unfold binStep <;> rw [h] <;> dsimp <;> first | rw [decodeEncode]; rfl | (rw [← appendUTF, decodeEncode]; rfl)
  · intro s i k n pos fuel v
    have zero : (0 : W).toInt = 0 := by decide
    have a : i.sle 0 = false := by rw [BitVec.sle_eq_decide,zero]; simp; omega
    unfold binStep
    rw [a,(divTen i n v).2,(digitFacts (n%10) (by omega)).2,appendUTF]
    rfl

theorem walkDigits {A : Type} {step : Stage A} {enc : String → A} {neg : Bool}
    (stepOk : Decodes step enc neg) (k : Nat) (n : Nat) (i rank : W) (s : String)
    (v : i.toInt = n) (time : rank.toInt = k) (enough : n < 10^k) :
    walk step (k+1) i (enc s) rank = some (signed neg (decimal n ++ s)) := by
  induction k generalizing n i rank s with
  | zero =>
    have hn : n = 0 := by simpa using enough
    have hi : i = 0 := by apply BitVec.eq_of_toInt_eq; rw [v,hn]; rfl
    rw [hi, hn, walk, stepOk.1, decimal]
    simp
  | succ k ih =>
    by_cases hn : n = 0
    · have hi : i = 0 := by apply BitVec.eq_of_toInt_eq; rw [v,hn]; rfl
      rw [hi, hn, walk, stepOk.1, decimal]
      simp
    have rank' : (rank-1).toInt = k := by
      have bound := range64 rank
      have one : (1 : W).toInt = 1 := by decide
      unfold fits at bound
      rw [BitVec.toInt_sub, one, unchanged _ (by unfold fits; omega)]
      omega
    have next : n/10 < 10^k := by rw [Nat.div_lt_iff_lt_mul (by decide), ← Nat.pow_succ]; exact enough
    rw [walk, stepOk.2 s i rank n (by omega) (by omega) v, decimal, ite_eq_right hn, String.append_assoc]
    exact ih _ _ _ _ (divTen i n v).1 rank' next

theorem actualMagnitude (i : W) (small : i ≠ (1 : W) <<< 63) :
    (if i.slt 0 then (0 : W)-i else i).toInt = (i.toInt.natAbs : Int) := by
  have zero : (0 : W).toInt = 0 := by decide
  have low : ((1 : W) <<< 63).toInt = -9223372036854775808 := by decide
  have hi := range64 i
  have notmin : i.toInt ≠ -9223372036854775808 := fun eq => small (BitVec.eq_of_toInt_eq (eq.trans low.symm))
  unfold fits at hi
  simp only [BitVec.slt_eq_decide, zero, decide_eq_true_eq]
  split
  · rw [BitVec.toInt_sub, zero, unchanged _ (by unfold fits; omega)]
    omega
  · omega

theorem ordinaryText {A : Type} (x : W) (k : Nat) (bound : 20 ≤ k) (small : k ≤ 24)
    (step : Bool → Stage A) (enc : String → A)
    (stepOk : ∀ neg, Decodes (step neg) enc neg)
    (notzero : x ≠ 0) (notmin : x ≠ (1 : W) <<< 63) :
    walk (step (x.slt 0)) (k+1) (if x.slt 0 then (0 : W)-x else x)
      (enc "") (BitVec.ofNat 64 k) = some (display x.toInt) := by
  have h := range64 x
  unfold fits at h
  have nz : x.toInt ≠ 0 := fun e => notzero (BitVec.eq_of_toInt_eq (e.trans (by rfl)))
  have time : (BitVec.ofNat 64 k).toInt = k :=
    (@BitVec.toInt_ofNat 64 k).trans (unchanged _ (by unfold fits; omega))
  have enough : x.toInt.natAbs < 10^k := by
    have : 10^20 ≤ (10:Nat)^k := Nat.pow_le_pow_right (by decide) bound
    omega
  rw [walkDigits (stepOk _) _ _ _ _ _ (actualMagnitude x notmin) time enough, String.append_empty]
  unfold display
  rw [ite_eq_right nz, BitVec.slt_eq_decide]
  rfl

theorem specialMin : display (-9223372036854775808) = "-9223372036854775808" := by
  decide +kernel

theorem vmDisplay (x : W) : vmObserved x = some (display x.toInt) := by
  unfold vmObserved
  dsimp only
  simp only [beq_iff_eq]
  split
  · rename_i h; subst x
    exact congrArg some specialMin.symm
  · split
    · rename_i h; subst x; rfl
    · rename_i low nz
      exact ordinaryText x 20 (by decide) (by decide) vmStep id vmDigits nz low

theorem binDisplay (x : W) : binObserved x = some (display x.toInt) := by
  unfold binObserved
  dsimp only
  simp only [beq_iff_eq]
  split
  · rename_i h; subst x; rfl
  · split
    · rename_i h; subst x
      exact congrArg some specialMin.symm
    · rename_i nz low
      exact ordinaryText x 24 (by decide) (by decide) binStep encodeUtf8 binDigits nz low
"""


HEX = """
abbrev Hex := Sum String Octets
def invalid : Hex := .inl "E_WIRE: invalid hex digit"
def oddHex : Hex := .inl "E_WIRE: odd-length hex string"
def unpack : Octets → Octets → Hex
  | [], out => .inr out
  | [_], _ => oddHex
  | a::b::rest, out =>
    match bin_hex_nibble (a.setWidth 64), bin_hex_nibble (b.setWidth 64) with
    | some hi, some lo => unpack rest (out ++ [((hi <<< 4) ||| lo).setWidth 8])
    | _, _ => invalid

def hexStep (xs : Octets) (i : W) (out : Octets) (_ : W) : Sum Hex (W × Octets × W) :=
  if (sizeW xs).sle i then .inl (.inr out)
  else
    match bin_hex_nibble (bin_byte_u xs i) with
    | none => .inl invalid
    | some hi =>
      match bin_hex_nibble (bin_byte_u xs (i+1)) with
      | none => .inl invalid
      | some lo => .inr (i+2, out ++ bin_u8 ((hi <<< 4) ||| lo), sizeW xs - (i+2))

theorem natIndex (i : W) (k : Nat) (hi : i.toInt = k) : i.toNat = k := by
  have h := range64 i
  unfold fits at h
  conv => lhs; arg 1; rw [← BitVec.ofInt_toInt (x:=i)]
  rw [BitVec.toNat_ofInt, hi]
  omega

theorem bothBytes (xs : Octets) (len : (sizeW xs).toInt = xs.length)
    (a b : BitVec 8) (rest : Octets) (k : Nat) (i : W)
    (hi : i.toInt = k) (drop : xs.drop k = a::b::rest) (bound : k+2 ≤ xs.length) :
    bin_byte_u xs i = a.setWidth 64 ∧ bin_byte_u xs (i+1) = b.setWidth 64 ∧
    (i+2).toInt = ((k+2 : Nat) : Int) := by
  have h := range64 (sizeW xs)
  unfold fits at h
  have h1 : (i+1).toInt = ((k+1 : Nat) : Int) := by
    rw [BitVec.toInt_add, show (1 : W).toInt = 1 by decide, unchanged _ (by unfold fits; omega)]
    omega
  have h2 : (i+2).toInt = ((k+2 : Nat) : Int) := by
    rw [BitVec.toInt_add, show (2 : W).toInt = 2 by decide, unchanged _ (by unfold fits; omega)]
    omega
  have first : xs[k]? = some a := by
    have eq := @List.getElem?_drop _ xs k 0
    rw [drop, Nat.add_zero] at eq
    exact eq.symm
  have next : xs[k+1]? = some b := by
    rw [← List.getElem?_drop,drop]
    rfl
  simp only [bin_byte_u, octet, readAt, hi, h1, natIndex _ _ hi, natIndex _ _ h1, first, next, h2,
             ite_eq_right (show ¬ ((k : Int) < 0) by omega), ite_eq_right (show ¬ (((k+1 : Nat):Int) < 0) by omega)]
  exact ⟨rfl,rfl,True.intro⟩

theorem hexWalk (xs : Octets) (len : (sizeW xs).toInt = xs.length)
    (fuel k : Nat) (rest out : Octets) (i rank : W) (hi : i.toInt = k)
    (drop : xs.drop k = rest) (size : k + rest.length = xs.length)
    (even : rest.length % 2 = 0) (enough : rest.length ≤ fuel) :
    walk (hexStep xs) (fuel+1) i out rank = some (unpack rest out) := by
  induction fuel generalizing k rest out i rank with
  | zero =>
    have nil : rest = [] := by simpa using enough
    rw [nil] at size ⊢
    have done : (sizeW xs).sle i = true := by rw [BitVec.sle_eq_decide]; simp at size; simp [hi,len,size]
    rw [walk, hexStep, done]; rfl
  | succ fuel ih =>
    cases rest with
    | nil =>
      have done : (sizeW xs).sle i = true := by rw [BitVec.sle_eq_decide]; simp at size; simp [hi,len,size]
      rw [walk, hexStep, done]; rfl
    | cons a rest =>
      cases rest with
      | nil => simp at even
      | cons b rest =>
        simp only [List.length_cons] at size enough even
        have more : (sizeW xs).sle i = false := by rw [BitVec.sle_eq_decide]; simp [hi,len]; omega
        obtain ⟨one,two,next⟩ := bothBytes xs len a b rest k i hi drop (by omega)
        have rem : xs.drop (k+2) = rest := by rw [← List.drop_drop,drop]; rfl
        rw [walk, hexStep, more, one,two,unpack]
        cases h : bin_hex_nibble (a.setWidth 64) <;> cases j : bin_hex_nibble (b.setWidth 64) <;> try rfl
        exact ih (k+2) rest _ _ _ next rem (by omega) (by omega) (by omega)

theorem hexAnswer (s : String) (representable : (encodeUtf8 s).length < 2^63) :
    bin_hex_to_bytes s = some (if (encodeUtf8 s).length % 2 = 0 then unpack (encodeUtf8 s) [] else oddHex) := by
  let xs := encodeUtf8 s
  have len : (sizeW xs).toInt = xs.length :=
    (@BitVec.toInt_ofNat 64 xs.length).trans (unchanged _ (by unfold fits; unfold xs; omega))
  have odd : ((sizeW xs &&& 1) != 0) = true ↔ xs.length % 2 ≠ 0 := by
    simp only [bne_iff_ne, Ne, ← BitVec.toNat_inj, BitVec.toNat_and, natIndex _ _ len,
      show (1 : W).toNat = 1 by decide, show (0 : W).toNat = 0 by decide, Nat.and_one_is_mod]
  have count : steps 0 (sizeW xs) = xs.length := by simp [steps,len]
  unfold bin_hex_to_bytes
  dsimp only
  change (if ((sizeW xs &&& 1) != 0) then some oddHex else
    walk (hexStep xs) (steps 0 (sizeW xs)+1) 0 [] (sizeW xs)) =
      some (if xs.length % 2 = 0 then unpack xs [] else oddHex)
  simp only [odd, count]
  by_cases h : xs.length % 2 = 0
  · simp only [h, ne_eq, not_true_eq_false, ite_false, ite_true]
    exact hexWalk xs len _ 0 _ [] 0 _ (by decide) (by simp) (by simp) h (by omega)
  · simp [h]
"""


def kernel_test(root, nodes):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    lines = [PRELUDE, WALK.split("def positions")[0]]

    def observed(name, signature, loop=None, required=()):
        body, deps = projection(nodes[name], refs, loop)
        require({d["bind"] for d in deps} == set(required), ("lost conversion dependency", name))
        lines.append(f"def {signature} := {body}")

    observed("vm.checked_mul", "observed (x0 x1 : W) : Sum String W")
    lines.extend([PRODUCT, ASCII])
    observed("vm.i64_to_str", "vmObserved (x0 : W) : Option String", (5, 20))
    observed("bin.i64_to_str", "binObserved (x0 : W) : Option String", (5, 24), ["bin.u8"])
    lines.append(DECIMAL)
    observed("bin.byte_u", "bin_byte_u (x0 : Octets) (x1 : W) : W")
    observed("bin.hex_nibble", "bin_hex_nibble (x0 : W) : Option W")
    observed("bin.hex_to_bytes", "bin_hex_to_bytes (x0 : String) : Option (Sum String Octets)", (3, "%1"), HELPERS)
    lines.append(HEX)
    claims = {"range64", "unchanged", "noSpurious", "recovered", "checkedProduct", "appendUTF",
              "decodeEncode", "digitFacts", "divTen", "vmDigits", "binDigits", "walkDigits",
              "actualMagnitude", "ordinaryText", "specialMin", "vmDisplay", "binDisplay",
              "natIndex", "bothBytes", "hexWalk", "hexAnswer"}
    require({case[0] for case in CASES.values()} <= claims, "lost final result equation")
    lines.extend("#print axioms " + n for n in sorted(claims))
    return replay(root, "Conversions", lines, claims, "signed_words_and_representable_UTF8_under_low_byte_semantics")


def check_conversions(cli, guest, root, module, lean, closure):
    for name, key in {**PINS, **HELPERS}.items():
        require(name in closure["proved_functions"] and module["aliases"][name] == "#" + key,
                ("missing strict conversion dependency", name))
    return check_suite(cli, guest, root, module, lean, CASES, PINS, kernel_test, "conversions", __file__, closure)
