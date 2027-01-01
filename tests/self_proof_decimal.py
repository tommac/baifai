"""Guarded integer prefix and whole-document result equations for all cursors.

The integer result uses the maximal ASCII digit prefix and unbounded arithmetic.
The document result shares the typed value parser. Its suffix condition uses
the actual whitespace scanner, including out-of-bounds cursor behavior.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from guarantees import digest, require
from self_proof_dispatch import PRELUDE, projection, replay
from self_proof_guarded import IMAGE, PROGRAM
from self_proof_signed import BYTE, CASES, CLAIMS, NAME, NEW, OLD
from self_proof_traversals import WALK

DOCUMENT = "json.parse"
VALUE = "json.parse_value"
SKIP = "json.skip_ws"
PINS = {NAME: NEW, DOCUMENT: "25dd7d837bb9895b1ae40be97f1c4c5359a23385b4d8dd658aff815487c57b6c"}
SHARED = {
    "bin.byte_u": BYTE,
    SKIP: "be0869fa88aa4d31e5fb58d43f8024236991178884b51f920a3d72721fc53d17",
    VALUE: "038c0246068f733d9229b3df96317ef3cea58e111acbe8572c71456e56d7fc68",
}

CURSORS = """
abbrev Parsed := Sum String (W × W)
def missing : Parsed := .inl "E_WIRE: missing digit after '-'"
def invalid : Parsed := .inl "E_WIRE: invalid JSON integer"
def eof : Parsed := .inl "E_WIRE: EOF expecting number"
def overflow : Parsed := .inl "E_WIRE: integer literal overflows i64"

theorem wordRange (x : W) : -9223372036854775808 ≤ x.toInt ∧ x.toInt < 9223372036854775808 := by
  have := BitVec.toInt_lt (x:=x)
  have := BitVec.le_toInt x
  omega

theorem byteLength (xs : Octets) (fits : xs.length < 2^63) :
    (sizeW xs).toInt = (xs.length : Int) := by
  have h := @BitVec.toInt_ofNat 64 xs.length
  exact h.trans (Int.bmod_eq_of_le (by omega) (by omega))

theorem signedLookup (i : W) (k : Nat) (pos : i.toInt = k) : i.toNat = k := by
  have h := wordRange i
  have eq := congrArg BitVec.toNat (BitVec.ofInt_toInt (x:=i))
  rw [BitVec.toNat_ofInt] at eq
  omega

theorem byteAt (xs : Octets) (k : Nat) (i : W) (pos : i.toInt = k) :
    octet xs i = (xs.drop k).head?.map (BitVec.setWidth 64) := by
  unfold octet readAt
  rw [ite_eq_right (by omega),signedLookup i k pos,List.head?_eq_getElem?,List.getElem?_drop,Nat.add_zero]

theorem advance (xs : Octets) (len : (sizeW xs).toInt = xs.length)
    (k : Nat) (i : W) (pos : i.toInt = k) (before : k < xs.length) :
    (i+1).toInt = ((k+1 : Nat) : Int) := by
  have h := wordRange (sizeW xs)
  rw [BitVec.toInt_add,show (1 : W).toInt = 1 by decide,
      Int.bmod_eq_of_le (by omega) (by omega)]
  omega

theorem byteValue (b : BitVec 8) : (b.setWidth 64).toInt = (b.toNat : Int) := by
  have lt := b.isLt
  have eq : b.setWidth 64 = BitVec.ofNat 64 b.toNat := by
    apply BitVec.eq_of_toNat_eq
    rw [BitVec.toNat_setWidth, BitVec.toNat_ofNat]
  rw [eq]
  exact (@BitVec.toInt_ofNat 64 b.toNat).trans (Int.bmod_eq_of_le (by omega) (by omega))

def isDigit (b : BitVec 8) := 48 ≤ b.toNat && b.toNat ≤ 57
def value (b : BitVec 8) : Int := (b.toNat : Int)-48
def prefixDigits (xs : Octets) : List Int := (xs.takeWhile isDigit).map value

theorem goodDigit (b : BitVec 8) (h : isDigit b = true) : 0 ≤ value b ∧ value b ≤ 9 := by
  simp [isDigit] at h
  unfold value
  omega

theorem digitTest (b : BitVec 8) :
    ((48 : W).sle (b.setWidth 64) && (b.setWidth 64).sle 57) = isDigit b := by
  rw [BitVec.sle_eq_decide, BitVec.sle_eq_decide, byteValue,
      show (48 : W).toInt = 48 by decide,show (57 : W).toInt = 57 by decide]
  apply Bool.eq_iff_iff.mpr
  simp [isDigit]
  omega

