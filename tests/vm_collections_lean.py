"""Project the checker, cached byte, allocated sum and binary-search operations into Lean."""

import os
import re
import subprocess

from guarantees import digest, require
import self_proof_lean as lookup


def kernel(root, rule, calls, routes, broken, reversed_search):
    script = root / "VmCollections.lean"
    selected = " ∧ ".join("check " + " ".join(f"({x})" for x in xs) + " = 1" for xs in calls.values())
    prefix = "import Std\n" + lookup.TEST.replace("EXPR", lookup.project(rule["body"])).replace("SELECTED", selected)

    def check(byte, tag, branch):
        source = PROOF.replace("BYTE_PAYLOAD", {"%1": "n", 0: "0"}[byte])
        source = source.replace("SOME_TAG", {"$1": "1", 0: "0"}[tag])
        source = source.replace("CMP", {"lt": "<", "gt": ">"}[branch])
        script.write_text(prefix + source)
        run = subprocess.run(["lean", "+" + lookup.VERSION, script.name], cwd=root,
                             env=dict(os.environ, LEAN_PATH=str(root)), text=True, capture_output=True, timeout=90)
        claims = re.findall(r"^'Collections\.(\w+)' depends on axioms: \[([^\]]*)\]$", run.stdout, re.M)
        require(len(claims) == 8 and {name for name, _ in claims} ==
                {"compilerBytes", "compilerList", "compilerMaps", "result", "listResult",
                 "byteResult", "search", "mapResult"}, (run.stdout[-1200:], run.stderr))
        return run, dict(claims)

    # Replay one changed instruction at a time. Keep the original requirements,
    # including a concrete kernel-reduced witness for each corrupted route.
    for i, replacement, affected in (
        (0, broken[0], {"byteResult", "compilerBytes"}),
        (1, broken[1], {"result", "listResult", "mapResult", "compilerList", "compilerMaps"}),
        (2, reversed_search[2], {"search", "mapResult", "compilerMaps"}),
    ):
        changed = list(routes)
        changed[i] = replacement
        bad, claims = check(*changed)
        require(bad.returncode == 1 and "decide" in bad.stdout and "false" in bad.stdout and
                {n for n, deps in claims.items() if "sorryAx" in deps} == affected, bad.stdout[-1500:])
    run, claims = check(*routes)
    require(run.returncode == 0 and not run.stderr and "sorry" not in run.stdout and "warning:" not in run.stdout,
            (run.stdout[-1500:], run.stderr))
    for name, axioms in claims.items():
        require(set(axioms.split(", ")) <= {"propext", "Classical.choice", "Quot.sound"}, (name, axioms))
    return dict(lean=lookup.VERSION, script_sha256=digest(script), axioms=claims, kernel_controls=3)


