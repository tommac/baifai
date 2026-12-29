import Std

/-!
Proofs for the record-layout and function-resolution algorithms in
`toolchain/cc.bfc`. This is a Lean model, not an extraction from the BAIFAI
implementation. It does not prove parsing, C/C++ semantic preservation, or
AArch64 emission correct.

Layout mirrors `align_up`, `fields_size`, and `field_at`: a zero array count is
one element, each field starts at `alignUp`, and the result is aligned to the
maximum field alignment. Resolution mirrors `find_func`: the first exact-type
match in declaration order wins, followed by the global namespace if needed.
-/
namespace BAIFAIProver.CCompiler

/-- BAIFAI's `(sdiv_or (n + a - 1) a 0) * a`, for positive `a`. -/
def alignUp (n a : Nat) : Nat := (n + a - 1) / a * a

/-- The quotient form makes the rounding behavior explicit. -/
theorem alignUp_eq (n a : Nat) (ha : 0 < a) :
    alignUp n a = if n % a = 0 then n else (n / a + 1) * a := by
  have hdecomp := Nat.div_add_mod n a
  have hmod := Nat.mod_lt n ha
  by_cases hz : n % a = 0
  · have hn : n / a * a = n := by
      rw [Nat.mul_comm]
      omega
    have hdiv : (n + a - 1) / a = n / a := by
      apply Nat.div_eq_of_lt_le
      · omega
      · rw [Nat.add_mul, hn]
        omega
    simp [alignUp, hdiv, hn, hz]
  · have hdiv : (n + a - 1) / a = n / a + 1 := by
      apply Nat.div_eq_of_lt_le
      · rw [Nat.add_mul]
        have hn : a * (n / a) + n % a = n := hdecomp
        rw [Nat.mul_comm (n / a) a]
        omega
      · rw [Nat.add_mul, Nat.add_mul]
        have hn : a * (n / a) + n % a = n := hdecomp
        rw [Nat.mul_comm (n / a) a]
        omega
    simp [alignUp, hdiv, hz]

theorem alignUp_le (n a : Nat) (ha : 0 < a) : n ≤ alignUp n a := by
  rw [alignUp_eq n a ha]
  have hdecomp := Nat.div_add_mod n a
  have hmod := Nat.mod_lt n ha
  split
  · omega
  · rw [Nat.add_mul]
    rw [Nat.mul_comm (n / a) a]
    omega

@[simp] theorem alignUp_mod (n a : Nat) : alignUp n a % a = 0 := by
  simp [alignUp]

structure Field where
  name : String
  size : Nat
  alignment : Nat
  count : Nat
  nonpublic : Bool
  deriving DecidableEq

/-- `cc.bfc` treats an unspecified array count as one element. -/
def extent (f : Field) : Nat := f.size * if f.count = 0 then 1 else f.count

structure Placed where
  field : Field
  offset : Nat
  deriving DecidableEq

/-- Independent reconstruction of the offsets searched by `field_at`. -/
def placeAll : List Field → Nat → List Placed
  | [], _ => []
  | f :: fs, start =>
    let offset := alignUp start f.alignment
    ⟨f, offset⟩ :: placeAll fs (offset + extent f)

/-- The running size computed by `fields_size` before its final alignment. -/
def after : List Field → Nat → Nat
  | [], start => start
  | f :: fs, start => after fs (alignUp start f.alignment + extent f)

def maxAlignFrom : List Field → Nat → Nat
  | [], alignment => alignment
  | f :: fs, alignment => maxAlignFrom fs (max alignment f.alignment)

def maxAlign (fields : List Field) : Nat := maxAlignFrom fields 1

def finalSize (fields : List Field) : Nat :=
  alignUp (after fields 0) (maxAlign fields)

def PositiveAlignments (fields : List Field) : Prop :=
  ∀ f ∈ fields, 0 < f.alignment

theorem after_lower (fields : List Field) (start : Nat)
    (positive : PositiveAlignments fields) : start ≤ after fields start := by
  induction fields generalizing start with
  | nil => simp [after]
  | cons f fs ih =>
    have hf : 0 < f.alignment := positive f (by simp)
    have hfs : PositiveAlignments fs := by
      intro x hx
      exact positive x (by simp [hx])
    have halign := alignUp_le start f.alignment hf
    have htail := ih (alignUp start f.alignment + extent f) hfs
    simp only [after]
    omega