theorem prefixGood (xs : Octets) : ∀ d ∈ prefixDigits xs, 0 ≤ d ∧ d ≤ 9 := by
  induction xs with
  | nil => simp [prefixDigits]
  | cons b bs ih =>
    by_cases good : isDigit b = true
    · simp only [prefixDigits, List.takeWhile_cons, good, ite_true, List.map_cons, List.mem_cons]
      intro d h
      rcases h with rfl | tail
      · exact goodDigit b good
      · exact ih _ tail
    · simp [prefixDigits,good]
"""


DIGITS = """
def finish (neg : Bool) (acc i : W) : Parsed :=
  .inr ((if neg then acc else 0-acc), i)

def tooBig (neg : Bool) (acc d : W) :=
  acc.slt (-922337203685477580) ||
  (acc == (-922337203685477580 : W) && (if neg then (8 : W) else 7).slt d)

def step (xs : Octets) (neg : Bool) (i acc _ : W) : Sum Parsed (W × W × W) :=
  if (sizeW xs).sle i then .inl (finish neg acc i)
  else
    let c := bin_byte_u xs i
    if (48 : W).sle c && c.sle 57 then
      let d := c-48
      if tooBig neg acc d then .inl overflow
      else .inr (i+1, acc*10-d, sizeW xs - (i+1))
    else .inl (finish neg acc i)

def requiredDigits (neg : Bool) (ds : List Int) (a : Int) (k : Nat) : Parsed :=
  let m := magnitude ds a
  if m ≤ bound neg then .inr (BitVec.ofInt 64 (signValue neg m),BitVec.ofNat 64 (k+ds.length))
  else overflow

theorem atStop (neg : Bool) (i acc : W) (k : Nat) (a : Int)
    (pos : i.toInt = k) (v : acc.toInt = -a) (lo : 0 ≤ a) (hi : a ≤ bound neg) :
    finish neg acc i = requiredDigits neg [] a k := by
  have index : BitVec.ofNat 64 k = i := by
    apply BitVec.eq_of_toNat_eq
    have h := wordRange i
    rw [BitVec.toNat_ofNat]
    have := signedLookup i k pos
    omega
  simp only [finish, requiredDigits, magnitude, ite_eq_left hi, List.length_nil, Nat.add_zero, index]
  congr 2
  apply BitVec.eq_of_toInt_eq
  cases neg <;> simp only [Bool.false_eq_true,ite_true,ite_false,signValue,BitVec.toInt_sub,
      BitVec.toInt_ofInt,v,show (0 : W).toInt = 0 by decide]
  · rw [Int.zero_sub,Int.neg_neg]
  · unfold bound at hi
    simp only [ite_true] at hi
    rw [Int.bmod_eq_of_le (by omega) (by omega)]

theorem valueOfByte (b : BitVec 8) (good : isDigit b = true) :
    (b.setWidth 64 - 48).toInt = value b := by
  have := goodDigit b good
  unfold value at *
  rw [BitVec.toInt_sub,byteValue,show (48 : W).toInt = 48 by decide,
      Int.bmod_eq_of_le (by omega) (by omega)]

theorem rangeTest (neg : Bool) (a : Int) (acc d : W) (v : acc.toInt = -a)
    (digits : 0 ≤ d.toInt ∧ d.toInt ≤ 9) :
    tooBig neg acc d = true ↔ bound neg < 10*a+d.toInt := by
  rw [← cutoff neg a d.toInt digits]
  cases neg <;> simp only [tooBig, Bool.or_eq_true, Bool.and_eq_true, beq_iff_eq, ← BitVec.toInt_inj,
    BitVec.slt_eq_decide, decide_eq_true_eq, v, show (-922337203685477580 : W).toInt = -922337203685477580 by decide,
    show (8 : W).toInt = 8 by decide, show (7 : W).toInt = 7 by decide, reject, Bool.false_eq_true,
    ite_true,ite_false]

theorem safeProduct (neg : Bool) (a : Int) (acc d : W) (v : acc.toInt = -a)
    (good : 0 ≤ d.toInt ∧ d.toInt ≤ 9) (lo : 0 ≤ a) (hi : 10*a+d.toInt ≤ bound neg) :
    (acc*10-d).toInt = -(10*a+d.toInt) := by
  have boundMax : bound neg ≤ 9223372036854775808 := by cases neg <;> decide
  rw [BitVec.toInt_sub, BitVec.toInt_mul, v, show (10 : W).toInt = 10 by decide,
      Int.bmod_eq_of_le (n := -a*10) (by omega) (by omega),Int.bmod_eq_of_le (by omega) (by omega)]
  omega

