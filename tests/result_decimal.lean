/- Mathematical interpretation of the inspected decimal parser. A token is a
   maximal nonempty sequence of ASCII digits with an optional minus. The CLI
   additionally checks leading zeros and treats minus zero as a non-integer
   token. We keep those results separate from the raw parser. -/
namespace DecimalResult
set_option autoImplicit false
set_option maxRecDepth 4096

abbrev Byte := BitVec 8
def Digits (ds : Octets) := ∀ b ∈ ds, isDigit b = true
def Boundary : Octets → Prop
  | [] => True
  | b::_ => isDigit b ≠ true
def token (neg : Bool) (ds : Octets) := if neg then 45::ds else ds
def At (xs : Octets) (i : W) (neg : Bool) (ds rest : Octets) :=
  0 ≤ i.toInt ∧ xs.drop i.toInt.toNat = token neg ds ++ rest ∧
  ds ≠ [] ∧ Digits ds ∧ Boundary rest

-- Each digit contributes its coefficient times a power of ten. This does
-- not depend on the parser's traversal order or its negative accumulator.
def places : Octets → Int
  | [] => 0
  | b::ds => ((b.toNat : Int) - 48) * 10 ^ ds.length + places ds

def signed (neg : Bool) (ds : Octets) := if neg then -places ds else places ds
def fits (v : Int) := -2^63 ≤ v ∧ v < 2^63
instance (v : Int) : Decidable (fits v) := by unfold fits; infer_instance

theorem expansion (ds : Octets) (a : Int) :
    magnitude (ds.map value) a = a * 10 ^ ds.length + places ds := by
  induction ds generalizing a with
  | nil => simp [magnitude,places]
  | cons b ds ih =>
    rw [List.map_cons, magnitude, ih, places, List.length_cons, Int.pow_succ,
        Int.add_mul, Int.add_assoc, Int.mul_comm 10 a, Int.mul_assoc,
        Int.mul_comm 10 ((10 : Int) ^ ds.length)]
    rfl

theorem unsigned (ds : Octets) (digits : Digits ds) : 0 ≤ places ds := by
  induction ds with
  | nil => exact Int.le_refl _
  | cons b ds ih =>
    rw [places]
    exact Int.add_nonneg
      (Int.mul_nonneg (goodDigit b (digits b (by simp))).1 (Int.pow_nonneg (by decide)))
      (ih (fun y h => digits y (by simp [h])))

theorem range (neg : Bool) (ds : Octets) (digits : Digits ds) :
    fits (signed neg ds) ↔ places ds ≤ bound neg := by
  have lo := unsigned ds digits
  cases neg <;> simp [fits,signed,bound] <;> omega

theorem maximal (ds rest : Octets) (digits : Digits ds) (stop : Boundary rest) :
    (ds ++ rest).takeWhile isDigit = ds := by
  induction ds with
  | nil =>
    cases rest with
    | nil => rfl
    | cons b bs => simp only [Boundary] at stop; simp [stop]
  | cons b ds ih =>
    simp only [List.cons_append, List.takeWhile_cons, digits b (by simp), ite_true]
    exact congrArg _ (ih (fun y h => digits y (by simp [h])))

theorem splitDigits (bs : Octets) : Digits (bs.takeWhile isDigit) ∧
    Boundary (bs.dropWhile isDigit) := by
  induction bs with
  | nil => simp [Digits,Boundary]
  | cons b bs ih =>
    by_cases d : isDigit b = true
    · simp [d, Digits, ih.2]
      exact ih.1
    · simp [d, Digits, Boundary]

def answer (neg : Bool) (ds : Octets) (pos : Int) : Numeric :=
  if fits (signed neg ds) then .inr (signed neg ds,pos)
  else .inl "E_WIRE: integer literal overflows i64"

theorem tailExact (neg : Bool) (k : Nat) (ds rest : Octets) (nonempty : ds ≠ [])
    (digits : Digits ds) (stop : Boundary rest) :
    mathematical neg k (ds ++ rest) = answer neg ds ((k : Int)+ds.length) := by
  have exactPrefix : prefixDigits (ds ++ rest) = ds.map value := by
    unfold prefixDigits
    rw [maximal ds rest digits stop]
  cases ds with
  | nil => contradiction
  | cons b ds =>
    rw [List.cons_append] at exactPrefix ⊢
    rw [mathematical, ite_eq_left (digits b (by simp))]
    simp only [exactPrefix,expansion,Int.zero_mul,Int.zero_add, List.length_map,answer]
    have cutoffLaw := range neg _ digits
    split
    · rw [ite_eq_right (mt cutoffLaw.mp (by omega))]
    · rw [ite_eq_left (cutoffLaw.mpr (by omega))]
      rfl

