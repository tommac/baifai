/- Independent translation check for the guest VM. The byte readers, digest
   operations, node checker and execution are shared deterministic meanings.
   The accompanying test checks what the node traversal can observe of the
   raw module, and the complete branch and argument flow in both images. -/
namespace LoaderReuse

-- Expose the outer envelope separately from the payload readers. The values
-- below are the results of the little-endian reads and byte comparisons.
structure Header where
  size : Nat
  magic : Bool
  version : Nat
  flags : Nat
  reserved : Nat
  payloadSize : Nat
  digestOK : Bool

structure Payload where
  version : Nat
  tablesRead : Bool
  sizesOK : Bool
  certsRead : Bool
  consumed : Bool
  nodesOK : Bool
  holes : Bool
  totalOK : Bool

def headerOK (h : Header) : Bool :=
  if h.size > 67108864 then false else if h.size < 48 then false else
  if !h.magic then false else if h.version != 2 then false else
  if h.flags &&& 65528 != 0 then false else if h.reserved != 0 then false else
  if 48 + h.payloadSize != h.size then false else h.digestOK

def payloadOK (h : Header) (p : Payload) : Bool :=
  if p.version != 2 then false else if !p.tablesRead then false else
  if !p.sizesOK then false else if h.flags &&& 2 != 0 && !p.certsRead then false else
  if !p.consumed then false else if !p.nodesOK then false else
  if p.holes != (h.flags &&& 1 != 0) then false else
  if h.flags &&& 4 != 0 then (if p.holes then false else p.totalOK) else true

theorem envelope (h : Header) (p : Payload) :
    (headerOK h && payloadOK h p) = true ↔
    (48 ≤ h.size ∧ h.size ≤ 67108864 ∧ h.magic = true ∧ h.version = 2 ∧
     h.flags &&& 65528 = 0 ∧ h.reserved = 0 ∧ 48 + h.payloadSize = h.size ∧
     h.digestOK = true ∧ p.version = 2 ∧ p.tablesRead = true ∧ p.sizesOK = true ∧
     (h.flags &&& 2 ≠ 0 → p.certsRead = true) ∧ p.consumed = true ∧
     p.nodesOK = true ∧ p.holes = (h.flags &&& 1 != 0) ∧
     (h.flags &&& 4 ≠ 0 → p.holes = false ∧ p.totalOK = true)) := by
  simp [headerOK, payloadOK] <;> grind


-- The fields above are actually constructed from bytes. Model the little-endian
-- header readers over a total byte accessor. The 48-byte guard makes all
-- header indices valid, independent of the accessor's out-of-range default.
abbrev ByteAt := Nat → Fin 256
def u16 (read : ByteAt) (i : Nat) : Nat :=
  (read i).val + 256 * (read (i+1)).val
def u32 (read : ByteAt) (i : Nat) : Nat :=
  u16 read i + 65536 * u16 read (i+2)

theorem widths (read : ByteAt) (i : Nat) :
    u16 read i < 65536 ∧ 48 + u32 read i < 2^63 := by
  simp only [u32, u16]
  omega

theorem joinExact {lo hi bits : Nat} (bound : lo < 2^bits) :
    lo ||| (hi <<< bits) = lo + 2^bits * hi := by
  rw [Nat.or_comm, ← Nat.shiftLeft_add_eq_or_of_lt bound, Nat.shiftLeft_eq,
      Nat.mul_comm hi, Nat.add_comm]

theorem readers (read : ByteAt) (i : Nat) :
    ((read i).val ||| ((read (i+1)).val <<< 8)) = u16 read i ∧
    (u16 read i ||| (u16 read (i+2) <<< 16)) = u32 read i := by
  exact ⟨joinExact (bits := 8) (read i).isLt, joinExact (bits := 16) (widths read i).1⟩

def header (size : Nat) (read : ByteAt) (digestOK : Bool) : Header :=
  ⟨size, [0,1,2,3,4,5,6].map (fun i => (read i).val) == [66,65,73,70,65,73,0],
   (read 7).val, u16 read 8, u16 read 10, u32 read 12, digestOK⟩

theorem flagsSmall (x : Nat) (bound : x < 2^16) (mask : x &&& 65528 = 0) :
    x < 8 := by
  have eq : x = x &&& 7 := by
    calc
      x = x &&& (2^16 - 1) := (Nat.and_two_pow_sub_one_of_lt_two_pow bound).symm
      _ = x &&& (65528 ||| 7) := by rfl
      _ = x &&& 7 := by rw [Nat.and_or_distrib_left, mask, Nat.zero_or]
  exact Nat.lt_succ_of_le (eq.symm ▸ (show (x &&& 7) ≤ 7 from Nat.and_le_right))