theorem scanDigits (xs : Octets) (len : (sizeW xs).toInt = xs.length) (neg : Bool)
    (rest : Octets) (k : Nat) (i acc rank : W) (a : Int)
    (pos : i.toInt = k) (drop : xs.drop k = rest) (size : k + rest.length = xs.length)
    (v : acc.toInt = -a) (lo : 0 ≤ a) (hi : a ≤ bound neg) :
    walk (step xs neg) (rest.length+1) i acc rank =
      some (requiredDigits neg (prefixDigits rest) a k) := by
  induction rest generalizing k i acc rank a with
  | nil =>
    have done : (sizeW xs).sle i = true := by rw [BitVec.sle_eq_decide]; simp at size; simp [pos,len,size]
    rw [List.length_nil,walk,step,ite_eq_left done]
    exact congrArg some (atStop neg i acc k a pos v lo hi)
  | cons b bs ih =>
    rw [List.length_cons] at size
    have more : (sizeW xs).sle i ≠ true := by rw [BitVec.sle_eq_decide]; simp [pos,len]; omega
    have c : bin_byte_u xs i = b.setWidth 64 := by
      unfold bin_byte_u
      rw [byteAt xs k i pos, drop]
      rfl
    rw [List.length_cons,walk,step,ite_eq_right more]
    dsimp only
    rw [c,digitTest]
    by_cases h : isDigit b = true
    · have ds : prefixDigits (b::bs) = value b :: prefixDigits bs := by simp [prefixDigits,h]
      rw [ite_eq_left h,ds]
      let d := b.setWidth 64 - 48
      have digits : 0 ≤ d.toInt ∧ d.toInt ≤ 9 := by rw [valueOfByte b h]; exact goodDigit b h
      have nextPos : 0 ≤ 10*a+d.toInt := by omega
      have check := rangeTest neg a acc d v digits
      rw [← valueOfByte b h]
      by_cases bad : tooBig neg acc d = true
      · rw [ite_eq_left bad]
        have past := check.mp bad
        have grows := monotoneDigits _ _ nextPos (prefixGood bs)
        unfold d at grows past
        unfold requiredDigits
        rw [magnitude]
        dsimp only
        rw [ite_eq_right (by omega)]
      · rw [ite_eq_right bad]
        have ok : 10*a+d.toInt ≤ bound neg := by have := mt check.mpr bad; omega
        have tail : xs.drop (k+1) = bs := by rw [← List.drop_drop,drop]; rfl
        have go := ih (k+1) (i+1) (acc*10-d) (sizeW xs - (i+1)) (10*a+d.toInt)
          (advance xs len k i pos (by omega)) tail (by omega)
          (safeProduct neg a acc d v digits lo ok) nextPos ok
        dsimp only
        rw [go]
        unfold requiredDigits
        rw [magnitude,List.length_cons,show k+((prefixDigits bs).length+1) = k+1+(prefixDigits bs).length by omega]
    · have ds : prefixDigits (b::bs) = [] := by simp [prefixDigits,h]
      rw [ite_eq_right h,ds]
      exact congrArg some (atStop neg i acc k a pos v lo hi)
"""


INTEGER = """
def parseFrom (xs : Octets) (i : W) (neg : Bool) :=
  match octet xs i with
  | none => some missing
  | some first =>
    if (48 : W).sle first && first.sle 57 then
      walk (step xs neg) (steps i (sizeW xs)+1) i 0 (sizeW xs-i)
    else some invalid

def requiredTail (neg : Bool) (k : Nat) : Octets → Parsed
  | [] => missing
  | b :: bs => if isDigit b then requiredDigits neg (prefixDigits (b::bs)) 0 k else invalid

def number (xs : Octets) (i : W) : Parsed :=
  if i.toInt < 0 then eof
  else
    let k := i.toInt.toNat
    match xs.drop k with
    | [] => eof
    | b::bs => if b = 45 then requiredTail true (k+1) bs else requiredTail false k (b::bs)

