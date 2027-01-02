/- Independent check of the one-block equality case in total SSA composition.
   The projection interns full instructions (including all operands) injectively.
   Inputs, constants and call targets are shared. Neither prefix can read $ret.
   Each operation denotes a deterministic partial state transformer. This is
   conditional partial correctness. There is no premise that the post succeeds. -/
import Std
namespace Repeat
structure Row where
  body : List Nat
  result : Nat
  post : List Nat
  rhs : Nat
  eqDst : Nat
  exit : Nat

def accepts (r : Row) : Bool :=
  r.body == r.post && r.result == r.rhs && r.eqDst == r.exit

variable {V : Type} [DecidableEq V]
abbrev File (V : Type) := Nat → V
abbrev Op (V : Type) := Nat → File V → Option (File V)

def run (step : Op V) : List Nat → File V → Option (File V)
  | [], s => some s
  | i :: is, s => (step i s).bind (run step is)

inductive Outcome where
  | refused
  | fault
  | answer (value : Bool)
  deriving DecidableEq

-- Count the top-level instructions, final equality and RET. Calls can
-- incur additional costs. Nested budgets belong to a different model.
def replay (step : Op V) (expected : V) (rhs : Nat) :
    List Nat → File V → Nat → Outcome
  | [], s, fuel => if fuel < 2 then .refused else .answer (decide (expected = s rhs))
  | _ :: _, _, 0 => .refused
  | i :: is, s, fuel+1 =>
    match step i s with
    | none => .fault
    | some t => replay step expected rhs is t fuel

theorem replayExact (step : Op V) (xs : List Nat) (s t : File V)
    (done : run step xs s = some t) (v : V) (k fuel : Nat) :
    replay step v k xs s fuel =
      if fuel < xs.length + 2 then .refused else .answer (decide (v = t k)) := by
  induction xs generalizing s fuel with
  | nil =>
    simp [run] at done
    simp [replay, done]
  | cons i xs ih =>
    cases fuel with
    | zero => simp [replay]
    | succ fuel =>
      cases h : step i s with
      | none => simp [run, h] at done
      | some u =>
        simp [run, h] at done
        simp only [replay, h, List.length_cons]
        rw [ih u done fuel]
        split <;> split <;> first | rfl | omega

theorem exact (r : Row) (valid : accepts r = true)
    (step : Op V) (s t : File V) (done : run step r.body s = some t) (fuel : Nat) :
    r.eqDst = r.exit ∧ replay step (t r.result) r.rhs r.post s fuel =
      if fuel < r.body.length + 2 then .refused else .answer true := by
  simp [accepts] at valid
  obtain ⟨⟨hp, hr⟩, he⟩ := valid
  refine ⟨he, ?_⟩
  rw [← hp, ← hr, replayExact step _ _ t done]
  simp

-- List metadata is either absent or emitted by a push. Items are the
-- decoded immutable values. The parent handle points into the same arena.
inductive Cache (V : Type) where
  | plain (items : List V)
  | pushed (parent : Nat) (last : V)

def contents (get : Nat → List V) : Cache V → List V
  | .plain xs => xs
  | .pushed h x => get h ++ [x]

def reuse (get : Nat → List V) (parent : Nat) (item : V) (candidate : Cache V) : List V :=
  match candidate with
  | .pushed h x => if h = parent ∧ x = item then contents get candidate else get parent ++ [item]
  | .plain _ => get parent ++ [item]

theorem preservesAppend (get : Nat → List V) (parent : Nat) (item : V) (c : Cache V) :
    reuse get parent item c = get parent ++ [item] := by
  cases c with
  | plain => rfl
  | pushed h x =>
    simp only [reuse]
    split
    · rename_i hm
      simp [contents, hm.1, hm.2]
    · rfl

omit [DecidableEq V] in
theorem sameTuple (decode : Nat → V) (a b : List Nat) (hit : a == b) :
    a.map decode = b.map decode := by rw [eq_of_beq hit]

-- Each marked slot must be justified by an earlier immutable prefix.
-- Nat models an address in range. Zero is reserved for unmarked values.
structure Slot (V : Type) where
  mark : Nat
  items : List V

def Valid (ar : List (Slot V)) : Prop :=
  ∀ i s, ar[i]? = some s → ∀ h, s.mark = h+1 →
    h < i ∧ ∃ p x, ar[h]? = some p ∧ s.items = p.items ++ [x]

inductive Built : List (Slot V) → Prop where
  | start : Built []
  | plain {ar} (b : Built ar) (xs : List V) : Built (ar ++ [⟨0, xs⟩])
  | push {ar} (b : Built ar) (h : Nat) (p : Slot V) (x : V) (read : ar[h]? = some p) :
    Built (ar ++ [⟨h+1, p.items ++ [x]⟩])

omit [DecidableEq V] in
theorem extend {ar : List (Slot V)} (ok : Valid ar) (new : Slot V)
    (fresh : ∀ h, new.mark = h+1 →
      h < ar.length ∧ ∃ p x, ar[h]? = some p ∧ new.items = p.items ++ [x]) :
    Valid (ar ++ [new]) := by
  intro i s read h m
  by_cases hi : i < ar.length
  · rw [List.getElem?_append_left hi] at read
    obtain ⟨hlt,p,x,hp,eq⟩ := ok i s read h m
    exact ⟨hlt,p,x,by rw [List.getElem?_append_left (Nat.lt_trans hlt hi), hp],eq⟩
  · have bound := List.getElem?_eq_some_iff.mp read
    have last : i = ar.length := by
      have len := bound.choose
      simp only [List.length_append, List.length_cons, List.length_nil] at len
      omega
    subst i
    rw [List.getElem?_append_right (by omega)] at read
    simp at read
    subst s
    obtain ⟨hlt,p,x,hp,eq⟩ := fresh h m
    exact ⟨hlt,p,x,by rw [List.getElem?_append_left hlt, hp],eq⟩

omit [DecidableEq V] in
theorem provenance {ar : List (Slot V)} (b : Built ar) : Valid ar := by
  induction b with
  | start => simp [Valid]
  | plain _ _ ih => exact extend ih _ (by simp)
  | push _ h p x read ih =>
    apply extend ih
    intro k same
    have e : k = h := Nat.succ.inj same.symm
    subst k
    exact ⟨(List.getElem?_eq_some_iff.mp read).choose, p, x, read, rfl⟩

omit [DecidableEq V] in
theorem hitExact {ar : List (Slot V)} (b : Built ar) (i h : Nat) (s p : Slot V) (x : V)
    (found : ar[i]? = some s) (base : ar[h]? = some p) (tag : s.mark = h+1)
    (last : s.items.getLast? = some x) : s.items = p.items ++ [x] := by
  obtain ⟨_,q,y,hq,eq⟩ := provenance b i s found h tag
  rw [base] at hq
  cases hq
  rw [eq] at last
  simp at last
  simp [eq,last]

-- A forged mark would invalidate the implication even with equal lengths.
theorem forged :
    ¬ Built ([⟨0,[1]⟩, ⟨1,[2,3]⟩] : List (Slot Nat)) := by
  intro b
  have h := hitExact b 1 0 ⟨1,[2,3]⟩ ⟨0,[1]⟩ 3 rfl rfl rfl rfl
  contradiction

-- ROWS
end Repeat
#print axioms Repeat.exact
#print axioms Repeat.preservesAppend
#print axioms Repeat.sameTuple