theorem parseExact {xs : Octets} {i : W} {neg : Bool} {ds rest : Octets}
    (size : xs.length < 2^63) (start : At xs i neg ds rest) :
    (integer xs i).map readResult = some (answer neg ds (i.toInt + (token neg ds).length)) := by
  obtain ⟨pos,eq,ne,digits,stop⟩ := start
  rw [exactInteger xs i size]
  unfold readNumber
  rw [ite_eq_right (by omega)]
  dsimp only
  rw [eq]
  cases neg with
  | true =>
    simp only [token, ite_true, List.cons_append, List.length_cons]
    rw [tailExact true _ ds rest ne digits stop]
    congr 2
    omega
  | false =>
    cases ds with
    | nil => contradiction
    | cons b ds =>
      have minus : b ≠ 45 := by
        intro h
        have d := digits b (by simp)
        rw [h] at d
        contradiction
      have noSign := tailExact false i.toInt.toNat _ rest ne digits stop
      simp only [token,Bool.false_eq_true,ite_false,List.cons_append, minus] at noSign ⊢
      rw [noSign,Int.toNat_of_nonneg pos]

-- Every successful result actually arises from a token. Out-of-range
-- cursors, lone minus signs and other leading bytes cannot manufacture one.
theorem hasToken (xs : Octets) (i : W) (v j : Int) (size : xs.length < 2^63)
    (ok : (integer xs i).map readResult = some (.inr (v,j))) :
    ∃ neg ds rest, At xs i neg ds rest := by
  rw [exactInteger xs i size, Option.some.injEq] at ok
  unfold readNumber at ok
  split at ok
  · contradiction
  rename_i valid
  dsimp only at ok
  cases first : xs.drop i.toInt.toNat with
  | nil => rw [first] at ok; contradiction
  | cons b bs =>
    rw [first] at ok
    dsimp only at ok
    split at ok
    · subst b
      cases bs with
      | nil => contradiction
      | cons c cs =>
        rw [mathematical] at ok
        split at ok
        · rename_i d
          let zs := c :: cs
          have split := splitDigits zs
          refine ⟨true,zs.takeWhile isDigit,zs.dropWhile isDigit,by omega,?_,?_,split⟩
          · simp only [token,ite_true,List.cons_append,List.takeWhile_append_dropWhile,first,zs]
          · simp [zs,d]
        · contradiction
    · rw [mathematical] at ok
      split at ok
      · rename_i d
        let zs := b :: bs
        have split := splitDigits zs
        refine ⟨false,zs.takeWhile isDigit,zs.dropWhile isDigit,by omega,?_,?_,split⟩
        · simp [token,first,zs]
        · simp [zs,d]
      · contradiction

theorem parsedIff (xs : Octets) (i : W) (v j : Int) (size : xs.length < 2^63) :
    (integer xs i).map readResult = some (.inr (v,j)) ↔
      ∃ neg ds rest, At xs i neg ds rest ∧ fits v ∧ v = signed neg ds ∧
        j = i.toInt + (token neg ds).length := by
  constructor
  · intro ok
    obtain ⟨neg,ds,rest,atPos⟩ := hasToken _ _ _ _ size ok
    rw [parseExact size atPos,answer] at ok
    split at ok
    · rename_i h
      cases ok
      exact ⟨neg,ds,rest,atPos,h,rfl,rfl⟩
    · cases ok
  · rintro ⟨neg,ds,rest,atPos,h,rfl,rfl⟩
    rw [parseExact size atPos,answer, ite_eq_left h]

theorem cursor {xs : Octets} {i : W} {v j : Int} (size : xs.length < 2^63)
    (ok : (integer xs i).map readResult = some (.inr (v,j))) :
    0 ≤ i.toInt ∧ i.toInt < j ∧ j ≤ xs.length ∧ Boundary (xs.drop j.toNat) := by
  obtain ⟨neg,ds,rest,⟨pos,eq,ne,_,stop⟩,_,_,rfl⟩ := (parsedIff _ _ _ _ size).mp ok
  have len := congrArg List.length eq
  rw [List.length_drop,List.length_append] at len
  have inc : 0 < (token neg ds).length := by
    cases neg <;> simp [token]
    exact List.length_pos_iff.mpr ne
  refine ⟨pos,by omega,by omega,?_⟩
  rw [show (i.toInt + (token neg ds).length).toNat = i.toInt.toNat + (token neg ds).length by omega,
      ← List.drop_drop,eq,List.drop_left]
  exact stop

-- STEPS

theorem letterExact (s i : W) (xs : Octets) : number_step s i xs = letter s (bin_byte_u xs i) := by rfl

