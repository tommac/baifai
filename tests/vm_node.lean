/- Translation target for tests/vm_node.py. Only the projected operations
   are modeled. No assumptions about the distribution of digest values. -/
namespace VMNode

def lo : Int := -9223372036854775808
def hi : Int := 9223372036854775807

-- Signed interpretation of a wrapping subtraction by a small natural.
def back (x d : Int) : Int :=
  if x - d < lo then x - d + 18446744073709551616 else x - d

def sat (x : Int) := min hi (max lo x)

-- k is the maximum number of unguarded hops to a fuel check in this SCC.
-- t is the number for this entry. The wrap at MIN occurs only on the
-- first t inputs. It leaves room for each of the remaining unguarded hops.
def rank (k t x : Int) : Int :=
  min hi (max t (sat (back x t - (k - t))))

theorem unguarded (x k t u : Int) (range : lo ≤ x ∧ x ≤ hi)
    (chain : 0 ≤ u ∧ u < t ∧ t ≤ k ∧ k ≤ 7) :
    0 ≤ rank k u (back x 1) ∧ rank k u (back x 1) < rank k t x := by
  unfold rank sat back
  unfold hi lo at *
  repeat' first | omega | split

theorem guarded (x k u d : Int) (range : lo ≤ x ∧ x ≤ hi)
    (chain : 0 ≤ u ∧ u ≤ k ∧ k ≤ 7) (step : 1 ≤ d ∧ d ≤ 2)
    (checked : 2 * k < x) :
    0 ≤ rank k u (back x d) ∧ rank k u (back x d) < rank k 0 x := by
  unfold rank sat back
  unfold hi lo at *
  repeat' first | omega | split

theorem rankFits (x k t : Int) (tier : 0 ≤ t ∧ t ≤ k ∧ k ≤ 7) :
    0 ≤ rank k t x ∧ rank k t x ≤ hi := by
  unfold rank hi
  omega

def widthRank (w : Int) := if w / 4 = 0 then w else w / 4 + 3

theorem bisect (a b : Int) (range : lo ≤ a ∧ a < b ∧ b ≤ hi) :
    let w := b - a
    let mid := a + w / 2
    a ≤ mid ∧ mid < b ∧ 0 ≤ widthRank w ∧ widthRank w ≤ hi ∧
    widthRank (mid - a) < widthRank w ∧ widthRank (b - (mid + 1)) < widthRank w := by
  dsimp [widthRank]
  unfold hi lo at *
  repeat' first | omega | split

theorem lastPush (n i : Int) (range : 0 ≤ i ∧ i ≤ n ∧ n ≤ hi) :
    i = n ∨ (i + 1 ≤ hi ∧ 0 ≤ n - (i + 1) ∧ n - (i + 1) < n - i) := by omega

theorem leb (n i : Int) (limit : n = 5 ∨ n = 10) (more : 0 ≤ i ∧ i < n) :
    0 ≤ n - (i+1) ∧ n - (i+1) < n - i ∧ 7*i ≤ 63 := by omega

theorem spend (room cost : Int) (limit : room ≤ hi) (accept : ¬(cost < 0 ∨ cost > room)) :
    sat (room - cost) = room - cost ∧ 0 ≤ room - cost ∧ room - cost ≤ room := by
  unfold sat hi lo at *
  omega

theorem search (n i : Int) (size : 0 ≤ n ∧ n ≤ hi) (found : 0 ≤ i ∧ i < n) :
    i+1 ≤ hi ∧ max 0 (sat (n-i)) = n-i ∧
    max 0 (sat (n-(i+1))) < max 0 (sat (n-i)) := by
  unfold sat hi lo at *
  omega

end VMNode

namespace VMNode
abbrev W := Int64
abbrev Table := W → Option W

def diagonal (m : Table) := ∀ a b, m a = some b → a = b