theorem placeAll_lower (fields : List Field) (start : Nat)
    (positive : PositiveAlignments fields) (p : Placed)
    (member : p ∈ placeAll fields start) : start ≤ p.offset := by
  induction fields generalizing start with
  | nil => simp [placeAll] at member
  | cons f fs ih =>
    have hf : 0 < f.alignment := positive f (by simp)
    have hfs : PositiveAlignments fs := by
      intro x hx
      exact positive x (by simp [hx])
    simp only [placeAll, List.mem_cons] at member
    rcases member with hp | hp
    · subst p
      exact alignUp_le start f.alignment hf
    · have htail := ih (alignUp start f.alignment + extent f) hfs hp
      have halign := alignUp_le start f.alignment hf
      omega

theorem placeAll_aligned (fields : List Field) (start : Nat) (p : Placed)
    (member : p ∈ placeAll fields start) : p.offset % p.field.alignment = 0 := by
  induction fields generalizing start with
  | nil => simp [placeAll] at member
  | cons f fs ih =>
    simp only [placeAll, List.mem_cons] at member
    rcases member with hp | hp
    · subst p
      exact alignUp_mod start f.alignment
    · exact ih (alignUp start f.alignment + extent f) hp

/-- Every field ends before every later field begins. -/
theorem placeAll_nonoverlap (fields : List Field) (start : Nat)
    (positive : PositiveAlignments fields) :
    (placeAll fields start).Pairwise
      (fun p q => p.offset + extent p.field ≤ q.offset) := by
  induction fields generalizing start with
  | nil => simp [placeAll]
  | cons f fs ih =>
    have hf : 0 < f.alignment := positive f (by simp)
    have hfs : PositiveAlignments fs := by
      intro x hx
      exact positive x (by simp [hx])
    simp only [placeAll, List.pairwise_cons]
    constructor
    · intro q hq
      have htail := placeAll_lower fs (alignUp start f.alignment + extent f) hfs q hq
      exact htail
    · exact ih (alignUp start f.alignment + extent f) hfs

theorem placeAll_within_after (fields : List Field) (start : Nat)
    (positive : PositiveAlignments fields) (p : Placed)
    (member : p ∈ placeAll fields start) :
    p.offset + extent p.field ≤ after fields start := by
  induction fields generalizing start with
  | nil => simp [placeAll] at member
  | cons f fs ih =>
    have hfs : PositiveAlignments fs := by
      intro x hx
      exact positive x (by simp [hx])
    simp only [placeAll, List.mem_cons] at member
    rcases member with hp | hp
    · subst p
      exact after_lower fs (alignUp start f.alignment + extent f) hfs
    · exact ih (alignUp start f.alignment + extent f) hfs hp

theorem maxAlignFrom_positive (fields : List Field) (a : Nat) (ha : 0 < a) :
    0 < maxAlignFrom fields a := by
  induction fields generalizing a with
  | nil => exact ha
  | cons f fs ih =>
    exact ih (max a f.alignment) (Nat.lt_of_lt_of_le ha (Nat.le_max_left _ _))

theorem maxAlign_positive (fields : List Field) : 0 < maxAlign fields := by
  exact maxAlignFrom_positive fields 1 (by decide)

/-- Universal safety invariant of the modeled record layout. -/
theorem record_layout_sound (fields : List Field)
    (positive : PositiveAlignments fields) :
    (∀ p ∈ placeAll fields 0, p.offset % p.field.alignment = 0) ∧
    (placeAll fields 0).Pairwise
      (fun p q => p.offset + extent p.field ≤ q.offset) ∧
    (∀ p ∈ placeAll fields 0, p.offset + extent p.field ≤ finalSize fields) ∧
    finalSize fields % maxAlign fields = 0 := by
  refine ⟨placeAll_aligned fields 0, placeAll_nonoverlap fields 0 positive, ?_, ?_⟩
  · intro p hp
    have hwithin := placeAll_within_after fields 0 positive p hp
    have hfinal := alignUp_le (after fields 0) (maxAlign fields) (maxAlign_positive fields)
    exact Nat.le_trans hwithin hfinal
  · exact alignUp_mod (after fields 0) (maxAlign fields)

/-- The independent, name-based search corresponding to `field_at`. -/
def findField (name : String) : List Field → Nat → Option Placed
  | [], _ => none
  | f :: fs, start =>
    let offset := alignUp start f.alignment
    if f.name = name then some ⟨f, offset⟩
    else findField name fs (offset + extent f)

theorem findField_member (name : String) (fields : List Field) (start : Nat)
    (p : Placed) (found : findField name fields start = some p) :
    p ∈ placeAll fields start := by
  induction fields generalizing start with
  | nil => simp [findField] at found
  | cons f fs ih =>
    by_cases hname : f.name = name
    · simp [findField, hname] at found
      subst p
      simp [placeAll]
    · simp only [findField, hname, ↓reduceIte] at found
      have htail := ih (alignUp start f.alignment + extent f) found
      simp [placeAll, htail]

