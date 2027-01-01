/- A tail site consists of a call followed by a suffix of copies and
   terminators. The signed price includes each of those operations, excluding
   the call itself. Metadata, instruction and block lookup are parameters. -/
namespace TailSite
open Invocation
open Nested (Opd getOpd)
set_option maxRecDepth 8192
set_option maxHeartbeats 2000000
set_option linter.unusedVariables false

structure Term where
  tag : W
  result : Opd
  edge : W × List Opd

structure Ops where
  code : Blocks → W → List Nat
  get : List Nat → W → Nat
  dst : Nat → W
  op : Nat → W
  args : Nat → List Opd
  loop : Blocks → W → Bool
  invariant : Blocks → W → Bool
  variant : Blocks → W → Bool
  term : Blocks → W → Term

structure Block where
  ins : List Nat
  loop : Bool
  invariant : Bool
  variant : Bool
  term : Term

def block (p : Ops) (bs : Blocks) (pc : W) : Block :=
  ⟨p.code bs pc,p.loop bs pc,p.invariant bs pc,p.variant bs pc,p.term bs pc⟩

-- Missing and false entries have the same meaning in vm_tail_ref.
abbrev Marks := W → Bool
def mark (m : Marks) (slot : W) (v : Bool) : Marks := fun i => if i == slot then v else m i
def refers (x : Opd) (m : Marks) (params : List Bool) : Bool :=
  if x.1 == 6 then m x.2 else if x.1 == 5 then
    if x.2 < 0 then false else params[x.2.toInt.toNat]?.getD false
  else false

def forward (xs : List Opd) (m : Marks) (params : List Bool) :=
  xs.map fun x => refers x m params

theorem nextIndex (x n : W) (h : ¬ x ≥ n) :
    (x + 1).toInt = x.toInt + 1 ∧
    (n.toInt - (x+1).toInt).toNat < (n.toInt - x.toInt).toNat := by
  have hi := n.toInt_lt
  have lo := x.le_toInt
  rw [GE.ge,Int64.le_iff_toInt_le] at h
  rw [Int64.toInt_add,show (1 : W).toInt = 1 by rfl,Int.bmod_eq_of_le] <;> omega

def copies (p : Ops) (ins : List Nat) (i : W) (m : Marks) (params : List Bool) : Unit ⊕ Marks :=
  if i ≥ size ins then .inr m else
    let inst := p.get ins i
    if p.op inst != 3 then .inl () else
      copies p ins (i+1) (mark m (p.dst inst) (refers (getOpd (p.args inst) 0) m params)) params
termination_by ((size ins).toInt-i.toInt).toNat
decreasing_by exact (nextIndex _ _ (by assumption)).2

abbrev Calculator := Blocks → W → W → Marks → List Bool → W → W → W
-- BODIES

theorem previous (n : W) (more : ¬ n ≤ 0) :
    (n-1).toInt = n.toInt-1 ∧ 0 ≤ (n-1).toInt ∧ (n-1).toInt.toNat < n.toInt.toNat := by
  have hi := n.toInt_lt
  rw [Int64.le_iff_toInt_le,show (0 : W).toInt = 0 by rfl] at more
  rw [Int64.toInt_sub,show (1 : W).toInt = 1 by rfl,Int.bmod_eq_of_le] <;> omega

def index (p : Ops) (ins : List Nat) (n : W) : W :=
  if decide (n ≤ 0) then -1 else
    let j := n-1
    let op := p.op (p.get ins j)
    if op == 96 then j else if op == 3 then index p ins j else -1
termination_by n.toInt.toNat
decreasing_by
  exact (previous n (by simpa using (show ¬ decide (n ≤ 0) = true by assumption))).2.2

theorem indexExact (p ins n) : index p ins n = indexBody p (index p) ins n := by
  rw [index]
  rfl

def barred (b : Block) := b.loop || (b.invariant != false) || (b.variant != false)

def debt (p : Ops) (bs : Blocks) (pc i : W) (m : Marks) (params : List Bool) (acc fuel : W) : W :=
  if decide (fuel ≤ 0) then 0 else
    let b := block p bs pc
    let cost := acc + (1 + (size b.ins - i))
    if barred b then 0 else
      match copies p b.ins i m params with
      | .inl _ => 0
      | .inr found =>
        if b.term.tag == 0 then
          if refers b.term.result found params then cost else 0
        else if b.term.tag == 1 then
          debt p bs b.term.edge.1 0 found (forward b.term.edge.2 found params) cost (fuel-1)
        else 0