theorem decoded (n : Nat) (read : ByteAt) (digestOK : Bool) (p : Payload)
    (accepted : (headerOK (header n read digestOK) &&
      payloadOK (header n read digestOK) p) = true) :
    47 < n ∧ n ≤ 67108864 ∧ (read 7).val = 2 ∧ u16 read 8 < 8 ∧
    u16 read 10 = 0 ∧ u32 read 12 = n - 48 ∧ digestOK = true ∧
    p.consumed = true ∧ p.nodesOK = true ∧ p.sizesOK = true := by
  have h := (envelope _ _).mp accepted
  simp only [header] at h
  obtain ⟨lo,hi,_,ver,mask,res,len,dig,_,_,sz,_,spent,nodes,_⟩ := h
  have width := (widths read 8).1
  have small := flagsSmall _ width mask
  exact ⟨lo,hi,ver,small,res,by omega,dig,spent,nodes,sz⟩

-- The decoder checks a whole strongly connected component (SCC) at once.
-- Each sibling must be present and list exactly the same ordered members.
-- The digest calculation is arbitrary and deterministic. Nothing assumes
-- collision freedom. The next node's own table key is checked even on a hit.
structure TableView (K : Type) where
  keyOK : K → Bool
  present : K → Bool
  members : K → List K
  standaloneOK : K → Bool
  groupOK : List K → Bool

section
variable {K : Type} [DecidableEq K] (v : TableView K)

def gathered (g : List K) : Bool :=
  g.all fun j => v.present j && decide (v.members j = g)

def nodeOK (k : K) : Bool :=
  let g := v.members k
  if !v.keyOK k then false
  else if g.length = 0 then v.standaloneOK k
  else if g.length < 2 then false
  else if k ∉ g then false
  else gathered v g && v.groupOK g

theorem sibling (i j : K) (accepted : nodeOK v i = true)
    (member : j ∈ v.members i) (own : v.keyOK j = true) : nodeOK v j = true := by
  have pos : 0 < (v.members i).length := List.length_pos_of_mem member
  unfold nodeOK at accepted ⊢
  simp only [Nat.ne_of_gt pos, ↓reduceIte] at accepted
  split at accepted
  · contradiction
  split at accepted
  · contradiction
  next enough =>
    split at accepted
    · contradiction
    have all := (Bool.and_eq_true_iff.mp accepted).1
    have same : v.members j = v.members i := by
      simp [gathered] at all
      exact (all j member).2
    simp [same, own, Nat.ne_of_gt pos, enough, member, accepted]

-- Compare the first failing key, not only a yes/no verdict. Both paths use
-- the identical verifier at that key, so the refusal reason is preserved.
def every : List K → Option K
  | [] => none
  | i :: is => if nodeOK v i then every is else some i

def memo : List K → List K → Option K
  | [], _ => none
  | i :: is, seen =>
    if i ∈ seen ∧ v.keyOK i = true then memo is seen
    else if nodeOK v i then memo is (v.members i ++ seen) else some i

theorem scanExact (ks seen : List K)
    (inv : ∀ j ∈ seen, v.keyOK j = true → nodeOK v j = true) :
    memo v ks seen = every v ks := by
  induction ks generalizing seen with
  | nil => rfl
  | cons k ks ih =>
    rw [memo, every]
    split
    next hit => simp [inv k hit.1 hit.2, ih seen inv]
    next =>
      split
      next good =>
        apply ih
        intro j hj own
        rcases List.mem_append.mp hj with hj | hj
        · exact sibling v k j good hj own
        · exact inv j hj own
      next => rfl

theorem nodeChecks (ks : List K) : memo v ks [] = every v ks :=
  scanExact v ks [] (by simp)

-- A matching sibling list alone cannot certify a different stored node ID.
def mismatched : TableView Nat where
  keyOK k := k == 0
  present _ := true
  members _ := [0, 1]
  standaloneOK _ := true
  groupOK _ := true

theorem keyRequired : memo mismatched [0, 1] [] = some 1 := by decide +kernel
end

-- Version 2 only accepts the low three flag bits. The type reader therefore
-- passes the length of the already constructed prefix to r_type_ref. Its
-- upper 32 bits are zero, so the sentinel arm cannot be selected.
theorem earlier (prior ref : Nat) (cap : prior ≤ 1000000)
    (guard : ref < prior &&& 4294967295) :
    ref < prior ∧ ref + 1 ≠ prior >>> 32 := by
  have bound : prior < 2^32 := by omega
  have masked : prior &&& 4294967295 = prior :=
    Nat.and_two_pow_sub_one_of_lt_two_pow bound
  rw [masked] at guard
  rw [Nat.shiftRight_eq_div_pow, Nat.div_eq_of_lt bound]
  omega