-- Flatten destinations only. The ordinal carries between blocks, including
-- empty blocks. Duplicate keys cause the original algorithm to fall back.
def dense : List W → W → Bool
  | [], _ => true
  | a :: ds, i => (a == i) && dense ds (i + 1)

def collect : List W → W → Table → Option Table
  | [], _, m => some m
  | a :: ds, i, m =>
    match m a with
    | some _ => none
    | none => collect ds (i + 1) (fun x => if x = a then some i else m x)

theorem diagonalCollect (ds : List W) (i : W) (m out : Table)
    (d : dense ds i) (h : diagonal m) (ok : collect ds i m = some out) :
    diagonal out := by
  induction ds generalizing m i with
  | nil =>
    simp [collect] at ok
    exact ok ▸ h
  | cons a ds ih =>
    simp [dense] at d
    simp only [collect] at ok
    split at ok
    · contradiction
    · apply ih (i+1) _ d.2 _ ok
      intro x y hy
      dsimp at hy
      split at hy
      · simp at hy
        rw [‹x = a›, d.1, hy]
      · exact h x y hy

def rename (m : Table) (x : W) : W := (m x).getD x

-- All possible unbound uses are included. A failed remap returns the
-- original input, and ignored unbound fields keep their original value.
theorem renameExact (m : Table) (h : diagonal m) : rename m = id := by
  funext x
  unfold rename
  cases eq : m x with
  | none => rfl
  | some y => exact (h x y eq).symm

-- 'visit' represents the block traversal, with every destination and
-- register operand visited and every other field copied. Its identity
-- law is the only structural premise used here.
def original {R : Type} (visit : (W → W) → R → R)
    (bound : Table → Bool) (ds : List W) (region : R) : R :=
  match collect ds 0 (fun _ => none) with
  | none => region
  | some m => if bound m then visit (rename m) region else region

theorem canonical {R : Type} (visit : (W → W) → R → R)
    (unchanged : ∀ r, visit id r = r) (bound : Table → Bool) (ds : List W) (r : R) :
    (if dense ds 0 then r else original visit bound ds r) = original visit bound ds r := by
  split
  · unfold original
    split
    · rfl
    next m eq =>
      have h := diagonalCollect ds 0 _ m (by assumption) (by simp [diagonal]) eq
      simp [renameExact m h, unchanged]
  · rfl

-- A concrete traversal of the register-bearing fields. The opaque data
-- stands for the untouched tags, block parameters, opcodes and literals.
abbrev Op := W × W
abbrev Inst (α : Type) := W × α × List Op
abbrev Target (α : Type) := α × List Op
abbrev Term (α : Type) := α × Op × List (Target α)
abbrev Block (α : Type) := α × Option Op × Option Op × List (Inst α) × Term α

def operand (f : W → W) (o : Op) := if o.1 = 6 then (o.1, f o.2) else o

def visit {α : Type} (f : W → W) (bs : List (Block α)) :=
  bs.map fun (info, inv, dec, insts, extra, op, targets) =>
    (info, inv.map (operand f), dec.map (operand f),
     insts.map (fun (x : Inst α) => (f x.1, x.2.1, x.2.2.map (operand f))),
     extra, operand f op, targets.map (fun (x : Target α) => (x.1, x.2.map (operand f))))

theorem visitId {α : Type} (bs : List (Block α)) : visit id bs = bs := by
  have ho : operand id = id := by funext o; simp [operand]
  simp [visit, ho]

theorem regionExact {α : Type} (bs : List (Block α)) (bound : Table → Bool) (ds : List W) :
    (if dense ds 0 then bs else original visit bound ds bs) = original visit bound ds bs :=
  canonical visit visitId bound ds bs

-- One round is treated as an arbitrary shared pure operation. The test
-- checks its exact instruction sequence, operands, lane permutation, loop
-- bound, decrement and final addition in the rebuilt SSA.
abbrev Words := W × W × W × W × W × W × W × W
abbrev Step := Nat → Words → Words