theorem growExact (p : Bool × W) (i : W) (xs : Octets) (last : W) :
    fits_step p i xs last = grow p (bin_byte_u xs i) last := by rfl

-- The range and fold call sites have exact pinned callee identities.
-- Use their list semantics here, with no extra authority for native code.
def indices : Nat → W → List W
  | 0,_ => []
  | n+1,i => i :: indices n (i+1)

def __comb_range (start count : W) := indices count.toInt.toNat start
def __comb_fold_number_step_i_i_y (is : List W) (s : W) (xs : Octets) :=
  is.foldl (fun a i => number_step a i xs) s
def __comb_fold_fits_step_i_T2_b_i__y_i (is : List W) (s : Bool × W) (xs : Octets) (lim : W) :=
  is.foldl (fun a i => fits_step a i xs lim) s

-- CLASSIFIER

theorem forBytes {α : Type} (f : α → W → α) (xs : Octets)
    (size : xs.length < 2^63) (i : W) (k : Nat) (ds : Octets) (pos : i.toInt = k)
    (eq : xs.drop k = ds) (s : α) :
    (indices ds.length i).foldl (fun a j => f a (bin_byte_u xs j)) s =
    ds.foldl (fun a b => f a (b.setWidth 64)) s := by
  induction ds generalizing k i s with
  | nil => rfl
  | cons b ds ih =>
    have len := congrArg List.length eq
    rw [List.length_drop,List.length_cons] at len
    have read : bin_byte_u xs i = b.setWidth 64 := by
      unfold bin_byte_u
      rw [byteAt xs k i pos,eq]
      rfl
    simp only [List.length_cons,indices,List.foldl_cons,read]
    exact ih (i+1) (k+1) (advance xs (byteLength xs size) k i pos (by omega))
      (by rw [← List.drop_drop,eq]; rfl) _

def lex (a : W) (b : Byte) := letter a (b.setWidth 64)
def cut (neg : Bool) : W := if neg then 8 else 7
def push (neg : Bool) (s : Bool × W) (b : Byte) := grow s (b.setWidth 64) (cut neg)

theorem firstDigit (b : Byte) (d : isDigit b = true) (neg : Bool) :
    lex (if neg then 1 else 0) b = if b = 48 then 2 else 3 := by
  have h := goodDigit b d
  unfold value at h
  have minus : (b.setWidth 64 == (45 : W)) = false := by
    apply beq_eq_false_iff_ne.mpr
    intro eq
    have q := congrArg BitVec.toInt eq
    rw [byteValue,show (45 : W).toInt = 45 by decide] at q
    omega
  have zero : (b.setWidth 64 == (48 : W)) = (b == 48) := by
    apply Bool.eq_iff_iff.mpr
    rw [beq_iff_eq,beq_iff_eq,← BitVec.toInt_inj,byteValue,
        show (48 : W).toInt = 48 by decide,← BitVec.toNat_inj]
    simp; omega
  cases neg <;> simp only [lex,letter,minus,zero,digitTest,d] <;> simp

theorem laterDigit (b : Byte) (d : isDigit b = true) :
    lex 2 b = 9 ∧ lex 3 b = 3 ∧ lex 9 b = 9 := by
  have h := goodDigit b d
  unfold value at h
  have outside (x : W) (bad : x.toInt < 48 ∨ x.toInt > 57) :
      (b.setWidth 64 == x) = false := by
    apply beq_eq_false_iff_ne.mpr
    intro eq
    have q := congrArg BitVec.toInt eq
    rw [byteValue] at q
    omega
  simp only [lex,letter,digitTest,d,outside 46 (by decide),outside 101 (by decide),outside 69 (by decide)]
  simp

theorem restDigits (ds : Octets) (digits : Digits ds) :
    ds.foldl lex 3 = 3 ∧ ds.foldl lex 9 = 9 ∧
    ds.foldl lex 2 = if ds = [] then 2 else 9 := by
  induction ds with
  | nil => simp
  | cons b bs ih =>
    have h := laterDigit b (digits b (by simp))
    obtain ⟨three,nine,_⟩ := ih (fun y h => digits y (by simp [h]))
    simp only [List.foldl_cons,h.1,h.2.1,h.2.2,three,nine]
    simp

def padded : Octets → Bool
  | b::_::_ => b == 48
  | _ => false

def zeroOnly (ds : Octets) : Bool := ds == [48]