theorem findField_name (name : String) (fields : List Field) (start : Nat)
    (p : Placed) (found : findField name fields start = some p) :
    p.field.name = name := by
  induction fields generalizing start with
  | nil => simp [findField] at found
  | cons f fs ih =>
    by_cases hname : f.name = name
    · simp [findField, hname] at found
      subst p
      exact hname
    · simp only [findField, hname, ↓reduceIte] at found
      exact ih (alignUp start f.alignment + extent f) found

/-- The access search mirrors `field_nonpublic_from` in `cc.bfc`. -/
def nonpublicField (name : String) : List Field → Bool
  | [] => false
  | f :: fs => if f.name = name then f.nonpublic else nonpublicField name fs

/-- The access flag comes from the same field returned by the layout search. -/
theorem nonpublicField_matches_findField (name : String) (fields : List Field)
    (start : Nat) (p : Placed) (found : findField name fields start = some p) :
    nonpublicField name fields = p.field.nonpublic := by
  induction fields generalizing start with
  | nil => simp [findField] at found
  | cons f fs ih =>
    by_cases hname : f.name = name
    · simp [findField, hname] at found
      subst p
      simp [nonpublicField, hname]
    · simp only [findField, hname, ↓reduceIte] at found
      simp [nonpublicField, hname]
      exact ih (alignUp start f.alignment + extent f) found

/-- A successful `field_at` search returns the named field, aligned and inside
its record. -/
theorem field_at_sound (name : String) (fields : List Field) (p : Placed)
    (positive : PositiveAlignments fields)
    (found : findField name fields 0 = some p) :
    p.field.name = name ∧
    p.offset % p.field.alignment = 0 ∧
    p.offset + extent p.field ≤ finalSize fields := by
  have member := findField_member name fields 0 p found
  have all := record_layout_sound fields positive
  exact ⟨findField_name name fields 0 p found, all.1 p member, all.2.2.1 p member⟩

structure Fn (Ty : Type) where
  name : String
  space : String
  params : List Ty
  deriving DecidableEq

variable {Ty : Type} [DecidableEq Ty]

def NameMatches (f : Fn Ty) (name space : String) : Prop :=
  (f.name = name ∧ f.space = space) ∨ f.space ++ f.name = name

def Matches (f : Fn Ty) (name space : String) (args : List Ty) : Prop :=
  NameMatches f name space ∧ f.params = args

/-- Boolean form used by the executable model. -/
def nameMatches (f : Fn Ty) (name space : String) : Bool :=
  (f.name == name && f.space == space) || f.space ++ f.name == name

def matchesFn (f : Fn Ty) (name space : String) (args : List Ty) : Bool :=
  nameMatches f name space && f.params == args

theorem matchesFn_iff (f : Fn Ty) (name space : String) (args : List Ty) :
    matchesFn f name space args = true ↔ Matches f name space args := by
  simp [matchesFn, nameMatches, Matches, NameMatches]

/-- First match in declaration order, exactly as in `find_func`. -/
def findFunc (decls : List (Fn Ty)) (name space : String) (args : List Ty) :
    Option (Fn Ty) :=
  match decls with
  | [] => none
  | f :: fs => if matchesFn f name space args then some f else findFunc fs name space args

/-- A matching head is selected immediately. -/
theorem findFunc_first (f : Fn Ty) (fs : List (Fn Ty)) (name space : String)
    (args : List Ty) (present : matchesFn f name space args = true) :
    findFunc (f :: fs) name space args = some f := by
  simp [findFunc, present]

/-- A nonmatching head is skipped without changing the result. -/
theorem findFunc_skip (f : Fn Ty) (fs : List (Fn Ty)) (name space : String)
    (args : List Ty) (absent : matchesFn f name space args = false) :
    findFunc (f :: fs) name space args = findFunc fs name space args := by
  simp [findFunc, absent]

/-- A result is a declared function with exactly the requested argument types. -/
theorem findFunc_sound (decls : List (Fn Ty)) (name space : String) (args : List Ty)
    (f : Fn Ty) (found : findFunc decls name space args = some f) :
    f ∈ decls ∧ Matches f name space args := by
  induction decls with
  | nil => simp [findFunc] at found
  | cons g gs ih =>
    by_cases hg : matchesFn g name space args = true
    · simp [findFunc, hg] at found
      subst f
      exact ⟨by simp, (matchesFn_iff g name space args).mp hg⟩
    · simp [findFunc, hg] at found
      have h := ih found
      exact ⟨by simp [h.1], h.2⟩

