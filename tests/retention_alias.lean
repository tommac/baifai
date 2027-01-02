/- Conditional model of the pinned collector. Natural numbers denote valid,
   aligned addresses and unsigned counts. A word occupies eight bytes.
   Copying a child uses the same relocation function through every alias.
   A cache entry names a completed copy in the current collection. -/
import Std

namespace Retention

def capacity (width used room : Nat) : Nat :=
  if width = 1 ∨ used > 131072 then
    if room ≤ used * 2 then room else if used < 8 then 8 else used
  else min room (used + used / 16)

theorem bounds (width used room : Nat) (valid : used ≤ room) (header : room < 2^32)
    (size : width ≤ 16) :
    used ≤ capacity width used room ∧ capacity width used room ≤ max room 8 ∧
    capacity width used room < 2^32 ∧ capacity width used room * width + 8 < 2^63 := by
  have h : used ≤ capacity width used room ∧ capacity width used room ≤ max room 8 := by
    unfold capacity
    split
    · split
      · omega
      · split <;> omega
    · omega
  have hm := Nat.mul_le_mul_left (capacity width used room) size
  omega

-- An owned buffer has a single used length. A shorter accessible prefix
-- must never determine the storage left for the other reachable prefixes.
theorem allPrefixes {V W : Type} (move : V → W) (xs : List V)
    (width room : Nat) (valid : xs.length ≤ room) (header : room < 2^32)
    (size : width ≤ 16) :
    let copied := (xs.map move).take (capacity width xs.length room)
    ∀ n, n ≤ xs.length → copied.take n = (xs.take n).map move := by
  have fit := (bounds width xs.length room valid header size).1
  have len : (xs.map move).length ≤ capacity width xs.length room := by simpa using fit
  intro copied n _
  unfold copied
  rw [List.take_of_length_le len, List.map_take]

-- The first three words only select an entry. Equal hash indices alone
-- confer nothing. The guard must compare the type and all field bytes.
abbrev Record := Nat × List UInt8

def accepts (cache words lo hi old forward : Nat) (prev cur : Record) : Prop :=
  ¬ (words < 3 ∨ cache = 0) ∧ (lo ≤ old ∧ old < hi ∧ prev.1 = cur.1) ∧
  prev.2.take (words * 8) = cur.2.take (words * 8) ∧ forward ≠ 0

theorem slotBound (slot : Nat) (masked : slot ≤ 4095) :
    slot * 16 + 8 + 8 ≤ 65536 := by omega

variable {cache words lo hi old : Nat} {prev cur : Record}

theorem exactHit (forward : Nat) (shape : cur.2.length = words * 8)
    (schema : prev.1 = cur.1 → prev.2.length = words * 8) :
    accepts cache words lo hi old forward prev cur ↔
    3 ≤ words ∧ cache ≠ 0 ∧ lo ≤ old ∧ old < hi ∧ prev = cur ∧ forward ≠ 0 := by
  have gate : ¬ (words < 3 ∨ cache = 0) ↔ 3 ≤ words ∧ cache ≠ 0 := by omega
  by_cases same : prev.1 = cur.1
  · have left := List.take_of_length_le (Nat.le_of_eq (schema same))
    have right := List.take_of_length_le (Nat.le_of_eq shape)
    simp only [accepts, gate, left, right, Prod.ext_iff, and_assoc]
  · simp [accepts, same, Prod.ext_iff]

-- The candidate belongs to the same collection and its forward address
-- already denotes a valid copy. A second handle can share that copy.
theorem forwarding {V : Type} (read : Nat → V) (decode : Record → V)
    (table : Nat → Nat) (src : Nat)
    (shape : cur.2.length = words * 8)
    (schema : prev.1 = cur.1 → prev.2.length = words * 8)
    (done : read (table old) = decode prev)
    (hit : accepts cache words lo hi old (table old) prev cur) :
    let next := fun i => if i = src then table old else table i
    read (next src) = decode cur ∧ next old = table old ∧
      ∀ i, i ≠ src → next i = table i := by
  obtain ⟨_, _, _, _, eq, _⟩ := (exactHit _ shape schema).mp hit
  intro next
  refine ⟨by simp [next, done, eq], by simp [next], ?_⟩
  intro i ne
  simp [next, ne]

-- Same 24-byte prefix and cache index, with the last byte independently changed.
private def sample (ty : Nat) (last : UInt8) : Record :=
  (ty, List.replicate 31 0 ++ [last])

theorem controls :
    accepts 64 4 8 80 8 96 (sample 0 1) (sample 0 1) ∧
    ¬ accepts 64 4 8 80 8 96 (sample 1 1) (sample 0 1) ∧
    ¬ accepts 64 4 8 80 8 96 (sample 0 2) (sample 0 1) ∧
    ¬ accepts 64 4 8 80 0 96 (sample 0 1) (sample 0 1) ∧
    ¬ accepts 64 4 8 80 80 96 (sample 0 1) (sample 0 1) ∧
    ¬ accepts 64 4 8 80 8 0 (sample 0 1) (sample 0 1) ∧
    ¬ accepts 0 4 8 80 8 96 (sample 0 1) (sample 0 1) ∧
    ¬ accepts 64 2 8 80 8 96 (sample 0 1) (sample 0 1) ∧
    capacity 8 131072 262144 = 139264 ∧ capacity 8 131073 262144 = 262144 ∧
    capacity 1 1 3 = 8 ∧ capacity 16 15 32 = 15 := by
  unfold accepts sample capacity
  repeat' apply And.intro
  all_goals decide

#print axioms bounds
#print axioms allPrefixes
#print axioms slotBound
#print axioms exactHit
#print axioms forwarding
#print axioms controls

end Retention