theorem grammar (neg : Bool) (ds : Octets) (digits : Digits ds) (ne : ds ≠ []) :
    (token neg ds).foldl lex 0 =
      if padded ds then 9 else if zeroOnly ds then 2 else 3 := by
  have start : (token neg ds).foldl lex 0 = ds.foldl lex (if neg then 1 else 0) := by
    cases neg <;> rfl
  rw [start]
  cases ds with
  | nil => contradiction
  | cons b ds =>
    rw [List.foldl_cons, firstDigit b (digits b (by simp))]
    have h := restDigits ds (fun y h => digits y (by simp [h]))
    split
    · rename_i zero
      rw [h.2.2,zero]
      cases ds <;> simp [padded,zeroOnly]
    · rename_i nonzero
      rw [h.1]
      cases ds <;> simp [padded,zeroOnly] <;> exact nonzero

def state (neg : Bool) (a : Int) : Bool × W :=
  if a ≤ bound neg then (true, BitVec.ofInt 64 a) else (false,0)

theorem stale (neg : Bool) (b : Byte) : push neg (false,0) b = (false,0) := by rfl

theorem lastCarry (neg : Bool) (a : Int) (b : Byte) (small : 0 ≤ a)
    (d : isDigit b = true) :
    push neg (state neg a) b = state neg (a * 10 + value b) := by
  have lim := goodDigit b d
  have diff := valueOfByte b d
  by_cases h : bound neg < a
  · rw [state,ite_eq_right (by omega),stale,state,ite_eq_right (by omega)]
  rw [state,ite_eq_left (by omega)]
  by_cases large : a = 2^63
  · subst a
    have no : ¬ ((2: Int)^63 * 10 + value b ≤ bound neg) := by
      cases neg <;> simp [bound] <;> omega
    rw [state,ite_eq_right no]
    rfl
  have word : (BitVec.ofInt 64 a).toInt = a := by
    rw [BitVec.toInt_ofInt]
    cases neg <;> simp [bound] at h <;> exact Int.bmod_eq_of_le (by omega) (by omega)
  have check : ((BitVec.ofInt 64 a).slt 922337203685477580 ||
      ((BitVec.ofInt 64 a == 922337203685477580) &&
      (b.setWidth 64-48).sle (cut neg))) = decide (a * 10 + value b ≤ bound neg) := by
    apply Bool.eq_iff_iff.mpr
    rw [BitVec.slt_eq_decide,BitVec.sle_eq_decide,word,diff,Bool.or_eq_true,
      Bool.and_eq_true,beq_iff_eq,← BitVec.toInt_inj, word,
      show (922337203685477580 : W).toInt = 922337203685477580 by decide]
    cases neg <;> simp [bound,cut] <;> omega
  have positive : (BitVec.ofInt 64 a).slt 0 = false := by
    rw [BitVec.slt_eq_decide,word,show (0:W).toInt = 0 by decide]
    simp [small]
  unfold push grow
  simp only [positive,Bool.false_eq_true,ite_false,check,Bool.true_and,decide_eq_true_eq,state]
  split
  · have digit : b.setWidth 64 - 48 = BitVec.ofInt 64 (value b) := by
      rw [← diff,BitVec.ofInt_toInt]
    rw [BitVec.ofInt_add,BitVec.ofInt_mul,digit]
    rfl
  · rfl

theorem rangeFold (neg : Bool) (ds : Octets) (digits : Digits ds) (a : Int) (lo : 0 ≤ a) :
    ds.foldl (push neg) (state neg a) = state neg (magnitude (ds.map value) a) := by
  induction ds generalizing a with
  | nil => rfl
  | cons b bs ih =>
    rw [List.foldl_cons, lastCarry neg a b lo (digits b (by simp)),
        Int.mul_comm a 10, List.map_cons, magnitude]
    have h := goodDigit b (digits b (by simp))
    exact ih (fun y h => digits y (by simp [h])) _ (by omega)

theorem rangeWord (xs : Octets) (size : xs.length < 2^63) (i : W) :
    __comb_range i (sizeW xs) = indices xs.length i := by
  rw [__comb_range,byteLength xs size,Int.toNat_natCast]

def classify (xs : Octets) :=
  __comb_fold_number_step_i_i_y (__comb_range 0 (sizeW xs)) 0 xs

theorem classifyExact (xs : Octets) (size : xs.length < 2^63) :
    classify xs = xs.foldl lex 0 := by
  unfold classify __comb_fold_number_step_i_i_y
  rw [rangeWord xs size]
  simp only [letterExact]
  exact forBytes letter xs size 0 0 xs (by decide) rfl 0

def offset (neg : Bool) : W := if neg then 1 else 0