def boxed (step : Step) : Nat → Nat → Words → Words
  | 0, _, h => h
  | n+1, i, h => boxed step n (i+1) (step i h)

def lanes (step : Step) : Nat → Nat → W → W → W → W → W → W → W → W → Words
  | 0, _, a,b,c,d,e,f,g,h => (a,b,c,d,e,f,g,h)
  | n+1, i, a,b,c,d,e,f,g,h =>
    let (a',b',c',d',e',f',g',h') := step i (a,b,c,d,e,f,g,h)
    lanes step n (i+1) a' b' c' d' e' f' g' h'

theorem loopExact (step : Step) (n i : Nat) (a b c d e f g h : W) :
    lanes step n i a b c d e f g h = boxed step n i (a,b,c,d,e,f,g,h) := by
  induction n generalizing i a b c d e f g h with
  | zero => rfl
  | succ n ih =>
    simp only [lanes, boxed]
    generalize step i (a,b,c,d,e,f,g,h) = v
    rcases v with ⟨a',b',c',d',e',f',g',h'⟩
    apply ih

theorem compression (step : Step) (finish : Words → Words → Words) (a b c d e f g h : W) :
    let init := (a,b,c,d,e,f,g,h)
    finish init (lanes step 64 0 a b c d e f g h) = finish init (boxed step 64 0 init) := by
  rw [loopExact]
end VMNode

namespace VMNode

-- r_dense_i, r_dense_b, r_dense keep the first bad destination. A bad
-- state is absorbing, so the predicate below also covers a mismatch
-- in an earlier block followed by an otherwise well-numbered suffix.
abbrev Scan := W × Option W

def scan (s : Scan) (x : W) : Scan :=
  match s.2 with
  | some _ => s
  | none => if x = s.1 then (s.1 + 1, none) else (s.1, some x)

theorem failedScan (ds : List W) (i bad : W) :
    ds.foldl scan (i, some bad) = (i, some bad) := by
  induction ds <;> simp_all [scan]

theorem scanExact (ds : List W) (i : W) :
    (ds.foldl scan (i, none)).2 = none ↔ dense ds i := by
  induction ds generalizing i with
  | nil => simp [dense]
  | cons a xs ih =>
    by_cases eq : a = i
    · subst a
      simpa [List.foldl_cons, scan, dense] using ih (i+1)
    · have h : scan (i,none) a = (i,some a) := by simp [scan,eq]
      simp [List.foldl_cons,h,failedScan,dense,eq]

theorem blockScan (blocks : List (List W)) (s : Scan) :
    blocks.foldl (fun acc ds => ds.foldl scan acc) s = blocks.flatten.foldl scan s := by
  induction blocks generalizing s with
  | nil => rfl
  | cons ds rest ih => simp [List.foldl_append, ih]

theorem densePath {α : Type} (bs : List (Block α)) (bound : Table → Bool) :
    let dsts := bs.map (fun b => b.2.2.2.1.map Prod.fst)
    let s := dsts.foldl (fun acc ds => ds.foldl scan acc) (0,none)
    let slow := original visit bound dsts.flatten bs
    (if s.2 = none then bs else slow) = slow := by
  dsimp only
  simp only [blockScan, scanExact]
  apply regionExact

theorem roundCounter (i : Int) (run : 0 ≤ i ∧ i < 64) :
    i + 1 ≤ hi ∧ 0 ≤ 64 - (i + 1) ∧ 64 - (i + 1) < 64 - i := by
  unfold hi
  omega

-- Only the exceptional step argument changed in each decoder. From
-- the actual entry 0, returning edges cannot reach that branch.
theorem lebInvariant (n i : Int) (limit : n = 5 ∨ n = 10) (more : 0 ≤ i ∧ i < n) :
    0 ≤ i + 1 ∧ i + 1 ≤ n ∧ i + 1 ≤ hi := by
  unfold hi
  omega