theorem tailResult (xs : Octets) (len : (sizeW xs).toInt = xs.length) (neg : Bool)
    (k : Nat) (i : W) (pos : i.toInt = k) (ok : k ≤ xs.length) :
    parseFrom xs i neg = some (requiredTail neg k (xs.drop k)) := by
  unfold parseFrom
  rw [byteAt xs k i pos]
  cases h : xs.drop k with
  | nil => rfl
  | cons b bs =>
    have size : k + (b::bs).length = xs.length := by rw [← h,List.length_drop]; omega
    have fuel : steps i (sizeW xs) = (b::bs).length := by unfold steps; rw [pos,len]; omega
    dsimp only [List.head?,Option.map]
    rw [digitTest,requiredTail]
    split
    · rw [fuel]
      exact scanDigits xs len neg (b::bs) k i 0 _ 0 pos h size (by decide) (by decide)
        (by cases neg <;> decide)
    · rfl

theorem signByte (b : BitVec 8) : (b.setWidth 64 == 45) = (b == 45) := by
  apply Bool.eq_iff_iff.mpr
  simp only [beq_iff_eq,← BitVec.toNat_inj,BitVec.toNat_setWidth,
             show (45 : W).toNat = 45 by decide,show (45 : BitVec 8).toNat = 45 by decide]
  have := b.isLt
  omega

theorem integerResult (xs : Octets) (i : W) (fits : xs.length < 2^63) :
    integer xs i = some (number xs i) := by
  have len := byteLength xs fits
  change (match octet xs i with
    | none => some eof
    | some c => parseFrom xs (if c == 45 then i+1 else i) (c == 45)) = _
  unfold number
  by_cases neg : i.toInt < 0
  · have h : octet xs i = none := by simp [octet,readAt,neg]
    rw [h,ite_eq_left neg]
  let k := i.toInt.toNat
  have pos : i.toInt = k := by unfold k; omega
  rw [byteAt xs k i pos,ite_eq_right neg]
  dsimp only
  cases h : xs.drop k with
  | nil => rfl
  | cons b bs =>
    have lt : k < xs.length := by
      have q := congrArg List.length h
      rw [List.length_drop, List.length_cons] at q
      omega
    dsimp only [List.head?,Option.map]
    rw [signByte]
    by_cases minus : b = 45
    · have tail : xs.drop (k+1) = bs := by rw [← List.drop_drop,h]; rfl
      have ok := tailResult xs len true (k+1) (i+1) (advance xs len k i pos lt) lt
      rw [tail] at ok
      simp only [minus, beq_self_eq_true, ite_true]
      exact ok
    · have ok := tailResult xs len false k i pos (by omega)
      rw [h] at ok
      simp only [show (b == 45) = false by simpa using minus, Bool.false_eq_true, ite_false, ite_eq_right minus]
      exact ok

-- Check the mathematical value and cursor, in addition to the returned bits.
abbrev Numeric := Sum String (Int × Int)
def readResult : Parsed → Numeric
  | .inl s => .inl s
  | .inr p => .inr (p.1.toInt,p.2.toInt)

def mathematical (neg : Bool) (k : Nat) : Octets → Numeric
  | [] => .inl "E_WIRE: missing digit after '-'"
  | b::bs =>
    if isDigit b then
      let ds := prefixDigits (b::bs)
      let m := magnitude ds 0
      if bound neg < m then .inl "E_WIRE: integer literal overflows i64"
      else .inr (signValue neg m,(k : Int) + ds.length)
    else .inl "E_WIRE: invalid JSON integer"

def readNumber (xs : Octets) (pos : Int) : Numeric :=
  if pos < 0 then .inl "E_WIRE: EOF expecting number"
  else
    let k := pos.toNat
    match xs.drop k with
    | [] => .inl "E_WIRE: EOF expecting number"
    | b::bs => if b = 45 then mathematical true (k+1) bs else mathematical false k (b::bs)

theorem mathematicalTail (neg : Bool) (k : Nat) (xs : Octets) (fits : k + xs.length < 2^63) :
    readResult (requiredTail neg k xs) = mathematical neg k xs := by
  cases xs with
  | nil => rfl
  | cons b bs =>
    rw [requiredTail, mathematical]
    split
    · dsimp only [requiredDigits]
      have positive := monotoneDigits _ 0 (by decide) (prefixGood (b::bs))
      have lim : (prefixDigits (b::bs)).length ≤ (b::bs).length := by
        unfold prefixDigits
        rw [List.length_map]
        exact (List.takeWhile_prefix isDigit).length_le
      have len : (BitVec.ofNat 64 (k+(prefixDigits (b::bs)).length)).toInt =
          (k : Int) + (prefixDigits (b::bs)).length := by
        refine (@BitVec.toInt_ofNat 64 _).trans ?_
        rw [Int.bmod_eq_of_le (by omega) (by omega)]
        omega
      split
      · rename_i boundOk
        rw [ite_eq_right (by omega), readResult, BitVec.toInt_ofInt, len]
        cases neg <;> simp only [signValue, bound, Bool.false_eq_true, ite_true,ite_false] at *
        all_goals rw [Int.bmod_eq_of_le (by omega) (by omega)]
      · rw [ite_eq_left (by omega)]
        rfl
    · rfl