theorem capacity (neg : Bool) (ds : Octets) (digits : Digits ds)
    (size : (token neg ds).length < 2^63) :
    __comb_fold_fits_step_i_T2_b_i__y_i
      (__comb_range (offset neg) (sizeW (token neg ds) - offset neg))
      (true,0) (token neg ds) (cut neg) = state neg (places ds) := by
  have count : sizeW (token neg ds) - offset neg = sizeW ds := by
    cases neg
    · exact BitVec.sub_zero _
    · unfold token offset sizeW
      rw [ite_eq_left rfl, ite_eq_left rfl, List.length_cons, BitVec.ofNat_add]
      exact BitVec.add_sub_cancel _ _
  have drop : (token neg ds).drop (offset neg).toInt.toNat = ds := by
    cases neg <;> simp [token,offset]
  have pos : (offset neg).toInt = (offset neg).toInt.toNat := by cases neg <;> decide
  have short : ds.length < 2^63 := by cases neg <;> simp [token] at size <;> omega
  unfold __comb_fold_fits_step_i_T2_b_i__y_i
  rw [count,rangeWord ds short]
  simp only [growExact]
  have same := forBytes (fun a b => grow a b (cut neg)) _ size _ _ ds pos drop (true,0)
  have zero : state neg 0 = (true,0) := by cases neg <;> rfl
  rw [same]
  change ds.foldl (push neg) (true,0) = _
  rw [← zero, rangeFold neg ds digits 0 (by decide), expansion]
  simp

theorem signIdent (neg : Bool) (ds : Octets) (digits : Digits ds) (ne : ds ≠ []) :
    (bin_byte_u (token neg ds) 0 == 45) = neg := by
  cases neg
  · cases ds with
    | nil => contradiction
    | cons b bs =>
      have d := goodDigit b (digits b (by simp))
      unfold value at d
      change (b.setWidth 64 == (45 : W)) = false
      rw [signByte,beq_eq_false_iff_ne]
      intro h
      subst b
      contradiction
  · rfl

def required (neg : Bool) (ds : Octets) : W :=
  if padded ds then 3
  else if neg && zeroOnly ds then 2
  else if fits (signed neg ds) then 0 else 1

theorem driver (neg : Bool) (ds : Octets) (digits : Digits ds) (ne : ds ≠ [])
    (size : (token neg ds).length < 2^63) :
    number_kind (token neg ds) = required neg ds := by
  have shape : classify (token neg ds) =
      if padded ds then 9 else if zeroOnly ds then 2 else 3 := by
    rw [classifyExact _ size, grammar neg ds digits ne]
  have nz : (token neg ds == [45,48]) = (neg && zeroOnly ds) := by
    cases neg
    · replace digits := digits 45
      apply beq_eq_false_iff_ne.mpr
      intro eq
      have bad := digits (by simp [token] at eq; rw [eq]; simp)
      contradiction
    · simp [token,zeroOnly]
  have first := signIdent neg ds digits ne
  have ends := capacity neg ds digits size
  have bounded := range neg ds digits
  unfold classify at shape
  unfold number_kind required
  dsimp only
  rw [first,shape,nz]
  by_cases f : places ds ≤ bound neg <;> cases neg <;> simp only [cut,offset,ite_true,Bool.false_eq_true,ite_false] at ends ⊢ <;>
      simp only [ends,state,bounded] <;>
      cases p : padded ds <;> cases z : zeroOnly ds <;>
      simp [f]

-- The CLI classifier runs on a complete token. This theorem does not
-- assume that the guarded compiler's raw export enforces the classifier.
theorem connected {xs : Octets} {i : W} {neg : Bool} {ds rest : Octets}
    (size : xs.length < 2^63) (start : At xs i neg ds rest) :
    number_kind (token neg ds) = required neg ds ∧
      (integer xs i).map readResult = some (answer neg ds (i.toInt + (token neg ds).length)) := by
  have len := congrArg List.length start.2.1
  rw [List.length_drop,List.length_append] at len
  exact ⟨driver neg ds start.2.2.2.1 start.2.2.1 (by omega), parseExact size start⟩

theorem admitted {xs : Octets} {i : W} {neg : Bool} {ds rest : Octets}
    (size : xs.length < 2^63) (start : At xs i neg ds rest) :
    number_kind (token neg ds) = 0 ↔ padded ds = false ∧ (neg && zeroOnly ds) = false ∧
      (integer xs i).map readResult =
        some (.inr (signed neg ds,i.toInt + (token neg ds).length)) := by
  obtain ⟨kind,raw⟩ := connected size start
  rw [kind,raw]
  cases pad : padded ds <;> cases nz : neg && zeroOnly ds <;>
    by_cases h : fits (signed neg ds) <;> simp [required,answer,pad,nz,h]

theorem rejectPadding {xs : Octets} {i : W} {neg : Bool} {b : Byte} {ds rest : Octets}
    (size : xs.length < 2^63) (start : At xs i neg (48::b::ds) rest) :
    number_kind (token neg (48::b::ds)) = 3 := by
  rw [(connected size start).1]
  rfl