end VMNode

namespace VMNode

-- Header invariant of the counted loops. The bound is immutable for the
-- whole call. Even n = MIN with start = 1 exits before the first update.
def left (n i : Int) := max 0 (back n i)

theorem countInit (n i : Int) (bound : lo ≤ n ∧ n ≤ hi) (start : 0 ≤ i ∧ i ≤ hi) :
    0 ≤ left n i ∧ left n i ≤ hi ∧ (i = 0 → left n i = max 0 n) := by
  unfold left back
  unfold hi lo at *
  repeat' first | omega | split

theorem countStep (n i : Int) (bound : n ≤ hi) (running : 0 ≤ i ∧ i < n) :
    0 ≤ i + 1 ∧ i + 1 ≤ hi ∧ 0 ≤ left n (i + 1) ∧ left n (i + 1) = n - (i + 1) ∧
    left n (i + 1) < left n i := by
  unfold left back
  unfold hi lo at *
  repeat' first | omega | split

theorem countDown (r : Int) (running : 0 < r ∧ r ≤ hi) :
    0 ≤ back r 1 ∧ max 0 (back r 1) = back r 1 ∧ back r 1 < r := by
  unfold back lo
  repeat' first | omega | split

end VMNode

namespace VMNode

-- The first header gets max(0,n). For a nonnegative index, the exit
-- decision is unchanged. On a returning path the positive-part call on
-- the new distance is the identity. No narrowing of the signed bound.
theorem boundOnce (n i : Int) (bound : lo ≤ n ∧ n ≤ hi) (index : 0 ≤ i ∧ i ≤ hi) :
    (i ≥ max 0 n ↔ i ≥ n) ∧
    (i < n → i + 1 ≤ hi ∧ 0 ≤ back (max 0 n) (i + 1) ∧
      back (max 0 n) (i + 1) = left n (i+1) ∧ left n (i+1) < left n i) := by
  have h := countStep n i bound.2
  unfold left back at *
  unfold hi lo at *
  repeat' first | omega | split at *

-- A signed cursor is arbitrary. Returning from a digit, whitespace or
-- string iteration requires a nonzero byte. In particular a negative
-- index cannot return, even if the initial distance would wrap.
def readByte (len i b : Int) := if i < 0 ∨ i ≥ len then 0 else b

def forward (i k : Int) := if hi < i+k then i+k-18446744073709551616 else i+k

theorem scannerStep (lim i len b k last : Int)
    (size : 0 ≤ len ∧ len ≤ hi) (within : i < lim ∧ lim ≤ hi)
    (byte : readByte len i b ≠ 0)
    (step : k = 1 ∨ k = 2 ∨ k = 6 ∨ k = 12)
    (finalByte : readByte len (forward i (k-1)) last ≠ 0) :
    let j := forward i k
    i < j ∧ j ≤ len ∧ 0 ≤ left lim j ∧ left lim j < left lim i := by
  have valid : ∀ x v, readByte len x v ≠ 0 → 0 ≤ x ∧ x < len := by
    intro x v h
    unfold readByte at h
    split at h <;> omega
  have a := valid _ _ byte
  have z := valid _ _ finalByte
  unfold forward at z
  dsimp only [forward, left, back]
  unfold hi lo at *
  split at z <;> repeat' first | omega | split

theorem scannerGuard (b : Int)
    (pass : (b = 32 ∨ b = 9 ∨ b = 10 ∨ b = 13) ∨ (48 ≤ b ∧ b ≤ 57) ∨ 32 ≤ b) :
    b ≠ 0 := by omega

theorem escapeDigit (b : Int)
    (hex : (48 ≤ b ∧ b ≤ 57) ∨ (65 ≤ b ∧ b ≤ 70) ∨ (97 ≤ b ∧ b ≤ 102)) :
    b ≠ 0 := by omega

end VMNode