termination_by fuel.toInt.toNat
decreasing_by
  exact (previous fuel (by simpa using (show ¬ decide (fuel ≤ 0) = true by assumption))).2.2

theorem debtExact (p bs pc i m params acc fuel) :
    debt p bs pc i m params acc fuel = debtBody p (debt p) bs pc i m params acc fuel := by
  rw [debt]
  rfl

-- SITE

def quoteSite (p : Ops) (bs : Blocks) (pc : W) : W × W :=
  let ins := p.code bs pc
  let idx := index p ins (size ins)
  if decide (idx < 0) then (-1,0) else
    let marks := mark (fun _ => false) (p.dst (p.get ins idx)) true
    (idx,debt p bs pc (idx+1) marks [] 0 (size bs))

theorem siteExact : site = quoteSite := by rfl

theorem indexBound (p : Ops) (ins : List Nat) (n : W) (found : 0 ≤ index p ins n) :
    (index p ins n).toInt < n.toInt ∧ p.op (p.get ins (index p ins n)) = 96 := by
  rw [index] at found ⊢
  simp only [decide_eq_true_eq,beq_iff_eq] at found ⊢
  split
  · rename_i bad
    rw [ite_eq_left bad] at found
    exact False.elim ((by decide +kernel : ¬ (0 : W) ≤ -1) found)
  · rename_i go
    rw [ite_eq_right go] at found
    have dec := previous n go
    split
    · exact ⟨by omega,by assumption⟩
    · rename_i other
      rw [ite_eq_right other] at found
      split
      · rename_i copy
        rw [ite_eq_left copy] at found
        have inner := indexBound p ins (n-1) found
        exact ⟨by omega,inner.2⟩
      · rename_i reject
        rw [ite_eq_right reject] at found
        exact False.elim ((by decide +kernel : ¬ (0 : W) ≤ -1) found)
termination_by n.toInt.toNat
decreasing_by omega

theorem callSelected (p : Ops) (bs : Blocks) (pc : W) (ok : 0 < (site p bs pc).2) :
    0 ≤ (site p bs pc).1 ∧ (site p bs pc).1.toInt < (size (p.code bs pc)).toInt ∧
    p.op (p.get (p.code bs pc) (site p bs pc).1) = 96 := by
  rw [siteExact] at ok ⊢
  simp only [quoteSite, decide_eq_true_eq] at ok ⊢
  split
  · rename_i bad
    rw [ite_eq_left bad] at ok
    exact False.elim ((by decide +kernel : ¬ (0 : W) < 0) ok)
  · rename_i h
    have found := Int64.not_lt.mp h
    exact ⟨found, indexBound _ _ _ found⟩

-- A mathematical bill has one unit per terminator and one for each
-- remaining instruction. A rejected suffix returns no bill. The count is
-- signed in the guest, so the bridge to Int states the representability
-- obligation separately, including for an exhausted branch search.
def price (p : Ops) (bs : Blocks) (pc i : W) (m : Marks) (params : List Bool)
    (acc : Int) (fuel : W) : Option Int :=
  if fuel ≤ 0 then none else
    let b := block p bs pc
    let total := acc + (1 + ((size b.ins).toInt - i.toInt))
    if barred b then none else
      match copies p b.ins i m params with
      | .inl _ => none
      | .inr found =>
        if b.term.tag == 0 then
          if refers b.term.result found params then some total else none
        else if b.term.tag == 1 then
          price p bs b.term.edge.1 0 found (forward b.term.edge.2 found params) total (fuel-1)
        else none
termination_by fuel.toInt.toNat
decreasing_by exact (previous fuel (by assumption)).2.2

def encode (amount : Option Int) : W :=
  match amount with | none => 0 | some n => Int64.ofInt n

theorem amountExact (p bs pc i m params acc fuel) :
    debt p bs pc i m params (Int64.ofInt acc) fuel = encode (price p bs pc i m params acc fuel) := by
  rw [debt,price]
  simp only [decide_eq_true_eq]
  split
  · rfl
  · split
    · rfl
    · split
      · rfl
      · split
        · split
          · simp only [encode,Int64.ofInt_add,Int64.ofInt_sub,Int64.ofInt_toInt]
            rfl
          · rfl
        · split
          · rename_i next
            rw [← amountExact]
            simp only [Int64.ofInt_add,Int64.ofInt_sub,Int64.ofInt_toInt]
            rfl
          · rfl