theorem guardedCounterexample :
    (integer [48,50] 0).map readResult = some (.inr (2,2)) ∧
    number_kind [48,50] = 3 := by
  have h : At [48,50] 0 false [48,50] [] := by
    refine ⟨by decide,rfl,by decide,?_,by trivial⟩
    intro b mem
    simp only [List.mem_cons,List.not_mem_nil,or_false] at mem
    rcases mem with rfl | rfl <;> decide
  obtain ⟨kind,raw⟩ := connected (by decide) h
  exact ⟨raw,kind⟩


-- Counted loops in the CLI core. Use the inspected rank and list indexing
-- discipline, with explicit exhaustion and signed arithmetic failure.
def room (n i : W) := ((n-i).toInt = n.toInt - i.toInt)
instance (n i : W) : Decidable (room n i) := by unfold room; infer_instance
def bump (i : W) := ((i+1).toInt = i.toInt+1)
instance (i : W) : Decidable (bump i) := by unfold bump; infer_instance

theorem space (n i : W) (lo : 0 ≤ i.toInt) (hi : i.toInt ≤ n.toInt) : room n i := by
  have max := wordRange n
  unfold room
  rw [BitVec.toInt_sub, Int.bmod_eq_of_le (by omega) (by omega)]

theorem increase (n i : W) (hi : i.toInt < n.toInt) : bump i := by
  have max := wordRange n
  have min := wordRange i
  unfold bump
  rw [BitVec.toInt_add, show (1 : W).toInt = 1 by decide, Int.bmod_eq_of_le (by omega) (by omega)]

def produce (first count : W) : Nat → W → List W → Option (List W)
  | 0,_,_ => none
  | k+1,i,acc =>
    if room count i then
      if i.slt count then
        if bump i then produce first count k (i+1) (acc ++ [first+i]) else none
      else some acc
    else none

def collect {α : Type} (xs : List W) (f : α → W → α) : Nat → W → α → Option α
  | 0,_,_ => none
  | k+1,i,a =>
    if room (sizeW xs) i then
      if i.slt (sizeW xs) then
        match readAt xs i with
        | none => some a
        | some j => if bump i then collect xs f k (i+1) (f a j) else none
      else some a
    else none

theorem produceExact (first n i : W) (k : Nat) (acc : List W)
    (lo : 0 ≤ i.toInt) (hi : i.toInt+k = n.toInt) :
    produce first n (k+1) i acc = some (acc ++ indices k (first+i)) := by
  induction k generalizing i acc with
  | zero =>
    rw [produce,ite_eq_left (space _ _ lo (by omega)),BitVec.slt_eq_decide,
        decide_eq_false (by omega)]
    simp [indices]
  | succ k ih =>
    have h : i.toInt < n.toInt := by omega
    have b := increase n i h
    rw [produce,ite_eq_left (space _ _ lo (by omega)),BitVec.slt_eq_decide,
        decide_eq_true h,ite_eq_left rfl,ite_eq_left b]
    unfold bump at b
    rw [ih _ _ (by omega) (by omega),indices,List.append_assoc,BitVec.add_assoc]
    rfl

def generatedRange (first count : W) :=
  if (0 : W).slt count then produce first count (count.toInt.toNat+1) 0 []
  else some []

theorem generatedExact (first count : W) :
    generatedRange first count = some (__comb_range first count) := by
  unfold generatedRange __comb_range
  rw [BitVec.slt_eq_decide,show (0:W).toInt = 0 by decide]
  split
  · rename_i h
    have pos := of_decide_eq_true h
    rw [produceExact _ _ _ _ _ (by decide) (by rw [show (0:W).toInt = 0 by decide]; omega)]
    simp
  · rename_i h
    have neg := of_decide_eq_false (Bool.eq_false_iff.mpr h)
    rw [show count.toInt.toNat = 0 by omega]
    rfl