PROOF = r"""
namespace Collections
abbrev Word := BitVec 64
-- ValSlot fields 1 and 2. On integer slots the first field is the integer.
-- On sum slots they are the tag and payload handle.
abbrev Cell := Word × Word
abbrev Heap := List Cell
def box (n : Nat) : Word := BitVec.ofNat 64 n <<< 1
def index (h : Word) := (h >>> 1).toNat
def value (a : Heap) (h : Word) : Int :=
  if (h &&& 1) != 0 then (h.sshiftRight 1).toInt
  else (a[index h]?.getD (0,0)).1.toInt
def valid (a : Heap) (h : Word) := (h &&& 1) ≠ 0 ∨ index h < a.length

theorem unbox (n : Nat) (cap : n < 2^62) : index (box n) = n := by
  rw [index, box, BitVec.toNat_ushiftRight, BitVec.toNat_shiftLeft,
      BitVec.toNat_ofNat, Nat.shiftLeft_eq, Nat.shiftRight_eq_div_pow,
      Nat.mod_eq_of_lt (show n < 2^64 by omega),
      Nat.mod_eq_of_lt (show n * 2^1 < 2^64 by omega)]
  omega

theorem preserve (a more : Heap) (h : Word) (ok : valid a h) :
    value (a ++ more) h = value a h := by
  rcases ok with odd | present
  · simp only [value, bne_iff_ne, ite_eq_left odd]
  · rw [value, List.getElem?_append_left present, ← value]

-- The outer option rejects a missing slot or invalid branch tag.
def observe (a : Heap) (h : Word) : Option (Option Int) := do
  let c ← a[index h]?
  if c.1 = 0 then return none
  else if c.1 = 1 then return some (value a c.2)
  else none

def mkSum (a : Heap) (r : Option Word) : Option (Option Int) :=
  let slot : Cell := match r with
    | none => (0,0)
    | some h => (SOME_TAG,h)
  observe (a ++ [slot]) (box a.length)

theorem result (a : Heap) (r : Option Word) (cap : a.length < 2^62)
    (ok : ∀ h, r = some h → valid a h) :
    mkSum a r = some (r.map (value a)) := by
  cases r with
  | none =>
    simp only [mkSum, observe, unbox _ cap, List.getElem?_append_right (Nat.le_refl _), Nat.sub_self]
    rfl
  | some h =>
    simp only [mkSum, observe, unbox _ cap, List.getElem?_append_right (Nat.le_refl _), Nat.sub_self]
    change some (some (value (a ++ [(1,h)]) h)) = _
    rw [preserve _ _ _ (ok h rfl)]
    rfl

def atIndex {α} (xs : List α) (i : Int) := if i < 0 then none else xs[i.toNat]?

theorem listResult (a : Heap) (xs : List Word) (i : Word) (cap : a.length < 2^62)
    (ok : ∀ h ∈ xs, valid a h) :
    mkSum a (atIndex xs (value a i)) =
      some (atIndex (xs.map (value a)) (value a i)) := by
  apply Eq.trans (result a _ cap ?_)
  · simp only [atIndex, List.getElem?_map]
    split <;> rfl
  · intro h found
    apply ok
    unfold atIndex at found
    split at found
    · contradiction
    exact List.mem_of_getElem? found

def tag (n : Nat) : Word := (BitVec.ofNat 64 n <<< 1) ||| 1
def byteCell (n : Nat) : Cell := (1, tag BYTE_PAYLOAD)
def seed : Heap := [(0,0),(0,0),(1,0),(0,0)]
def init : Nat → Heap
  | 0 => seed
  | n+1 => init n ++ [byteCell n]

theorem initialized (n : Nat) : init n = seed ++ (List.range n).map byteCell := by
  induction n with
  | zero => rfl
  | succ n ih => rw [init, ih, List.range_succ, List.map_append, List.append_assoc]; rfl

theorem decodeByte (a : Heap) (b : Fin 256) : value a (tag b.val) = b.val := by
  have bits : ∀ i : Fin 256, (tag i.val &&& 1) ≠ 0 ∧
      ((tag i.val).sshiftRight 1).toInt = (i.val : Int) := by decide +kernel
  rw [value, ite_eq_left (bne_iff_ne.mpr (bits b).1), (bits b).2]

def byteHandle : Option (Fin 256) → Word
  | none => 6
  | some b => ((4 : Word) + BitVec.ofNat 64 b.val) <<< 1

theorem reserved (more : Heap) (r : Option (Fin 256)) :
    observe (init 256 ++ more) (byteHandle r) = some (r.map fun b => (b.val : Int)) := by
  rw [initialized, List.append_assoc]
  cases r with
  | none =>
    have e : index (byteHandle none) = 3 := by decide +kernel
    rw [observe, e, List.getElem?_append_left (by decide : 3 < seed.length)]
    rfl
  | some b =>
    have e : byteHandle (some b) = box (4+b.val) := by
      rw [byteHandle, box, BitVec.ofNat_add]
      rfl
    rw [observe, e, unbox _ (by omega), List.getElem?_append_right (show seed.length ≤ 4+b.val by
      change 4 ≤ 4+b.val
      omega)]
    have j : 4 + b.val - seed.length = b.val := by change 4 + b.val - 4 = _; omega
    rw [j, List.getElem?_append_left (by simp), List.getElem?_map, List.getElem?_range b.isLt]
    change some (some (value _ (tag b.val))) = _
    rw [decodeByte]
    rfl

-- Inline index takes byte_at directly. An even index requests vm_exec_inst.
def readByte (a : Heap) (xs : List (Fin 256)) (i : Word) :=
  if (i &&& 1) != 0 then byteHandle (atIndex xs (i.sshiftRight 1).toInt)
  else byteHandle (atIndex xs (value a i))

theorem byteResult (more : Heap) (xs : List (Fin 256)) (i : Word) :
    let a := init 256 ++ more
    observe a (readByte a xs i) = some ((atIndex xs (value a i)).map fun b => (b.val : Int)) := by
  dsimp only
  unfold readByte
  split
  · rename_i odd
    rw [reserved, value, ite_eq_left odd]
  · rw [reserved]

def mid (l h : Nat) :=
  let x := BitVec.ofNat 64 l
  let y := BitVec.ofNat 64 h
  (x + ((y - x) >>> 1)).toNat

theorem midpoint (l h : Nat) (h₀ : l < h) (h₁ : h < 2^63) :
    l ≤ mid l h ∧ mid l h < h := by
  have a : (BitVec.ofNat 64 l).toNat = l := Nat.mod_eq_of_lt (by omega)
  have b : (BitVec.ofNat 64 h).toNat = h := Nat.mod_eq_of_lt (by omega)
  have c : BitVec.ofNat 64 l ≤ BitVec.ofNat 64 h := by
    rw [BitVec.le_def, a, b]
    omega
  unfold mid
  dsimp only
  rw [BitVec.toNat_add, BitVec.toNat_ushiftRight, BitVec.toNat_sub_of_le c, a, b,
      Nat.shiftRight_eq_div_pow, Nat.mod_eq_of_lt (by omega)]
  omega

-- cmp i compares stored key i to this query. This condition follows from
-- strictly sorted, unique keys and a consistent three-way comparison.
def ordered (cmp : Nat → Int) (n : Nat) :=
  ∀ i j, i < j → j < n → cmp i < 0 ∨ 0 < cmp j

def binary (cmp : Nat → Int) : Nat → Nat → Nat → Option Nat
  | 0, _, _ => none
  | fuel+1, l, h =>
    if l ≥ h then none else
    let m := mid l h
    if cmp m = 0 then some m
    else if cmp m CMP 0 then binary cmp fuel (m+1) h
    else binary cmp fuel l m

theorem search (cmp : Nat → Int) (n : Nat) (sorted : ordered cmp n) (lim : n < 2^63)
    (fuel l h : Nat) (bound : h ≤ n) (enough : h-l ≤ fuel) (i : Nat) :
    binary cmp fuel l h = some i ↔ l ≤ i ∧ i < h ∧ cmp i = 0 := by
  induction fuel generalizing l h with
  | zero =>
    rw [binary]
    simp
    omega
  | succ fuel ih =>
    rw [binary]
    split
    · simp
      omega
    rename_i p
    obtain ⟨a,b⟩ := midpoint l h (by omega) (by omega)
    dsimp only
    have same : i = mid l h → cmp i = cmp (mid l h) := congrArg cmp
    have left : i < mid l h → cmp i < 0 ∨ 0 < cmp (mid l h) :=
      fun e => sorted _ _ e (by omega)
    have right : mid l h < i → i < h → cmp (mid l h) < 0 ∨ 0 < cmp i :=
      fun e _ => sorted _ _ e (by omega)
    split
    · rw [Option.some.injEq]
      omega
    split
    · rw [ih _ _ bound (by omega)]
      omega
    · rw [ih _ _ (by omega) (by omega)]
      omega

def mapRead (a : Heap) (xs : List Word) (cmp : Nat → Int) :=
  mkSum a ((binary cmp xs.length 0 xs.length).bind fun j => xs[j]?)

theorem mapResult (a : Heap) (xs : List Word) (cmp : Nat → Int) (sorted : ordered cmp xs.length)
    (lim : xs.length < 2^63) (cap : a.length < 2^62) (ok : ∀ h ∈ xs, valid a h) :
    (∀ i, i < xs.length → cmp i = 0 →
        mapRead a xs cmp = some (xs[i]?.map (value a))) ∧
    ((∀ i, i < xs.length → cmp i ≠ 0) → mapRead a xs cmp = some none) := by
  have eq := search cmp xs.length sorted lim xs.length 0 xs.length (by omega) (by omega)
  constructor
  · intro i lt same
    rw [mapRead, (eq i).mpr ⟨by omega,lt,same⟩]
    exact result a xs[i]? cap (fun h found => ok h (List.mem_of_getElem? found))
  · intro missing
    have absent : binary cmp xs.length 0 xs.length = none := by
      cases e : binary cmp xs.length 0 xs.length with
      | none => rfl
      | some i =>
        obtain ⟨_,lt,same⟩ := (eq i).mp e
        exact False.elim (missing i lt same)
    rw [mapRead, absent]
    exact result a none cap (by simp)

-- Feed a decoded VM result to the three-block compiler projection.
def follow (op absent kind slot : Int) (q : Option (Option Int)) :=
  q.bind fun x => runLookup (fun _ => x) op absent kind slot

theorem checked (op want absent fallback kind slot : Int) (q : Option Int)
    (accept : check op want absent fallback kind slot = 1) :
    follow op absent kind slot (some q) = some (q.getD fallback) :=
  sound (fun _ => q) _ _ _ _ _ _ accept

theorem compilerBytes (more : Heap) (xs : List (Fin 256)) (i : Word) :
    let a := init 256 ++ more
    follow 70 0 1 0 (observe a (readByte a xs i)) =
      some (((atIndex xs (value a i)).map fun b => (b.val : Int)).getD 0) := by
  dsimp only
  rw [byteResult]
  exact checked 70 70 0 0 1 0 _ (by decide +kernel)

theorem compilerList (a : Heap) (xs : List Word) (i : Word) (cap : a.length < 2^62)
    (ok : ∀ h ∈ xs, valid a h) :
    follow 84 0 1 0 (mkSum a (atIndex xs (value a i))) =
      some ((atIndex (xs.map (value a)) (value a i)).getD 0) := by
  rw [listResult a xs i cap ok]
  exact checked 84 84 0 0 1 0 _ (by decide +kernel)

theorem compilerMaps (a : Heap) (xs : List Word) (cmp : Nat → Int) (sorted : ordered cmp xs.length)
    (lim : xs.length < 2^63) (cap : a.length < 2^62) (ok : ∀ h ∈ xs, valid a h) :
    (∀ i, i < xs.length → cmp i = 0 →
        follow 88 (-1) 1 0 (mapRead a xs cmp) = some ((xs[i]?.map (value a)).getD (-1))) ∧
    ((∀ i, i < xs.length → cmp i ≠ 0) → follow 88 (-1) 1 0 (mapRead a xs cmp) = some (-1)) := by
  obtain ⟨found,missing⟩ := mapResult a xs cmp sorted lim cap ok
  have rule := checked 88 88 (-1) (-1) 1 0
  constructor
  · intro i lt same
    rw [found i lt same]
    exact rule _ (by decide +kernel)
  · intro absent
    rw [missing absent]
    exact rule none (by decide +kernel)

example : byteCell 255 = (1, tag 255) := by decide +kernel
example : mkSum [] (some 3) = some (some 1) := by decide +kernel
example : binary (fun i => i) 2 0 2 = some 0 := by decide +kernel

#print axioms compilerBytes
#print axioms compilerList
#print axioms compilerMaps

#print axioms result
#print axioms listResult
#print axioms byteResult
#print axioms search
#print axioms mapResult
end Collections
"""