theorem exactInteger (xs : Octets) (i : W) (fits : xs.length < 2^63) :
    (integer xs i).map readResult = some (readNumber xs i.toInt) := by
  rw [integerResult xs i fits,Option.map_some]
  unfold readNumber number
  split
  · rfl
  dsimp only
  cases h : xs.drop i.toInt.toNat with
  | nil => rfl
  | cons b bs =>
    have size := congrArg List.length h
    rw [List.length_drop, List.length_cons] at size
    dsimp only
    split
    · exact congrArg some (mathematicalTail true _ bs (by omega))
    · exact congrArg some (mathematicalTail false _ (b::bs) (by rw [List.length_cons]; omega))
"""


WHITESPACE = """
abbrev Nodes := List (W × W × String × List W × (String → Option W))
abbrev ValueParser := Octets → W → Nodes → Sum String (W × W × Nodes)
abbrev Document := Sum String (W × Nodes)

def white (b : BitVec 8) := b == 32 || b == 10 || b == 13 || b == 9
def isWS (c : W) := (c == 32 || c == 10) || (c == 13 || c == 9)
def wsStage (xs : Octets) (i : W) (_ : Unit) (_ : W) : Sum W (W × Unit × W) :=
  if (sizeW xs).sle i then .inl i
  else if isWS (bin_byte_u xs i) then .inr (i+1,(),sizeW xs-(i+1))
       else .inl i

def validEnd (xs : Octets) (i : W) : Prop :=
  0 ≤ i.toInt ∧ i.toInt ≤ xs.length ∧ (xs.drop i.toInt.toNat).all white = true
instance (xs : Octets) (i : W) : Decidable (validEnd xs i) := by
  unfold validEnd
  infer_instance

theorem whiteByte (b : BitVec 8) : isWS (b.setWidth 64) = white b := by
  apply Bool.eq_iff_iff.mpr
  simp only [isWS, white, Bool.or_eq_true,beq_iff_eq,← BitVec.toNat_inj,BitVec.toNat_setWidth]
  have small := b.isLt
  rw [Nat.mod_eq_of_lt (by omega : b.toNat < 2^64)]
  change (b.toNat = 32 ∨ b.toNat = 10) ∨ b.toNat = 13 ∨ b.toNat = 9 ↔
      ((b.toNat = 32 ∨ b.toNat = 10) ∨ b.toNat = 13) ∨ b.toNat = 9
  simp [or_assoc]

theorem wsWalk (xs : Octets) (len : (sizeW xs).toInt = xs.length)
    (rest : Octets) (k : Nat) (i rank : W)
    (pos : i.toInt = k) (drop : xs.drop k = rest) (size : k + rest.length = xs.length) :
    ∃ endPos, walk (wsStage xs) (rest.length+1) i () rank = some endPos ∧
      (endPos = sizeW xs ↔ rest.all white = true) := by
  induction rest generalizing k i rank with
  | nil =>
    have eq : i = sizeW xs := by apply BitVec.eq_of_toInt_eq; simp at size; simp [pos,len,size]
    have done : (sizeW xs).sle i = true := by rw [eq,BitVec.sle_eq_decide]; simp
    rw [List.length_nil,walk,wsStage,ite_eq_left done]
    exact ⟨i,rfl,by simp [eq]⟩
  | cons b bs ih =>
    rw [List.length_cons] at size
    have more : (sizeW xs).sle i ≠ true := by rw [BitVec.sle_eq_decide]; simp [pos,len]; omega
    have c : bin_byte_u xs i = b.setWidth 64 := by
      unfold bin_byte_u
      rw [byteAt xs k i pos,drop]
      rfl
    rw [List.length_cons,walk,wsStage,ite_eq_right more,c,whiteByte,List.all_cons]
    by_cases h : white b = true
    · rw [ite_eq_left h]
      have tail : xs.drop (k+1) = bs := by rw [← List.drop_drop,drop]; rfl
      rw [h,Bool.true_and]
      exact ih (k+1) (i+1) (sizeW xs-(i+1)) (advance xs len k i pos (by omega)) tail (by omega)
    · rw [ite_eq_right h]
      have ne : i ≠ sizeW xs := by unfold Ne; rw [← BitVec.toInt_inj]; omega
      exact ⟨i,rfl,by simp [ne,h]⟩