theorem collectExact {α : Type} (xs : List W) (size : xs.length < 2^63)
    (f : α → W → α) (ys : List W) (i : W) (k : Nat) (a : α)
    (pos : i.toInt = k) (eq : xs.drop k = ys) (bound : k ≤ xs.length) :
    collect xs f (ys.length+1) i a = some (ys.foldl f a) := by
  have len := byteLength (List.map (fun _ => (0 : Byte)) xs) (by simp [size])
  unfold sizeW at len
  rw [List.length_map] at len
  change (sizeW xs).toInt = xs.length at len
  induction ys generalizing i a k with
  | nil =>
    have h := congrArg List.length eq
    rw [List.length_drop,List.length_nil] at h
    rw [collect,ite_eq_left (space _ _ (by omega) (by omega)),BitVec.slt_eq_decide,
        decide_eq_false (by omega)]
    rfl
  | cons y ys ih =>
    have l := congrArg List.length eq
    rw [List.length_drop,List.length_cons] at l
    have h : i.toInt < (sizeW xs).toInt := by omega
    have b := increase _ _ h
    have read : readAt xs i = some y := by
      rw [readAt,ite_eq_right (by omega),signedLookup i k pos]
      have front := congrArg List.head? eq
      rw [List.head?_eq_getElem?, List.getElem?_drop, Nat.add_zero] at front
      exact front
    rw [collect,ite_eq_left (space _ _ (by omega) (by omega)),BitVec.slt_eq_decide,
        decide_eq_true h,ite_eq_left rfl,read]
    dsimp only
    rw [ite_eq_left b]
    unfold bump at b
    exact ih _ (k+1) _ (by omega) (by rw [← List.drop_drop,eq]; rfl) (by omega)

theorem indexCount (k : Nat) (start : W) : (indices k start).length = k := by
  induction k generalizing start with
  | zero => rfl
  | succ k ih => simp [indices,ih]

def folded {α : Type} (xs : List W) (f : α → W → α) (a : α) :=
  collect xs f (xs.length+1) 0 a

theorem foldedRange {α : Type} (start count : W) (f : α → W → α) (a : α) :
    folded (__comb_range start count) f a = some ((__comb_range start count).foldl f a) := by
  have bound := wordRange count
  apply collectExact _ _ _ _ _ 0 _ (by decide) (by simp) (Nat.zero_le _)
  rw [__comb_range,indexCount]
  omega

def rangeLoop (first count : W) := (generatedRange first count).getD []
def lexLoop (xs : List W) (s : W) (t : Octets) :=
  (folded xs (fun a i => number_step a i t) s).getD 9
def fitsLoop (xs : List W) (s : Bool × W) (t : Octets) (lim : W) :=
  (folded xs (fun a i => fits_step a i t lim) s).getD (false,0)

-- ACTUAL

theorem loopAgreement (xs : Octets) : actualKind xs = number_kind xs := by
  unfold actualKind number_kind
  simp only [rangeLoop,generatedExact,Option.getD_some,lexLoop,fitsLoop,foldedRange,
    __comb_fold_number_step_i_i_y,__comb_fold_fits_step_i_T2_b_i__y_i]

  rfl

-- SCAN_BYTE

def Stop : Octets → Prop
  | [] => True
  | b::_ => is_number_byte (b.setWidth 64) = false


-- The lexer uses a clamped wrapping subtraction for the loop variant.
-- Reject a projection whose fuel disagrees with the inspected rank.
def rank (xs : Octets) (i : W) := (from_zero (sizeW xs - i)).toInt

theorem rankExact (xs : Octets) (size : xs.length < 2^63)
    (i : W) (k : Nat) (pos : i.toInt = k) (le : k ≤ xs.length) :
    rank xs i = ((xs.length-k : Nat) : Int) := by
  have len := byteLength xs size
  have ok := space (sizeW xs) i (by omega) (by omega)
  unfold room at ok
  simp only [rank,from_zero,BitVec.slt_eq_decide,ok,show (0:W).toInt = 0 by decide,
    decide_eq_false (show ¬ (sizeW xs).toInt - i.toInt < 0 by omega),Bool.false_eq_true,ite_false]
  omega

def scan (xs : Octets) : Nat → W → Option W
  | 0,_ => none
  | fuel+1,i =>
    if rank xs i = (fuel:Int) then
      if (sizeW xs).sle i then some i
      else if is_number_byte (bin_byte_u xs i) then
        if bump i then scan xs fuel (i+1) else none
      else some i
    else none

def number_end (xs : Octets) (i : W) :=
  (scan xs ((xs.length - i.toInt.toNat)+1) i).getD 0

def readSlice (xs : Octets) (i j : W) : Option Octets :=
  if 0 ≤ i.toInt ∧ i.toInt ≤ j.toInt ∧ j.toInt ≤ xs.length then
    some ((xs.drop i.toInt.toNat).take (j.toInt - i.toInt).toNat)
  else none

-- ROUTE

