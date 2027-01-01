/- Signed argument collection from the inspected guest. Arena identities and
   appending a slot are abstract. Register selection, order and all control
   operands of the scan are preserved. -/
namespace Operands
open Invocation Nested
open TailCost (Stable)
set_option linter.unusedVariables false
set_option maxRecDepth 8192
set_option maxHeartbeats 1500000

structure Ops where
  length : Nat → W
  appendI64 : Nat → W → W → Nat

structure Cursor where
  index : W
  state : Store
  args : Args
  measure : W
abbrev Step := (Store × Args) ⊕ Cursor

def stop (v : Store × Args) : Step := .inl v
def more (i : W) (s : Store) (a : Args) (d : W) : Step := .inr ⟨i,s,a,d⟩
def getI (xs : Args) (i : W) : W := if i < 0 then 0 else xs[i.toInt.toNat]?.getD 0

-- READ_EQUATIONS

-- A non-inline value goes in a slot of type types[2]. The handle encodes
-- the previous length. Both shifts are signed 64-bit guest operations.
def alloc (h : Primitives) (o : Ops) (arena : Nat) (w : W) (types : Nat) : Nat × W :=
  if fits w then (arena, handle w)
  else (o.appendI64 arena w (h.typeID 2 types), o.length arena <<< 1)

theorem encoding : fits = (fun (w : W) => ((w <<< 1) >>> 1) == w) ∧
    handle = (fun (w : W) => (w <<< 1) ||| 1) ∧ boolean = (fun (b : Bool) => if b then 4 else 2) :=
  ⟨rfl,rfl,rfl⟩