theorem skipSuffix (xs : Octets) (len : (sizeW xs).toInt = xs.length) (i : W) :
    ∃ endPos, skip xs i = some endPos ∧ (endPos = sizeW xs ↔ validEnd xs i) := by
  let rank := if (sizeW xs-i).slt 0 then 0 else sizeW xs-i
  change ∃ p, walk (wsStage xs) (steps i (sizeW xs)+1) i () rank = some p ∧ _
  by_cases negative : i.toInt < 0
  · have absent : bin_byte_u xs i = 0 := by simp [bin_byte_u,octet,readAt,negative]
    have more : (sizeW xs).sle i ≠ true := by rw [BitVec.sle_eq_decide]; simp [len]; omega
    have ne : i ≠ sizeW xs := by unfold Ne; rw [← BitVec.toInt_inj]; omega
    have invalidEnd : ¬validEnd xs i := fun e => (by have := e.1; omega)
    rw [walk,wsStage,ite_eq_right more,absent]
    exact ⟨i,rfl,by simp [ne,invalidEnd]⟩
  by_cases beyond : (xs.length : Int) < i.toInt
  · have done : (sizeW xs).sle i = true := by rw [BitVec.sle_eq_decide]; simp [len]; omega
    have ne : i ≠ sizeW xs := by unfold Ne; rw [← BitVec.toInt_inj]; omega
    have invalidEnd : ¬validEnd xs i := fun e => (by have := e.2.1; omega)
    rw [walk,wsStage,ite_eq_left done]
    exact ⟨i,rfl,by simp [ne,invalidEnd]⟩
  have count : steps i (sizeW xs) = (xs.drop i.toInt.toNat).length := by
    rw [steps,len,List.length_drop]
    omega
  rw [count]
  have ok : validEnd xs i ↔ (xs.drop i.toInt.toNat).all white = true :=
    ⟨fun h => h.2.2, fun h => ⟨by omega, by omega, h⟩⟩
  simp only [ok]
  exact wsWalk xs len _ _ i rank (by omega) rfl (by rw [List.length_drop]; omega)
"""


DOCUMENT_RESULT = """
def complete (parse : ValueParser) (xs : Octets) : Document :=
  match parse xs 0 [] with
  | .inl e => .inl e
  | .inr (root,cursor,nodes) =>
    if validEnd xs cursor then .inr (root,nodes)
    else .inl "E_WIRE: trailing bytes after JSON document"

theorem documentResult (parse : ValueParser) (xs : Octets) (fits : xs.length < 2^63) :
    document parse (fun s i => (skip s i).getD 0) xs = complete parse xs := by
  unfold document complete
  dsimp only
  cases parse xs 0 [] with
  | inl e => rfl
  | inr result =>
    rcases result with ⟨root,i,nodes⟩
    obtain ⟨p,walked,endTest⟩ := skipSuffix xs (byteLength xs fits) i
    dsimp only
    simp only [walked,Option.getD_some,beq_iff_eq,endTest]