-- A type's children have earlier indices. Lists and maps consume one step,
-- products and sums go via the children loop and consume two per level.
-- Node parameter arrays may consume one step before the first table lookup.
inductive Walk (n : Nat) : Nat → Nat → Prop where
  | root {i first : Nat} : i < n → first ≤ 1 → Walk n i (2*n + 16 - first)
  | down {i j f d : Nat} : Walk n i f → j < i → (d = 1 ∨ d = 2) → Walk n j (f - d)

theorem walkBound {n i f : Nat} (path : Walk n i f) :
    2*i + 17 ≤ f ∧ f ≤ 2*n + 16 := by
  induction path <;> omega

theorem walkFuel {n i f : Nat} (cap : n ≤ 1000000) (path : Walk n i f) :
    8 < f ∧ f ≤ 1000000000000 ∧ f-1 < f ∧ f-2 < f-1 := by
  have := walkBound path
  omega

-- Indexing is first-occurrence insertion. The old miss branch computes the
-- same type key again at the same position with the same table and walk bound.
variable {Table Key Index : Type}
def oldStep (key : Table → Nat → Key) (lookup : Index → Key → Option Nat)
    (put : Index → Key → Nat → Index) (ts : Table) (idx : Index) (i : Nat) :=
  match lookup idx (key ts i) with
  | none => put idx (key ts i) i
  | some _ => idx

def newStep (key : Table → Nat → Key) (lookup : Index → Key → Option Nat)
    (put : Index → Key → Nat → Index) (ts : Table) (idx : Index) (i : Nat) :=
  let k := key ts i
  match lookup idx k with
  | none => put idx k i
  | some _ => idx

theorem indexExact (key : Table → Nat → Key) (lookup : Index → Key → Option Nat)
    (put : Index → Key → Nat → Index) (ts : Table) (idx : Index) (visits : List Nat) :
    visits.foldl (newStep key lookup put ts) idx = visits.foldl (oldStep key lookup put ts) idx := by
  rfl

-- The probe is evaluated even on a hit. If the key calculation stops,
-- neither algorithm reaches the lookup or insertion.
theorem indexStop {E : Type} (probe : Except E Key) (lookup : Key → Option Nat)
    (insert : Key → Index) (original : Index) :
    (do let k ← probe
        match lookup k with
        | none => return insert (← probe)
        | some _ => return original) =
    (show Except E Index from do
        let k ← probe
        match lookup k with
        | none => return insert k
        | some _ => return original) := by
  cases probe with
  | error => rfl
  | ok k =>
    simp only [bind, Except.bind]

-- Six unchanged fields and the raw type table. The traversal can see the
-- node map and primary names. Its separate pool includes all type entries,
-- the entire byte-key index, and all nine primitive IDs.
structure Frame (N P Other : Type) where
  nodes : N
  primary : P
  nameFlagsAliasesCerts : Other

structure Mod (N P Other Types : Type) where
  frame : Frame N P Other
  types : Types

structure Static (N P Other Types Pool D : Type) where
  init : Types → Pool
  nodes : N → P → Pool → Types × List D
  briefs : Mod N P Other Types → Option D

variable {N P Other Types Pool D : Type}
local notation "M" => Mod N P Other Types
local notation "S" => Static N P Other Types Pool D

def check (s : S) (m : M) : M × List D :=
  let r := s.nodes m.frame.nodes m.frame.primary (s.init m.types)
  let updated := {m with types := r.1}
  (updated, if r.2.isEmpty then (s.briefs updated).toList else r.2)

-- The extended checker returns the very pool consumed by the traversal.
-- Old clients still see the first two fields.
def withSeed (s : S) (m : M) : (M × List D) × Pool :=
  let pool := s.init m.types
  let r := s.nodes m.frame.nodes m.frame.primary pool
  let updated := {m with types := r.1}
  ((updated, if r.2.isEmpty then (s.briefs updated).toList else r.2), pool)

theorem seedExact (s : S) (m : M) :
    withSeed s m = (check s m, s.init m.types) := rfl

theorem frameExact (s : S) (m : M) : (check s m).1.frame = m.frame := rfl

-- In particular this proves equality of the *whole* diagnostic list. No
-- assumption about correctness or idempotence of interning is required.
theorem stable (s : S) (m : M)
    (guard : s.init m.types = s.init (check s m).1.types) :
    check s (check s m).1 = check s m := by
  unfold check at guard ⊢
  dsimp only at guard ⊢
  rw [← guard]

variable [DecidableEq Pool]
def repeatCheck (s : S) (m : M) : M × Pool :=
  let first := (check s m).1
  let second := (check s first).1
  (second, s.init second.types)