theorem or1 (x : Int64) : ((x ||| 1) >>> 1) = (x >>> 1) := by
  apply Int64.toBitVec_inj.mp
  rw [Int64.toBitVec_shiftRight,Int64.toBitVec_shiftRight, Int64.toBitVec_or]
  change (x.toBitVec ||| 1#64).sshiftRight 1 = x.toBitVec.sshiftRight 1
  apply BitVec.eq_of_getLsbD_eq
  intro i hi
  simp only [BitVec.getLsbD_sshiftRight, BitVec.getLsbD_or,BitVec.getLsbD_one,
             BitVec.msb_or, show (1#64).msb = false by decide +kernel,
             show 1+i ≠ 0 by omega, decide_false, Bool.and_false, Bool.or_false]

theorem recover (w : W) (ok : fits w = true) : (handle w >>> 1) = w := by
  simp only [fits, beq_iff_eq] at ok
  unfold handle
  rw [or1]
  exact ok

def register (r : Snapped) (x : Opd) : W :=
  if x.1 == 0 then 0 else if x.1 == 1 then boolean (x.2 != 0)
  else if x.1 == 2 then handle x.2 else if x.1 == 3 then getI r.args x.2
  else if x.1 == 4 then r.result else if x.1 == 5 then getI r.params x.2
  else getI r.slots x.2

theorem registerExact : reg = register := by rfl

theorem readExact : readImpl = readOperand := by
  funext h s r op ty
  simp only [readImpl,readOperand]
  split <;> rfl

def lap (h : Primitives) (_ : Store) (a : Snapped) (xs : List Opd) (count : W) (ty : Nat)
    (q : Cursor) : Step :=
  if decide (q.index ≥ count) then stop (q.state,q.args) else
    let v := readOperand h q.state a (getOpd xs q.index) ty
    more (q.index + 1) v.1 (q.args ++ [v.2]) (Clock.posOr0 (count - (q.index + 1)))

theorem readLapExact : readLap = lap := by
  unfold readLap
  rw [readExact]
  rfl

theorem next (h s a xs count ty q u) (step : readLap h s a xs count ty q = .inr u) :
    q.index.toInt < count.toInt ∧ u.index.toInt = q.index.toInt + 1 ∧
    u.measure = Clock.posOr0 (count - u.index) := by
  rw [readLapExact] at step
  simp only [lap, stop, more, decide_eq_true_eq, GE.ge, Int64.le_iff_toInt_le] at step
  split at step
  · contradiction
  · injection step with eq
    subst u
    have lo := q.index.le_toInt
    have hi := count.toInt_lt
    refine ⟨by omega, ?_, rfl⟩
    simp only
    rw [Int64.toInt_add, show (1 : W).toInt = 1 by rfl, Int.bmod_eq_of_le] <;> omega

def remaining (count : W) (q : Cursor) := (count.toInt - q.index.toInt).toNat

theorem shorter (h s a xs count ty q u) (step : readLap h s a xs count ty q = .inr u) :
    remaining count u < remaining count q := by
  have hs := next _ _ _ _ _ _ _ _ step
  unfold remaining
  omega

def scan (h : Primitives) (s : Store) (a : Snapped) (xs : List Opd) (count : W) (ty : Nat)
    (q : Cursor) : Store × Args :=
  match step : readLap h s a xs count ty q with
  | .inl z => z
  | .inr u => scan h s a xs count ty u
termination_by remaining count q
decreasing_by
  exact shorter h s a xs count ty q _ (by assumption)

def first (s : Store) (count : W) : Cursor := ⟨0,s,[],Clock.posOr0 count⟩
def reads (h : Primitives) (s : Store) (a : Snapped) (xs : List Opd) (count : W) (ty : Nat) :=
  scan h s a xs count ty (first s count)

def withReads (h : Primitives) (o : Ops) : Primitives :=
  let k := {h with reg := reg, boolHandle := boolean, allocInt := alloc h o}
  {k with read := reads k}

theorem scanStable (h s a xs count ty q) :
    Stable q.state (scan h s a xs count ty q).1 := by
  rw [scan]
  split
  · rename_i v step
    rw [readLapExact] at step
    simp only [lap,stop,more] at step
    split at step
    · cases step; exact ⟨rfl,rfl,rfl⟩
    · contradiction
  · rename_i u step
    have ih := scanStable h s a xs count ty u
    rw [readLapExact] at step
    simp only [lap,stop,more] at step
    split at step
    · contradiction
    · cases step
      exact ih
termination_by remaining count q
decreasing_by
  exact shorter h s a xs count ty q _ (by assumption)

theorem readsSafe (h o) : ReadSafe (withReads h o) :=
  fun s a xs ty => scanStable _ s a xs (size xs) ty (first s (size xs))

def Ranked (count : W) (q : Cursor) :=
  0 ≤ q.index.toInt ∧ q.measure.toInt = max 0 (count.toInt - q.index.toInt)

theorem beginRank (s count) : Ranked count (first s count) := by
  have z : (0 : W).toInt = 0 := by rfl
  simp only [Ranked, first, Clock.posOr0, Int64.lt_iff_toInt_lt,z]
  split <;> omega

theorem decrease (h s a xs count ty q u) (ranked : Ranked count q)
    (step : readLap h s a xs count ty q = .inr u) :
    Ranked count u ∧ 0 ≤ u.measure ∧ u.measure < q.measure := by
  obtain ⟨go,inc,delta⟩ := next _ _ _ _ _ _ _ _ step
  have hi := count.toInt_lt
  have z : (0 : W).toInt = 0 := by rfl
  unfold Ranked at *
  have d : (count-u.index).toInt = count.toInt - u.index.toInt := by
    rw [Int64.toInt_sub, Int.bmod_eq_of_le] <;> omega
  rw [Int64.le_iff_toInt_le,Int64.lt_iff_toInt_lt,delta]
  simp only [Clock.posOr0,Int64.lt_iff_toInt_lt,d,z]
  split <;> omega

def collect (h : Primitives) (a : Snapped) (ty : Nat) (prev : Store × Args) (x : Opd) :=
  let v := readOperand h prev.1 a x ty
  (v.1, prev.2 ++ [v.2])

-- Exactly one read per suffix element with the store returned by the
-- previous read. Operand allocation may change the arena identity.
theorem scanOrder (h s a) (xs : List Opd) (count : W) (ty : Nat) (tail : List Opd) (q : Cursor)
    (ranked : Ranked count q)
    (counted : count.toInt = q.index.toInt + tail.length)
    (suffix : xs.drop q.index.toInt.toNat = tail) :
    scan h s a xs count ty q = tail.foldl (collect h a ty) (q.state,q.args) := by
  induction tail generalizing q with
  | nil =>
    have last : q.index ≥ count := by
      simp at counted
      rw [GE.ge,Int64.le_iff_toInt_le,counted]; omega
    have stop : readLap h s a xs count ty q = .inl (q.state,q.args) := by
      simp [readLapExact,lap,last,Operands.stop]
    rw [scan]
    split
    · rename_i pair edge
      rw [stop] at edge
      cases edge
      rfl
    · rename_i v edge
      rw [stop] at edge
      contradiction
  | cons x xs' ih =>
    have nonneg := ranked.1
    simp only [List.length_cons, Int.natCast_add, Int.natCast_one] at counted
    have go : ¬ q.index ≥ count := by rw [GE.ge,Int64.le_iff_toInt_le]; omega
    have found : getOpd xs q.index = x := by
      have elem : (xs.drop q.index.toInt.toNat)[0]? = some x := by rw [suffix]; rfl
      simp only [List.getElem?_drop, Nat.add_zero] at elem
      have valid : ¬ q.index < 0 := by
        rw [Int64.lt_iff_toInt_lt, show (0 : W).toInt = 0 by rfl]
        omega
      unfold getOpd
      rw [ite_eq_right valid,elem]
      rfl
    let v := readOperand h q.state a x ty
    let u : Cursor := ⟨q.index+1,v.1,q.args ++ [v.2],Clock.posOr0 (count - (q.index+1))⟩
    have step : readLap h s a xs count ty q = .inr u := by
      simp [readLapExact,lap,go,found,more,u,v]
    have inc := (next _ _ _ _ _ _ _ _ step).2.1
    have order : xs.drop u.index.toInt.toNat = xs' := by
      rw [show u.index.toInt.toNat = q.index.toInt.toNat + 1 by omega,← List.drop_drop,suffix]
      rfl
    rw [scan]
    split
    · rename_i pair edge
      rw [step] at edge
      contradiction
    · rename_i nextState edge
      rw [step] at edge
      cases edge
      rw [List.foldl_cons]
      exact ih u (decrease _ _ _ _ _ _ _ _ ranked step).1 (by omega) order

theorem readsOrder (h s a) (xs : List Opd) (ty : Nat) (fits : xs.length < 2^63) :
    reads h s a xs (size xs) ty = xs.foldl (collect h a ty) (s,[]) := by
  refine scanOrder h s a xs (size xs) ty xs (first s (size xs)) (beginRank _ _) ?_ ?_
  · simp only [first,show (0 : W).toInt = 0 by rfl,Int.zero_add]
    apply Int64.toInt_ofInt_of_le <;> omega
  · rfl

end Operands