"""


def kernel_test(folder, nodes):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    lines = [PRELUDE, WALK.split("def positions")[0], CLAIMS.split("theorem exactStep")[0]]

    def observed(name, signature, loop=None, deps=()):
        body, actual = projection(nodes[name], refs, loop)
        require({n["bind"] for n in actual} == set(deps), ("changed decimal calls", name))
        lines.append(f"def {signature} := {body}")

    observed("bin.byte_u", "bin_byte_u (x0 : Octets) (x1 : W) : W")
    lines.append(CURSORS)
    observed(NAME, "integer (x0 : Octets) (x1 : W) : Option Parsed", (7, "%0"), ["bin.byte_u"])
    lines.extend([DIGITS, INTEGER])
    observed(SKIP, "skip (x0 : Octets) (x1 : W) : Option W", (1, "%0"), ["bin.byte_u"])
    lines.append(WHITESPACE)
    observed(DOCUMENT, "document (json_parse_value : ValueParser) (json_skip_ws : Octets → W → W) "
             "(x0 : Octets) : Document", deps=(VALUE, SKIP))
    lines.append(DOCUMENT_RESULT)
    claims = {"cutoff", "monotoneDigits", "wordRange", "byteLength", "signedLookup", "byteAt",
              "advance", "byteValue", "goodDigit", "digitTest", "prefixGood", "atStop", "valueOfByte",
              "rangeTest", "safeProduct", "scanDigits", "tailResult", "signByte", "integerResult",
              "mathematicalTail", "exactInteger", "whiteByte", "wsWalk", "skipSuffix", "documentResult"}
    lines.extend("#print axioms " + n for n in sorted(claims))
    return replay(folder, "Decimal", lines, claims, "inspected_integer_and_document_under_shared_value_parser")


def select(view):
    require(not view["partial"] and view["ir_version"] == 2, "partial guarded decimal selection")
    pins = {**PINS, **SHARED}
    nodes = {n["bind"]: n for n in view["declarations"] if n.get("bind") in pins}
    for name, pin in pins.items():
        fn = nodes[name]
        fields = {"bind", "k", "eff", "in", "out", "body", "node_id"}
        if name == VALUE:
            fields.add("dec")
        require(set(fn) == fields and fn["k"] == "fn" and not fn["eff"] and fn["node_id"] == pin
                and view["aliases"][name] == "#" + pin, ("unrecognized decimal dependency", name))
    return nodes


def cases():
    tests = {}
    pair = "(+ S (* I I))"
    for tag, (text, cursor, expected) in {**CASES,
            "minusOffset": ("x-", 1, "E_WIRE: missing digit after '-'"),
            "separator": ("x123\x00", 1, (123, 4)),
            "minusOutside": ("-42", -1, "E_WIRE: EOF expecting number"),
            "beyond": ("+1", 2, "E_WIRE: EOF expecting number"),
            "manyZeros": ("0"*80+"7-", 0, (7, 81)),
            "emptyLarge": ("", (1 << 63)-1, "E_WIRE: EOF expecting number"),
            "delimiter": (" 123", 0, "E_WIRE: invalid JSON integer"),
            "repeatedSign": ("--1", 0, "E_WIRE: invalid JSON integer"),
    }.items():
        answer = (f"(err {pair} {json.dumps(expected)})" if isinstance(expected, str) else
                  f"(ok {pair} (tup {expected[0]} {expected[1]}))")
        tests[tag] = f'(assert (== (@{NAME} b"{text.encode().hex()}" {cursor}) {answer}))'
    trailing = "E_WIRE: trailing bytes after JSON document"
    for tag, text, expected in [
        ("suffix", b"-42 \t\r\n", -42),
        ("spacedZero", b" \t 0 \n", 0),
        ("maxDoc", b"9223372036854775807", (1 << 63)-1),
        ("minDoc", b"-9223372036854775808", -(1 << 63)),
        ("overflowDoc", b"9223372036854775808 ", "E_WIRE: integer literal overflows i64"),
        ("underflowDoc", b"-9223372036854775809 ", "E_WIRE: integer literal overflows i64"),
        ("firstError", b"- 4", "E_WIRE: invalid JSON integer"),
        ("noValue", b" \t\n", "E_WIRE: unexpected EOF in JSON"),
        ("secondValue", b"1 2", trailing),
        ("extraByte", b"42\xff", trailing),
        ("wrongSpace", b"42\x0b", trailing),
    ]:
        answer = (f"(err Doc {json.dumps(expected)})" if isinstance(expected, str) else
                  f'(ok Doc (tup 0 (list Node (tup 2 {expected} "" (list_new I) (map_new S I)))))')
        tests[tag] = f'(assert (== (@{DOCUMENT} b"{text.hex()}") {answer}))'
    return tests


# Target one implementation per clone. Every clone runs against an unchanged
# expectation from the passing fixture and uses the original callees.
WRONG = {
    "emptyLarge": (NAME, 2, 2, "other EOF"),
    "minusOffset": (NAME, 7, 3, "$1"),
    "repeatedSign": (NAME, 16, 2, "other malformed input"),
    "prefixed": (NAME, 23, 3, "%22"),
    "separator": (NAME, 24, 3, "$1"),
    "tooHigh": (NAME, 33, 4, 8),
    "minOk": (NAME, 33, 3, 7),
    "short": (NAME, 39, 3, 9),
    "suffix": (DOCUMENT, 6, 4, 0),
    "secondValue": (DOCUMENT, 9, 1, "ne"),
    "spacedZero": (DOCUMENT, 10, 2, 1),
    "firstError": (DOCUMENT, 1, 4, 2),
}


def mutate(tag, fn):
    name, reg, field, bad = WRONG[tag]
    changed = deepcopy(fn)
    require(fn["bind"] == name, tag)
    changed["bind"] = "wrong." + tag
    instruction, = [i for b in changed["body"]["b"] for i in b["i"] if i[0] == reg]
    require(instruction[field] != bad, ("unchanged decimal control", tag))
    instruction[field] = bad
    return changed


def exercise(run, path, program, names, fail=False):
    done = run("run", path, "--no-cache", fail=fail)
    rows = done["tests"]
    require(done["program_id"] == program and done["success"] is not fail and len(rows) == len(names)
            and {x["name"] for x in rows} == set(names), "incomplete decimal examples")
    for r in rows:
        require(r["status"] == "failed" and r["diagnostic"]["code"] == "E_TEST_ASSERT"
                if fail else r["status"] == "passed", r)


def controls(run, guest, folder, raw, nodes):
    wire = run("inspect", raw, "--source")
    defs = {f["bind"]: f for f in wire["declarations"] if f.get("bind") in PINS}
    rows = [f for f in wire["declarations"] if f["k"] != "test"]
    for f in wire["declarations"]:
        tag = f.get("bind")
        if f["k"] == "test" and tag in WRONG:
            name = WRONG[tag][0]
            call, = [i for b in f["body"]["b"] for i in b["i"] if i[1] == "call"]
            require(call[2] == "@" + name, tag)
            call[2] = "@wrong." + tag
            rows.extend([mutate(tag, defs[name]), f])
    wire["declarations"] = rows
    src, bad = folder / "wrong.json", folder / "wrong.bf"
    src.write_text(json.dumps(wire, sort_keys=True, separators=(",", ":"))+"\n")
    built = run("self-build", src, bad, "--compiler", guest, "--cross-check")
    view = run("inspect", bad)
    require(built["success"] and built["cross_checked"] and built["compiler_sha256"] == digest(guest)
            and built["wire_sha256"] == digest(src) and built["sha256"] == digest(bad)
            and built["program_id"] == view["program_id"] and select(view) == nodes,
            "incomplete wrong decimal build")
    for tag, (name, *_) in WRONG.items():
        actual, = [f for f in view["declarations"] if f.get("bind") == "wrong." + tag]
        require(actual["node_id"] != nodes[name]["node_id"]
                and actual == dict(mutate(tag, nodes[name]), node_id=actual["node_id"]), tag)
    exercise(run, bad, view["program_id"], WRONG, fail=True)
    return dict(program_id=view["program_id"], wrong_sha256=digest(bad), rejected=sorted(WRONG))


def check_decimal(cli, guest, root, module, lean, guarded):
    folder = root / "decimal"
    folder.mkdir(exist_ok=True)
    image = root / "guarded" / "progress.bf"
    require(guarded["strict"] == "proven" and guarded["program_id"] == PROGRAM
            and guarded["candidate_sha256"] == digest(image) == IMAGE and module["aliases"][NAME] == "#" + OLD
            and all(guarded["proved_functions"].get(n) == pin for n, pin in {**PINS, **SHARED}.items()),
            "unproved or stale decimal image")

    def run(*args, fail=False):
        proc = subprocess.run([cli, *args, "--json", "--full"], text=True, stdout=subprocess.PIPE,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest), LEAN_NUM_THREADS="1"), timeout=90)
        require(proc.returncode == int(fail), (args, proc.stdout[:750]))
        reply = json.loads(proc.stdout)
        require(not reply.get("omitted"), "incomplete decimal evidence")
        return reply

    view = run("inspect", image)
    require(view["program_id"] == PROGRAM, "changed guarded decimal image")
    nodes = select(view)
    tests = cases()
    code = ["!bf2 decimal", '!use "progress.bf" (' + " ".join("@" + n for n in nodes) + ")",
            "type Node = (* I I S [I] {S I})", "type Doc = (+ S (* I [Node]))"]
    code.extend(f"test {tag}: {assertion}" for tag, assertion in tests.items())
    src, raw = folder / "sample.bfc", folder / "sample.bf"
    src.write_text("\n".join(code)+"\n")
    build = run("assemble", src, raw, "--link", image)
    inspected = run("inspect", raw)
    require(build["success"] and not build["diagnostics"] and build["guest"]["cross_checked"]
            and build["guest"]["compiler_sha256"] == digest(guest) and build["guest"]["sha256"] == digest(raw)
            and build["guest"]["program_id"] == inspected["program_id"] == build["program_id"]
            and select(inspected) == nodes, "changed linked decimal subject")
    exercise(run, raw, inspected["program_id"], tests)
    refused = controls(run, guest, folder, raw, nodes)
    kernel = kernel_test(folder, nodes) if lean else None
    return dict(covered=PINS if kernel else {}, kernel=kernel, program_id=PROGRAM, candidate_sha256=IMAGE,
                harness_sha256=digest(Path(__file__)), fixture_sha256=digest(src), examples=len(tests),
                tested_program_id=inspected["program_id"], controls=refused)