def reuse (s : S) (m : M) : M × Pool :=
  let r := withSeed s m
  let first := r.1.1
  let ready := s.init first.types
  if r.2 = ready then (first, ready)
  else
    let second := (check s first).1
    (second, s.init second.types)

theorem normalization (s : S) (m : M) : reuse s m = repeatCheck s m := by
  unfold reuse repeatCheck
  rw [seedExact]
  dsimp only
  split
  · rename_i h
    rw [stable s m h]
  · rfl

-- The caller supplies the unchanged continuation, including the source name,
-- filters, aliases, contract policy, trace setting, budgets, and diagnostics.
-- Both sides use the exact same decoder on every byte string, including errors.
variable {Bytes Error Targets Filter Reply : Type}
def run (s : S) (prepare : M → M × Pool)
    (decode : Bytes → Except Error M) (refuse : M → List D → Error)
    (resolve : M → Targets → Except Error Filter)
    (exec : M → Pool → Filter → Reply) (input : Bytes) (ts : Targets) : Except Error Reply := do
  let m ← decode input
  let r := check s m
  if !r.2.isEmpty then throw (refuse r.1 r.2)
  let f ← resolve r.1 ts
  let ready := prepare m
  return exec ready.1 ready.2 f

theorem runExact (s : S) (decode : Bytes → Except Error M) (refuse : M → List D → Error)
    (resolve : M → Targets → Except Error Filter) (exec : M → Pool → Filter → Reply)
    (input : Bytes) (ts : Targets) :
    run s (reuse s) decode refuse resolve exec input ts =
    run s (repeatCheck s) decode refuse resolve exec input ts := by
  rw [show reuse s = repeatCheck s from funext (normalization s)]

-- Even if a shared walk can stop, no call that would be the first to stop
-- can be removed. For fixed frame data, finish includes checking nodes and
-- briefs. Its result contains both the new table and the diagnostics.
section
variable {T P E D : Type} [DecidableEq P]
variable (init : T → Except E P) (finish : P → Except E (T × D))

def twice (t : T) : Except E ((T × D) × P) := do
  let p ← init t
  let a ← finish p
  let q ← init a.1
  let b ← finish q
  return (b, ← init b.1)

def guarded (t : T) : Except E ((T × D) × P) := do
  let p ← init t
  let a ← finish p
  let q ← init a.1
  if p = q then return (a, q)
  let again ← init a.1
  let b ← finish again
  return (b, ← init b.1)

theorem stopsExact (t : T) : guarded init finish t = twice init finish t := by
  unfold guarded twice
  cases h : init t with
  | error => rfl
  | ok p =>
    simp only [bind, Except.bind]
    cases f : finish p with
    | error => rfl
    | ok a =>
      simp only
      cases g : init a.1 with
      | error => rfl
      | ok q =>
        by_cases e : p = q
        · subst q
          simp [f, g, pure, Except.pure]
        · simp [e]
end

-- A checker can grow its table. Even equal table lengths need not suffice.
-- Make a change visible only in the index component of the initialized pool.
def witness : Static Unit Unit Unit Bool (Unit × Bool × Unit) Nat where
  init b := ((), b, ())
  nodes _ _ p := (!p.2.1, if p.2.1 then [9] else [])
  briefs _ := none

def exampleInput : Mod Unit Unit Unit Bool := ⟨⟨(), (), ()⟩, false⟩
theorem guardRequired :
    (check witness exampleInput).2 = [] ∧
    (check witness (check witness exampleInput).1).2 = [9] ∧
    (check witness exampleInput).1.types ≠ (repeatCheck witness exampleInput).1.types ∧
    (reuse witness exampleInput).1.types = false := by decide +kernel

end LoaderReuse
#print axioms LoaderReuse.envelope
#print axioms LoaderReuse.widths
#print axioms LoaderReuse.joinExact
#print axioms LoaderReuse.readers
#print axioms LoaderReuse.flagsSmall
#print axioms LoaderReuse.decoded
#print axioms LoaderReuse.indexExact
#print axioms LoaderReuse.seedExact
#print axioms LoaderReuse.frameExact
#print axioms LoaderReuse.stable
#print axioms LoaderReuse.normalization
#print axioms LoaderReuse.runExact
#print axioms LoaderReuse.earlier
#print axioms LoaderReuse.walkBound
#print axioms LoaderReuse.walkFuel
#print axioms LoaderReuse.indexStop
#print axioms LoaderReuse.sibling
#print axioms LoaderReuse.scanExact
#print axioms LoaderReuse.nodeChecks
#print axioms LoaderReuse.keyRequired
#print axioms LoaderReuse.stopsExact
#print axioms LoaderReuse.guardRequired