theorem segment (xs : Octets) (size : xs.length < 2^63) (bs rest : Octets)
    (i : W) (k : Nat) (pos : i.toInt = k) (le : k ≤ xs.length)
    (eq : xs.drop k = bs ++ rest)
    (all : ∀ b ∈ bs, is_number_byte (b.setWidth 64) = true) (stop : Stop rest) :
    ∃ j, scan xs (xs.length-k+1) i = some j ∧ j.toInt = i.toInt + bs.length := by
  have len := byteLength xs size
  induction bs generalizing i k with
  | nil =>
    refine ⟨i,?_,by simp⟩
    rw [scan,ite_eq_left (rankExact xs size i k pos le)]
    split
    · rfl
    · rename_i h
      rw [BitVec.sle_eq_decide] at h
      have l := congrArg List.length eq
      rw [List.length_drop,List.nil_append] at l
      cases rest with
      | nil => simp at h l; omega
      | cons b tail =>
        have read : bin_byte_u xs i = b.setWidth 64 := by
          unfold bin_byte_u
          rw [byteAt xs k i pos,eq]
          rfl
        unfold Stop at stop
        rw [read,stop]
        rfl
  | cons b bs ih =>
    have l := congrArg List.length eq
    rw [List.length_drop,List.length_append,List.length_cons] at l
    have h : i.toInt < (sizeW xs).toInt := by omega
    have read : bin_byte_u xs i = b.setWidth 64 := by
      unfold bin_byte_u
      rw [byteAt xs k i pos,eq]
      rfl
    have next := advance xs len k i pos (by omega)
    obtain ⟨j,r,s⟩ := ih (i+1) (k+1) next (by omega)
      (by rw [← List.drop_drop,eq]; rfl) (fun c m => all c (by simp [m]))
    refine ⟨j,?_,by rw [List.length_cons]; omega⟩
    rw [scan,ite_eq_left (rankExact xs size i k pos le),BitVec.sle_eq_decide,
      decide_eq_false (by omega),ite_eq_right (by decide),read,all b (by simp),
      ite_eq_left rfl,ite_eq_left (increase _ _ h),show xs.length-k = xs.length-(k+1)+1 by omega,r]

theorem routed {xs : Octets} {i : W} {neg : Bool} {ds rest : Octets}
    (text : Octets → W → W × W) (size : xs.length < 2^63)
    (start : At xs i neg ds rest) (stop : Stop rest) :
    (token_at text xs i).1.toInt = i.toInt + (token neg ds).length ∧
    (token_at text xs i).2 = required neg ds ∧
    (integer xs i).map readResult = some (answer neg ds (token_at text xs i).1.toInt) := by
  obtain ⟨kind,raw⟩ := connected size start
  obtain ⟨lo,eq,ne,digits,_⟩ := start
  have len := congrArg List.length eq
  rw [List.length_drop,List.length_append] at len
  have positive : 0 < (token neg ds).length := by
    cases neg <;> simp [token]
    exact List.length_pos_iff.mpr ne
  have all : ∀ b ∈ token neg ds, is_number_byte (b.setWidth 64) = true := by
    intro b m
    have d : b = 45 ∨ b ∈ ds := by
      cases neg <;> simp [token] at m <;> simp [m]
    rcases d with rfl | d
    · decide
    · simp only [is_number_byte,digitTest,digits b d,Bool.true_or]
  obtain ⟨j,r,s⟩ := segment xs size _ _ i i.toInt.toNat (by omega) (by omega) eq all stop
  have endEq : number_end xs i = j := by rw [number_end,r]; rfl
  have slice : readSlice xs i j = some (token neg ds) := by
    rw [readSlice,ite_eq_left (by omega),eq,
        show (j.toInt-i.toInt).toNat = (token neg ds).length by omega,List.take_left]
  have dispatch : (bin_byte_u xs i == (34:W)) = false ∧
      ((bin_byte_u xs i == (45:W)) ||
        ((48:W).sle (bin_byte_u xs i) && (bin_byte_u xs i).sle 57)) = true := by
    unfold bin_byte_u
    rw [byteAt xs _ i (show i.toInt = (i.toInt.toNat:Int) by omega),eq]
    cases neg
    · cases ds with
      | nil => contradiction
      | cons b bs =>
        have d := digits b (by simp)
        have val := goodDigit _ d
        unfold value at val
        change (b.setWidth 64 == (34:W)) = false ∧
          ((b.setWidth 64 == (45:W)) ||
            ((48:W).sle (b.setWidth 64) && (b.setWidth 64).sle 57)) = true
        rw [digitTest,d,Bool.or_true]
        refine ⟨beq_eq_false_iff_ne.mpr ?_,rfl⟩
        intro bad
        have c := congrArg BitVec.toInt bad
        rw [byteValue,show (34:W).toInt = 34 by decide] at c
        omega
    · exact ⟨rfl,rfl⟩
  have result : token_at text xs i = (j,required neg ds) := by
    simp only [token_at,dispatch.1,dispatch.2,Bool.false_eq_true,ite_false,ite_true,
      endEq,slice,loopAgreement,kind]
  rw [result]
  exact ⟨s,rfl,by rw [raw]; simp [s]⟩

end DecimalResult