termination_by fuel.toInt.toNat
decreasing_by exact (previous fuel (by assumption)).2.2

theorem refusedDebt (p bs pc i m params acc fuel)
    (stop : price p bs pc i m params acc fuel = none) :
    debt p bs pc i m params (Int64.ofInt acc) fuel = 0 := by
  rw [amountExact,stop]; rfl

theorem representedDebt (p bs pc i m params acc fuel value)
    (bill : price p bs pc i m params acc fuel = some value)
    (lo : 0 ≤ value) (hi : value < 2^63) :
    (debt p bs pc i m params (Int64.ofInt acc) fuel).toInt = value := by
  rw [amountExact,bill]
  exact Int64.toInt_ofInt_of_le (by omega) hi

def Within (p : Ops) (bs : Blocks) (limit : Int) :=
  ∀ pc, 0 ≤ (size (p.code bs pc)).toInt ∧ (size (p.code bs pc)).toInt ≤ limit

theorem priceBounds (p bs pc) (i : W) (m params acc fuel value limit)
    (width : Within p bs limit)
    (cursor : 0 ≤ i.toInt ∧ i.toInt ≤ (size (p.code bs pc)).toInt)
    (ok : price p bs pc i m params acc fuel = some value) :
    acc < value ∧ value ≤ acc + fuel.toInt * (1 + limit) := by
  have span := width pc
  rw [price] at ok
  split at ok
  · contradiction
  · rename_i more
    have decr := previous fuel more
    have cost : (fuel-1).toInt * (1+limit) = fuel.toInt * (1+limit) - (1+limit) := by
      rw [decr.1,Int.sub_mul, Int.one_mul]
    have nonnegative := Int.mul_nonneg decr.2.1 (show 0 ≤ 1 + limit by omega)
    dsimp only at ok
    split at ok
    · contradiction
    · split at ok
      · contradiction
      · split at ok
        · split at ok
          · injection ok with eq
            dsimp only [block] at eq
            omega
          · contradiction
        · split at ok
          · have inner := priceBounds p bs _ 0 _ _ _ _ value limit width
              ⟨Int.le_refl 0,(width _).1⟩ ok
            dsimp only [block] at inner
            omega
          · contradiction
termination_by fuel.toInt.toNat
decreasing_by exact (previous fuel (by assumption)).2.2

def estimate (p : Ops) (bs : Blocks) (pc : W) :=
  let ins := p.code bs pc
  let i := index p ins (size ins)
  if i < 0 then none else
    price p bs pc (i+1) (mark (fun _ => false) (p.dst (p.get ins i)) true) [] 0 (size bs)

theorem siteWord (p bs pc) : (site p bs pc).2 = encode (estimate p bs pc) := by
  rw [siteExact]
  simp only [quoteSite,estimate,decide_eq_true_eq]
  split
  · rfl
  · exact amountExact _ _ _ _ _ _ 0 _

theorem siteBill (p bs pc limit) (width : Within p bs limit)
    (fits : (size bs).toInt * (1 + limit) < 2^63) :
    ((site p bs pc).2).toInt = (estimate p bs pc).getD 0 ∧
    (0 < (site p bs pc).2 ↔ (estimate p bs pc).isSome) := by
  rw [siteWord]
  unfold estimate
  dsimp only
  split
  · exact ⟨rfl,by decide +kernel⟩
  · rename_i selected
    have low := Int64.not_lt.mp selected
    have hi := (indexBound _ _ _ low).1
    have fit : ¬ index p (p.code bs pc) (size (p.code bs pc)) ≥ size (p.code bs pc) := by
      rw [GE.ge,Int64.le_iff_toInt_le]; omega
    have add := (nextIndex _ _ fit).1
    rw [Int64.le_iff_toInt_le, show (0 : W).toInt = 0 by rfl] at low
    cases found : price p bs pc _ _ _ _ _ with
    | none => exact ⟨rfl,by decide +kernel⟩
    | some v =>
      have ⟨positive,bound⟩ := priceBounds _ _ _ _ _ _ _ _ _ _ width (by constructor <;> omega) found
      have exactBill : (Int64.ofInt v).toInt = v := Int64.toInt_ofInt_of_le (by omega) (by omega)
      simp only [encode, Int64.lt_iff_toInt_lt, exactBill, show (0 : W).toInt = 0 by rfl]
      exact ⟨rfl,iff_of_true positive rfl⟩

end TailSite