/-- Exact-type lookup is complete: a matching declaration cannot be missed. -/
theorem findFunc_complete (decls : List (Fn Ty)) (name space : String) (args : List Ty)
    (present : ∃ f ∈ decls, matchesFn f name space args = true) :
    ∃ f, findFunc decls name space args = some f := by
  induction decls with
  | nil => simp at present
  | cons g gs ih =>
    by_cases hg : matchesFn g name space args = true
    · exact ⟨g, by simp [findFunc, hg]⟩
    · have htail : ∃ f ∈ gs, matchesFn f name space args = true := by
        obtain ⟨f, hf, hm⟩ := present
        simp only [List.mem_cons] at hf
        rcases hf with rfl | hf
        · contradiction
        · exact ⟨f, hf, hm⟩
      obtain ⟨f, hf⟩ := ih htail
      exact ⟨f, by simp [findFunc, hg, hf]⟩

/-- Try the current namespace, then the global namespace, as `find_func` does. -/
def resolve (decls : List (Fn Ty)) (name space : String) (args : List Ty) :
    Option (Fn Ty) :=
  match findFunc decls name space args with
  | some f => some f
  | none => if space = "" then none else findFunc decls name "" args

theorem resolve_sound (decls : List (Fn Ty)) (name space : String) (args : List Ty)
    (f : Fn Ty) (found : resolve decls name space args = some f) :
    f ∈ decls ∧ f.params = args ∧
      (NameMatches f name space ∨ (space ≠ "" ∧ NameMatches f name "")) := by
  unfold resolve at found
  cases hcurrent : findFunc decls name space args with
  | some g =>
    rw [hcurrent] at found
    simp at found
    subst f
    have h := findFunc_sound decls name space args g hcurrent
    exact ⟨h.1, h.2.2, Or.inl h.2.1⟩
  | none =>
    rw [hcurrent] at found
    by_cases hs : space = ""
    · simp [hs] at found
    · simp only [hs, ↓reduceIte] at found
      have h := findFunc_sound decls name "" args f found
      exact ⟨h.1, h.2.2, Or.inr ⟨hs, h.2.1⟩⟩

set_option linter.unusedSectionVars false in
theorem namespace_priority (decls : List (Fn Ty)) (name space : String) (args : List Ty)
    (f g : Fn Ty) (current : findFunc decls name space args = some f)
    (result : resolve decls name space args = some g) : g = f := by
  simp [resolve, current] at result
  exact result.symm

theorem resolve_complete (decls : List (Fn Ty)) (name space : String) (args : List Ty)
    (present :
      (∃ f ∈ decls, matchesFn f name space args = true) ∨
      (space ≠ "" ∧ ∃ f ∈ decls, matchesFn f name "" args = true)) :
    ∃ f, resolve decls name space args = some f := by
  cases hcurrent : findFunc decls name space args with
  | some f => exact ⟨f, by simp [resolve, hcurrent]⟩
  | none =>
    rcases present with current | global
    · obtain ⟨f, hf⟩ := findFunc_complete decls name space args current
      rw [hcurrent] at hf
      contradiction
    · obtain ⟨f, hf⟩ := findFunc_complete decls name "" args global.2
      exact ⟨f, by simp [resolve, hcurrent, global.1, hf]⟩

-- Concrete checks of the executable model, including zero-count normalization.
example : alignUp 0 4 = 0 ∧ alignUp 1 4 = 4 ∧ alignUp 17 8 = 24 := by decide
example : extent ⟨"items", 4, 4, 0, false⟩ = 4 := by decide
example : finalSize [⟨"x", 4, 4, 0, false⟩, ⟨"y", 8, 8, 0, true⟩] = 16 := by decide
example : findField "y" [⟨"x", 4, 4, 0, false⟩, ⟨"y", 8, 8, 0, true⟩] 0 =
    some ⟨⟨"y", 8, 8, 0, true⟩, 8⟩ := by decide
example : nonpublicField "y" [⟨"x", 4, 4, 0, false⟩, ⟨"y", 8, 8, 0, true⟩] = true := by decide
example : resolve [⟨"f", "M::", [1]⟩, ⟨"f", "N::", [1]⟩, ⟨"f", "", [5]⟩]
    "f" "N::" [1] = some ⟨"f", "N::", [1]⟩ := by decide
example : resolve [⟨"f", "M::", [1]⟩, ⟨"f", "N::", [1]⟩, ⟨"f", "", [5]⟩]
    "f" "N::" [5] = some ⟨"f", "", [5]⟩ := by decide
example : resolve [⟨"f", "M::", [1]⟩, ⟨"f", "N::", [1]⟩, ⟨"f", "", [5]⟩]
    "f" "N::" [9] = none := by decide

#print axioms record_layout_sound
#print axioms field_at_sound
#print axioms nonpublicField_matches_findField
#print axioms findFunc_first
#print axioms findFunc_skip
#print axioms findFunc_sound
#print axioms findFunc_complete
#print axioms resolve_sound
#print axioms namespace_priority
#print axioms resolve_complete

end BAIFAIProver.CCompiler
