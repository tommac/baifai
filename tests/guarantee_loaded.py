"""Kernel and VM regression tests for the two single-entry modules in verification/loaded."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from guarantee_model import SOURCES, VERSION
from guarantees import HIGH, LOW, calls, digest, require, scope

HERE = Path(__file__).resolve().parents[1]
SOURCE = HERE / "verification/loaded"
# Opt-in profile for the call-free input programs on the TCO interpreter.
# Bind every mutant to the reviewed source. No other VM test inherits this profile.
VM_232 = {
    "source": "fcac1c54b523c6a5be91dbe98711fb010c15e543c758f2102a3b159e89feaa34",
    "original": "8d8e857feb6d0208aca72cbeeda48d5cb07b154b2f94ff0d9b9364f89b56b828",
    "swapped": "8a48157abd319a5c7cda40cc58e85dac9e226081ea1c82f41a69f8f190ce20df",
    "boxed": "7eb552dfd17529a2585136b8c296b2f8f818b50d8e228c7a3c0d0473868060bd",
}
# A second, independent profile. Never derive any pin from the VM under test.
VM_NODE = {
    "source": "72849fdec68c7c5c55729b875cdf9f716d83a7022c670d32852871c794b7322f",
    "original": "903faeab107e38748fa6569f4e986a1b03e5d2f10d77b2c6fcf6858690d14d97",
    "swapped": "fe0babc298c0a87c70dbf9b1fd3570fbbd156f4c797cac552cf6930a5d816c37",
    "boxed": "0e3fe5d3453ee128c22f1ae1155afbf2dad75fd9453ee7d2a434febdd72aad43",
}
TAIL_PROFILES = {"--vm-2.3.2": VM_232, "--vm-node": VM_NODE}


def tail_profile(source):
    profiles = {p["source"]: p for p in TAIL_PROFILES.values()}
    require(source in profiles, "unreviewed tail interpreter")
    return profiles[source]


PIN = {
    "sentinel": ("choose", "a613128ec72b77c3b98932b12db61f60114387d976f786b733afc5ea41565633",
                 "a8adf4ebb7af6f8f27f6cb31f2870f5efc3ddc9240b6c0ec9afe97bc1e612d5b"),
    "checker": ("admit", "3515fc2fda5a1e983206d84130dd3b0dee24666ae6cded4f3c16e9b8036953c8",
                "95612df616a06327c4891ffcbd53e2c0bb87ec48c9c8f35706b7b2f633a181aa"),
}

# The exact source and image pins include the postcondition and the serialized claims.
# Neither one is a premise of the kernel's result theorem.
KERNEL = r"""
import BAIFAIProver.Decode
open BAIFAIProver.Safety
open BAIFAIProver.SafeDiv (Fits)
set_option maxRecDepth 16384
set_option maxHeartbeats 4000000

def target : Bytes := TARGET_BYTES
def rule : Bytes := RULE_BYTES
def brokenRule : Bytes := BROKEN_RULE
def brokenTarget : Bytes := BROKEN_TARGET

def ascii (s : String) : Bytes := s.toList.map Char.toNat

-- Only the two audited layouts. Single pure i64 signature, no SCC, rank or precondition.
-- Alias 0 has to name the only node. Check the certificate framing, ignore its claims.
-- The harness checks both payload SHA-256 and the pinned full images.
def loadOne (b : Bytes) (name entry : String) (arity postBytes : Nat)
    (certified : Bool := true) : Option Program := do
  let size := b.length - 48
  let flags := if certified then 6 else 0
  guard (b.take 16 = [66,65,73,70,65,73,0,2,flags,0,0,0,size % 256,size / 256,0,0])
  let descriptor := [2,0,0,0,name.length] ++ ascii name ++ [1,2,1,entry.length] ++ ascii entry ++ [0,1]
  guard ((b.drop 48).take descriptor.length = descriptor)
  let node := b.drop (48 + descriptor.length)
  let id := node.take 32
  let len := node.length - 36 - (if certified then 123 else 34)
  guard (id.length = 32 ∧ (node.drop 32).take 4 = [len,0,0,0])
  let tail := node.drop (36 + len)
  guard (tail.take 34 = [1,0] ++ id)
  if certified then guard ((tail.drop 34).take 34 = [1] ++ id ++ [55])
  let rawFn := (node.drop 36).take len
  let head := [0,arity] ++ List.replicate (arity + 5) 0
  guard (rawFn.take (head.length+1) = head ++ [1])
  let (n,p) ← decode 0 (head ++ [0] ++ rawFn.drop (head.length + postBytes))
  guard (n = arity)
  return p

def kernelCode : Program := [
  .branch .eq 0 0 1 5, .branch .eq 1 (-1) 2 5,
  .branch .eq 2 1 3 5, .branch .eq 3 0 4 5,
  .ret (.lit 1), .ret (.lit 0)]

def path (i : Nat) (k : Int) (y n : Nat) : Program :=
  [.branch .eq i k 1 2, .ret (.slot y), .ret (.slot n)]

theorem ruleBytes : loadOne rule "checker" "admit" 4 86 = some kernelCode := by decide +kernel
theorem targetBytes : loadOne target "sentinel" "choose" 2 50 = some (path 0 (-1) 1 0) := by decide +kernel
theorem badEntry : loadOne target "sentinel" "admit" 2 50 = none := by decide +kernel

def decidePath (i k y n : Int) :=
  (loadOne rule "checker" "admit" 4 86).bind fun code =>
    execute code 5 0 (inputs 4 (fun j => match j with
      | 0 => i | 1 => k | 2 => y | _ => n))

theorem exactVerdict (i k y n : Int) : decidePath i k y n =
    some (if i = 0 ∧ k = -1 ∧ y = 1 ∧ n = 0 then 1 else 0) := by
  unfold decidePath
  rw [ruleBytes]
  have h0 : Fits 0 := by decide
  have h1 : Fits 1 := by decide
  by_cases a : i = 0 <;> by_cases b : k = -1 <;>
    by_cases c : y = 1 <;> by_cases d : n = 0 <;>
    simp [kernelCode, inputs, execute, BAIFAIProver.Safety.read, evalTest, a, b, c, d, h0, h1]

def admits (p : Program) : Prop :=
  ∃ i k y n, p = path i k y n ∧ decidePath i k y n = some 1

def args (x f : Int) := inputs 2 fun j => if j = 0 then x else f
def required (x f : Int) := if x = -1 then f else x

theorem acceptedShape {p : Program} (ok : admits p) : p = path 0 (-1) 1 0 := by
  obtain ⟨i,k,y,n,rfl,h⟩ := ok
  rw [exactVerdict] at h
  split at h
  · have slots : i = 0 ∧ k = -1 ∧ y = 1 ∧ n = 0 := by omega
    obtain ⟨rfl,rfl,rfl,rfl⟩ := slots
    rfl
  · contradiction

theorem sound {p : Program} (ok : admits p) (x f : Int) :
    execute p 2 0 (args x f) = some (required x f) := by
  rw [acceptedShape ok]
  by_cases a : x = -1 <;> simp [path, args, inputs, execute, BAIFAIProver.Safety.read, evalTest, required, a]

-- Scalar fragment after resolving argument handles. Split EQ and BR as the VM does.
-- The engine's allocations, call fuel, effects and contract regions are outside this relation.
inductive Phase where
  | block (pc : Nat)
  | br (reg : Bool) (yes no : Nat)
  | done (value : Int)

-- Abstract fast path. The concrete boxed allocation and reads are checked below.
abbrev Word := BitVec 64
def inlineable (x : Word) : Bool := (x <<< 1).sshiftRight 1 == x
def tag (x : Word) : Word := (x <<< 1) ||| 1
def fastEq (x : Word) :=
  if inlineable x then tag x == tag (-1) else x == (-1)
theorem untag (x : Word) (hx : inlineable x = true) : (tag x).sshiftRight 1 = x := by
  have eq : (tag x).sshiftRight 1 = (x <<< 1).sshiftRight 1 := by
    ext i hi
    simp [tag, BitVec.getElem_sshiftRight, BitVec.msb_or]
  rw [eq]
  simpa [inlineable] using hx

theorem exactFast (x : Word) : fastEq x = (x == -1) := by
  unfold fastEq
  split
  · rename_i h
    by_cases e : tag x = tag (-1)
    · have k := congrArg (fun z : Word => z.sshiftRight 1) e
      rw [untag _ h, untag _ (by decide +kernel)] at k
      rw [k]
      simp
    · have j : x ≠ -1 := fun q => e (congrArg tag q)
      rw [beq_eq_false_iff_ne.mpr e, beq_eq_false_iff_ne.mpr j]
  · rfl
def boolH (b : Bool) : Int := if b then 4 else 2
def toBool (h : Int) : Option Bool := if h = 4 then some true else if h = 2 then some false else none
theorem boolHandle (b : Bool) : toBool (boolH b) = some b := by cases b <;> rfl
theorem signedEq (x : Word) : toBool (boolH (fastEq x)) = some (x.toInt == -1) := by
  rw [boolHandle, exactFast]
  have s : (-1 : Word).toInt = -1 := by decide +kernel
  rw [← s]
  rw [Option.some.injEq, Bool.eq_iff_iff, beq_iff_eq, beq_iff_eq, BitVec.toInt_inj]

def route (b : Bool) (yes no : Nat) := [yes,no][if b then VM_YES else VM_NO]?

theorem branchTargets (b : Bool) (yes no : Nat) :
    route b yes no = some (if b then yes else no) := by cases b <;> rfl
theorem swappedTargets :
    [1,2][BAD_YES]? ≠ route true 1 2 ∧ [1,2][BAD_NO]? ≠ route false 1 2 := by decide +kernel

def step (p : Program) (store : Store Int) : Phase → Option Phase
  | .block pc => do
    match ← p[pc]? with
    | .branch .eq i k yes no => return .br ((← store i) == k) yes no
    | .ret (.slot i) => return .done (← store i)
    | _ => none
  | .br b yes no => (route b yes no).map Phase.block
  | .done _ => none

theorem scalarSteps {p : Program} (ok : admits p) (x f : Int) :
    let next := step p (args x f)
    next (.block 0) = some (.br (x == -1) 1 2) ∧
    next (.br (x == -1) 1 2) = some (.block (if x = -1 then 1 else 2)) ∧
    next (.block (if x = -1 then 1 else 2)) = (execute p 2 0 (args x f)).map Phase.done := by
  rw [sound ok, acceptedShape ok]
  by_cases a : x = -1 <;> simp [step, branchTargets, path, args, inputs, required, a]

theorem loaded (x f : Int) :
    (loadOne target "sentinel" "choose" 2 50).bind (fun p => execute p 2 0 (args x f))
      = some (required x f) := by
  rw [targetBytes]
  exact sound ⟨0, -1, 1, 0, rfl, by rw [exactVerdict]; decide⟩ x f

-- Relate the concrete tag comparison and the chosen branch to the loaded path.
theorem selected (x fallback : Word) :
    (do let b ← toBool (boolH (fastEq x))
        let pc ← route b 1 2
        execute (path 0 (-1) 1 0) 1 pc (args x.toInt fallback.toInt))
      = (loadOne target "sentinel" "choose" 2 50).bind
          (fun p => execute p 2 0 (args x.toInt fallback.toInt)) := by
  rw [loaded, signedEq]
  by_cases h : x.toInt = -1 <;>
    simp [branchTargets, path, args, inputs, execute, BAIFAIProver.Safety.read, required, h]

-- Project the first two fields of a ValSlot and the arena of a VmSt.
-- VM_WRITE and BROKEN_WRITE are the payload operands of vm_mk_i64, not input claims.
abbrev Slot := Word × Word
abbrev Arena := List Slot
def putInt (write : Word → Word) (a : Arena) (x : Word) : Arena × Word :=
  if inlineable x then (a, tag x)
  else (a ++ [(2,write x)], (BitVec.ofNat 64 a.length) <<< 1)
def makeInt := putInt (fun x => VM_WRITE)
def badInt := putInt (fun _ => BROKEN_WRITE)
def getSlot (a : Arena) (h : Word) := a[(h >>> 1).toNat]?.getD (0,0)
def asInt (a : Arena) (h : Word) :=
  if (h &&& 1) != 0 then h.sshiftRight 1 else (getSlot a h).2
def kind (a : Arena) (h : Word) : Word :=
  if (h &&& 1) != 0 then 2 else (getSlot a h).1

theorem oddTag (x : Word) : (tag x &&& 1) ≠ 0 := by
  intro e
  have z := congrArg (fun y : Word => y.getLsbD 0) e
  simp [tag] at z

theorem boxIndex (n : Nat) (cap : n < 2^62) :
    let h := (BitVec.ofNat 64 n) <<< 1
    (h &&& 1) = 0 ∧ (h >>> 1).toNat = n ∧ h ≠ -4 := by
  have e : ((BitVec.ofNat 64 n) <<< 1).toNat = n * 2 := by
    rw [BitVec.toNat_shiftLeft, BitVec.toNat_ofNat, Nat.shiftLeft_eq,
        Nat.mod_eq_of_lt (show n < 2^64 by omega),
        Nat.mod_eq_of_lt (show n * 2^1 < 2^64 by omega)]
  dsimp only
  refine ⟨?_, ?_, ?_⟩
  · rw [BitVec.toNat_eq, BitVec.toNat_and, e]
    change n * 2 &&& 1 = 0
    rw [Nat.and_one_is_mod]
    omega
  · rw [BitVec.toNat_ushiftRight, e, Nat.shiftRight_eq_div_pow]
    omega
  · rw [Ne, BitVec.toNat_eq, e]
    change ¬ n * 2 = 18446744073709551612
    omega

-- A later allocation may extend the arena. It must preserve this handle's value.
theorem readAfterPush (a more : Arena) (x : Word) (cap : a.length < 2^62) :
    let b := (makeInt a x).1
    let h := (makeInt a x).2
    asInt (b ++ more) h = x ∧ kind (b ++ more) h = 2 ∧ h ≠ -4 := by
  unfold makeInt putInt
  split
  · rename_i ok
    have o := oddTag x
    have safe : tag x ≠ -4 := by
      intro eq
      rw [eq] at o
      exact o (by decide +kernel)
    refine ⟨?_,?_,safe⟩ <;> simp only [asInt, kind, bne_iff_ne, ite_eq_left o, untag x ok]
  · obtain ⟨o,i,s⟩ := boxIndex a.length cap
    refine ⟨?_,?_,s⟩ <;> simp only [asInt, kind, bne_iff_ne, o, ne_eq, not_true_eq_false, ↓reduceIte, getSlot, i] <;> simp

theorem readBoth (a : Arena) (x f : Word) (cap : a.length + 1 < 2^62) :
    let b := (makeInt a x).1
    let h := (makeInt a x).2
    let c := (makeInt b f).1
    let g := (makeInt b f).2
    asInt c h = x ∧ kind c h = 2 ∧ h ≠ -4 ∧ asInt c g = f := by
  have len : (makeInt a x).1.length < 2^62 := by
    unfold makeInt putInt
    split <;> simp <;> omega
  have pair := readAfterPush (makeInt a x).1 [] f len
  simp only [List.append_nil] at pair
  have old : ∃ more, (makeInt (makeInt a x).1 f).1 = (makeInt a x).1 ++ more := by
    unfold makeInt putInt
    split
    · exact ⟨[], (List.append_nil _).symm⟩
    · exact ⟨_, rfl⟩
  obtain ⟨more, eq⟩ := old
  have p := readAfterPush a more x (by omega)
  dsimp only at p
  rw [← eq] at p
  exact ⟨p.1,p.2.1,p.2.2,pair.1⟩

-- Project the opcode-32 path of vm_try_fast_inst for literal -1.
-- val_cmp has only two reachable non-error paths here, identical handles
-- and comparing two integer values. A kind mismatch is not an integer proof.
def compareSentinel (a : Arena) (h : Word) : Option Bool :=
  if h = -4 then none
  else if (h &&& 1) != 0 then some (h == tag (-1))
  else if h = tag (-1) then some true
  else if kind a h = 2 then
    let n := asInt a h
    let cmp : Word := if n = -1 then 0 else if n.toInt < -1 then -1 else 1
    some (cmp == 0)
  else none

theorem compareInt (a : Arena) (x f : Word) (cap : a.length + 1 < 2^62) :
    let b := (makeInt a x).1
    let h := (makeInt a x).2
    let c := (makeInt b f).1
    compareSentinel c h = some (x.toInt == -1) := by
  have valid := readBoth a x f cap
  dsimp only at valid ⊢
  unfold compareSentinel
  rw [ite_eq_right valid.2.2.1, ite_eq_left valid.2.1, valid.1]
  have same : (x.toInt == -1) = (x == -1) := by
    have s : (-1 : Word).toInt = -1 := by decide +kernel
    rw [← s, Bool.eq_iff_iff, beq_iff_eq, beq_iff_eq, BitVec.toInt_inj]
  rw [same]
  unfold makeInt putInt
  split
  · rename_i ii
    have e := exactFast x
    unfold fastEq at e
    rw [ite_eq_left ii] at e
    have o : ((tag x &&& 1) != 0) = true := bne_iff_ne.mpr (oddTag x)
    rw [ite_eq_left o, e]
  · have odd := oddTag (-1)
    obtain ⟨z,_,_⟩ := boxIndex a.length (by omega)
    have no : (BitVec.ofNat 64 a.length <<< 1) ≠ tag (-1) := by
      intro eq
      rw [eq] at z
      exact odd z
    have off : ¬((BitVec.ofNat 64 a.length <<< 1 &&& 1) != 0) = true := by
      rw [bne_iff_ne]
      exact not_not_intro z
    rw [ite_eq_right off, ite_eq_right no]
    dsimp only
    by_cases e : x = -1
    · rw [ite_eq_left e, e]
      decide +kernel
    · rw [ite_eq_right e, beq_eq_false_iff_ne.mpr e]
      split <;> decide +kernel

-- Compare, write result register 0, branch using the decoded targets,
-- read the return operand using the input environment, and unbox it.
def execHandles (mk : Arena → Word → Arena × Word) (a : Arena) (x f : Word) : Option Int := do
  let p ← loadOne target "sentinel" "choose" 2 50
  let .branch .eq 0 (-1) yes no ← p[0]? | none
  let (b,h) := mk a x
  let (c,g) := mk b f
  let cmp ← compareSentinel c h
  let regs := ([] : List Int) ++ [boolH cmp]
  let flag ← toBool (← regs[0]?)
  let pc ← route flag yes no
  let .ret (.slot i) ← p[pc]? | none
  let result ← [h,g][i]?
  return (asInt c result).toInt

theorem handleRefinement (a : Arena) (x f : Word) (cap : a.length + 1 < 2^62) :
    execHandles makeInt a x f = (loadOne target "sentinel" "choose" 2 50).bind
         (fun p => execute p 2 0 (args x.toInt f.toInt)) := by
  rw [loaded]
  have r := readBoth a x f cap
  have k := compareInt a x f cap
  dsimp only at k r
  unfold execHandles
  rw [targetBytes]
  by_cases e : x.toInt = -1 <;>
    simp [path, k, required, boolHandle, branchTargets, e, r.1, r.2.2.2]

theorem corruptPayload :
    execHandles badInt [] (-9223372036854775808) 10 = some 10 ∧
    execHandles makeInt [] (-9223372036854775808) 10 = some (-9223372036854775808) := by
  unfold execHandles
  rw [targetBytes]
  decide +kernel

#print axioms boxIndex
#print axioms readAfterPush
#print axioms readBoth
#print axioms compareInt
#print axioms handleRefinement
#print axioms corruptPayload

-- The changed code was built without certificates for these negative controls.
-- The real VM must reject the same calls with the original postconditions enabled.
theorem wrongReturn :
    (loadOne brokenTarget "sentinel" "choose" 2 50 false).bind
      (fun p => execute p 2 0 (args (-1) 1)) = some (-1) ∧
    required (-1) 1 = 1 := by decide +kernel

theorem wrongChecker :
    (loadOne brokenRule "checker" "admit" 4 86 false).bind
      (fun p => execute p 5 0 (inputs 4 fun i => if i = 1 then -1 else 1)) = some 1 ∧
    decidePath 1 (-1) 1 1 = some 0 := by
  rw [exactVerdict]
  decide +kernel

#print axioms exactFast
#print axioms signedEq
#print axioms selected
#print axioms branchTargets
#print axioms swappedTargets
#print axioms wrongReturn
#print axioms wrongChecker
#print axioms ruleBytes
#print axioms targetBytes
#print axioms badEntry
#print axioms exactVerdict
#print axioms acceptedShape
#print axioms sound
#print axioms scalarSteps
#print axioms loaded
"""

THEOREMS = {"boxIndex", "readAfterPush", "readBoth", "compareInt", "handleRefinement", "corruptPayload",
            "exactFast", "signedEq", "selected", "branchTargets", "swappedTargets", "ruleBytes", "targetBytes", "badEntry", "exactVerdict", "acceptedShape",
            "sound", "scalarSteps", "loaded", "wrongReturn", "wrongChecker"}


def kernel(model, root, images, vm):
    # A clean LEAN_PATH. Only the five reviewed files, never cached objects from another build.
    sources = root / "BAIFAIProver"
    sources.mkdir()

    def lean(*args):
        run = subprocess.run(["lean", "+" + VERSION, "-j1", "-R", root, *args], cwd=root, text=True,
                             env=dict(os.environ, LEAN_PATH=str(root)), timeout=120,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        require(run.returncode == 0 and "sorry" not in run.stdout, (args, run.stdout[:2200]))
        return run.stdout

    names = ("SafeDiv", "ULEB", "Intervals", "Checker", "Decode")
    for name in names:
        f = sources / (name + ".lean")
        f.write_bytes((model / "formal/BAIFAIProver" / f.name).read_bytes())
        require(digest(f) == SOURCES[name], ("unexpected model", name))
        lean("-o", f.with_suffix(".olean"), f)

    # Only translate these audited integer operands. No source text goes into Lean.
    payload = {"$1": "x", -1: "(-1)"}
    text = KERNEL.replace("VM_WRITE", payload[vm["write"]]).replace("BROKEN_WRITE", payload[vm["bad_write"]])
    for prefix, name in [("VM_", "route"), ("BAD_", "swapped_route")]:
        for key, index in zip(["YES", "NO"], vm[name]):
            text = text.replace(prefix + key, str(index))
    for key, image in images.items():
        data = image.read_bytes()
        require(hashlib.sha256(data[48:]).digest() == data[16:48], "bad payload digest")
        text = text.replace(key, str(list(data)))
    program = root / "Loaded.lean"
    program.write_text(text)
    output = lean("-o", program.with_suffix(".olean"), program)
    claims = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                        output, re.M)
    require(len(claims) == len(THEOREMS) and set(dict(claims)) == THEOREMS, output)
    for name, deps in claims:
        require(set(deps.split(", ")) <= {"", "propext", "Classical.choice", "Quot.sound"}, (name, deps))
    return dict(version=VERSION, sources={k: SOURCES[k] for k in names},
                test_sha256=digest(program), axioms=dict(claims))


def project(body):
    # Require exactly the shape of 'path', including branch polarity, destinations and input slots.
    a, y, n = body["b"]
    i, k = a["i"][0][2:]
    yes, no = y["t"][1], n["t"][1]
    shape = {"b": [
        dict(p=[], i=[[0, "eq", i, k]], t=["br", "%0", [1], [2]]),
        dict(p=[], i=[], t=["ret", yes]),
        dict(p=[], i=[], t=["ret", no]),
    ]}
    require(json.dumps(body, sort_keys=True) == json.dumps(shape, sort_keys=True)
            and type(k) is int and LOW <= k <= HIGH, "not an equality branch")
    slots = {"$0": 0, "$1": 1}
    require(all(v in slots for v in (i, yes, no)), "not an input slot")
    return [slots[i], k, slots[yes], slots[no]]


def same(x, y):
    # JSON types are part of the evidence. In Python, True == 1 and False == 0.
    return json.dumps(x, sort_keys=True) == json.dumps(y, sort_keys=True)


def vm_projection(program, *, tco=False):
    # The image digest binds all of the code. Separately require the actual data
    # dependencies of the projected VM operations. No guessing unknown operands.
    fs = {f["bind"]: f["body"]["b"] for f in program["declarations"] if f["k"] == "fn"}

    def block(i, t, *p):
        return dict(i=i, t=t, p=list(p))

    def expect(fn, *blocks, start=None):
        actual = fs[fn] if start is None else fs[fn][start:start + len(blocks)]
        require(same(actual, blocks), ("unreviewed VM instruction", fn, start))

    expect("is_inline_i64", block([[0, "shl", "$0", 1], [1, "shr", "%0", 1], [2, "eq", "%1", "$0"]],
                                  ["ret", "%2"]))
    expect("inline_i64_h", block([[0, "shl", "$0", 1], [1, "bit_or", "%0", 1]], ["ret", "%1"]))
    write = fs["vm_mk_i64"][2]["i"][5][3]
    require(same(write, "$1") or same(write, -1), "unexpected boxed payload")
    expect("vm_mk_i64",
           block([[0, "call", "@is_inline_i64", "$1"]], ["br", "%0", [1], [2]]),
           block([[1, "call", "@inline_i64_h", "$1"], [2, "tup", "$0", "%1"]], ["jmp", [3, "%2"]]),
           block([[3, "proj", 2, "$2"], [4, "const_str", ""], [5, "const_bytes", ""],
                  [6, "list_of", "i64"], [7, "list_of", 30],
                  [8, "tup", 2, write, 0, "%3", "%4", "%5", "%6", "%7"],
                  [9, "call", "@vm_push_slot", "$0", "%8"]], ["jmp", [3, "%9"]]),
           block([[10, "copy", "^0"]], ["ret", "%10"], 100))
    expect("vm_push_slot",
           block([[0, "proj", 0, "$0"], [1, "list_len", "%0"], [2, "list_push", "%0", "$1"],
                  *[[j+2, "proj", j, "$0"] for j in range(1, 10)],
                  [12, "tup", *["%" + str(j) for j in range(2, 12)]],
                  [13, "shl", "%1", 1], [14, "tup", "%12", "%13"]], ["ret", "%14"]))
    for reader, default, typ in [("get_val_slot", "default_val_slot", 49), ("get_brt", "default_brt", 11)]:
        expect(reader,
               block([[0, "list_get", "$0", "$1"]], ["match", "%0", [[1], [2]]]),
               block([[1, "call", "@" + default]], ["jmp", [2, "%1"]], "unit"),
               block([[2, "copy", "^0"]], ["ret", "%2"], typ))
    expect("default_val_slot",
           block([[0, "const_str", ""], [1, "const_bytes", ""], [2, "list_of", "i64"], [3, "list_of", 30],
                  [4, "tup", 0, 0, 0, 0, "%0", "%1", "%2", "%3"]], ["ret", "%4"]))
    test = block([[0, "bit_and", "$1", 1], [1, "ne", "%0", 0]], ["br", "%1", [1], [2]])
    expect("val_i64", test, block([[2, "shr", "$1", 1]], ["jmp", [3, "%2"]]),
           block([[3, "ushr", "$1", 1], [4, "call", "@get_val_slot", "$0", "%3"], [5, "proj", 1, "%4"]],
                 ["jmp", [3, "%5"]]),
           block([[6, "copy", "^0"]], ["ret", "%6"], "i64"))
    expect("val_kind", test, block([], ["jmp", [3, 2]]),
           block([[2, "ushr", "$1", 1], [3, "call", "@get_val_slot", "$0", "%2"], [4, "proj", 0, "%3"]],
                 ["jmp", [3, "%4"]]),
           block([[5, "copy", "^0"]], ["ret", "%5"], "i64"))
    expect("bool_h",
           block([], ["br", "$0", [1], [2]]), block([], ["jmp", [3, 4]]), block([], ["jmp", [3, 2]]),
           block([[0, "copy", "^0"]], ["ret", "%0"], "i64"))
    expect("val_bool",
           block([[0, "eq", "$1", 4]], ["br", "%0", [1], [2]]), block([], ["jmp", [6, True]]),
           block([[1, "eq", "$1", 2]], ["br", "%1", [3], [4]]), block([], ["jmp", [5, False]]),
           block([[2, "ushr", "$1", 1], [3, "call", "@get_val_slot", "$0", "%2"],
                  [4, "proj", 1, "%3"], [5, "ne", "%4", 0]], ["jmp", [5, "%5"]]),
           block([[6, "copy", "^0"]], ["jmp", [6, "%6"]], "bool"),
           block([[7, "copy", "^0"]], ["ret", "%7"], "bool"))
    expect("vm_try_fast_inst",
           block([[86, "eq", "%0", 32], [87, "eq", "%0", 33], [88, "or", "%86", "%87"]],
                 ["br", "%88", [66], [67]]), start=23)
    expect("vm_try_fast_inst",
           block([[150, "call", "@get_opd", "%1", 1],
                  [151, "call", "@fast_read_opd", "$1", "$2", "$3", "$4", "%150"], [152, "eq", "%151", -4]],
                 ["br", "%152", [68], [69]]), start=66)
    expect("vm_try_fast_inst",
           block([[154, "bit_and", "%3", 1], [155, "ne", "%154", 0],
                  [156, "bit_and", "%151", 1], [157, "ne", "%156", 0],
                  [158, "and", "%155", "%157"]], ["br", "%158", [70], [71]]),
           block([[159, "eq", "%3", "%151"]], ["jmp", [72, "%159"]]),
           block([[160, "call", "@val_eq", "$0", "%3", "%151"]], ["jmp", [72, "%160"]]),
           block([[161, "copy", "^0"], [162, "eq", "%0", 32]], ["br", "%162", [73], [74]], "bool"),
           block([[163, "call", "@bool_h", "%161"]], ["jmp", [75, "%163"]]), start=69)
    for pc, destination, reg in [(75, 76, 166), (76, 100, 167), (100, 101, 207)]:
        expect("vm_try_fast_inst", block([[reg, "copy", "^0"]],
                                         ["jmp", [destination, "%" + str(reg)]], "i64"), start=pc)
    expect("vm_try_fast_inst", block([[208, "copy", "^0"]], ["ret", "%208"], "i64"), start=101)
    expect("val_eq", block([[0, "list_len", "$0"], [1, "call", "@walk_steps", "%0"],
                           [2, "call", "@val_cmp", "%1", "$0", "$1", "$2"], [3, "eq", "%2", 0]],
                          ["ret", "%3"]))
    expect("val_cmp", block([[14, "call", "@val_kind", "$1", "$2"], [15, "call", "@val_kind", "$1", "$3"],
                            [16, "ne", "%14", "%15"]], ["br", "%16", [8], [9]]), start=7)
    for pc, reg, tag, yes, no in [(9, 18, 0, 10, 11), (11, 19, 1, 12, 13), (13, 21, 2, 20, 21)]:
        expect("val_cmp", block([[reg, "eq", "%14", tag]], ["br", "%" + str(reg), [yes], [no]]), start=pc)
    expect("val_cmp", block([[26, "call", "@val_i64", "$1", "$2"], [27, "call", "@val_i64", "$1", "$3"],
                            [28, "call", "@i64_cmp_val", "%26", "%27"]], ["jmp", [51, "%28"]]), start=20)
    expect("i64_cmp_val",
           block([[0, "eq", "$0", "$1"]], ["br", "%0", [1], [2]]), block([], ["jmp", [6, 0]]),
           block([[1, "lt", "$0", "$1"]], ["br", "%1", [3], [4]]),
           block([], ["jmp", [5, -1]]), block([], ["jmp", [5, 1]]),
           block([[2, "copy", "^0"]], ["jmp", [6, "%2"]], "i64"),
           block([[3, "copy", "^0"]], ["ret", "%3"], "i64"))
    # The target writes register 0 into an empty vector. Argument operands
    # read the input vector, while the branch consumes the register vector.
    expect("regs_write",
           block([[0, "list_len", "$0"], [1, "eq", "$1", "%0"]], ["br", "%1", [1], [2]]),
           block([[2, "list_push", "$0", "$2"]], ["jmp", [6, "%2"]]), start=0)
    expect("regs_write", block([[8, "copy", "^0"]], ["ret", "%8"], 0), start=6)
    expect("get_i",
           block([[0, "list_get", "$0", "$1"]], ["match", "%0", [[1], [2]]]),
           block([], ["jmp", [2, 0]], "unit"),
           block([[1, "copy", "^0"]], ["ret", "%1"], "i64"))
    for pc, dst, field in [(7, 9, 1), (12, 16, 4)]:
        expect("reg_env_read", block([[dst, "proj", field, "$0"], [dst+1, "call", "@get_i", "%" + str(dst), "%1"]],
                                     ["jmp", [13, "%" + str(dst+1)]]), start=pc)
    expect("vm_read_opd",
           block([[4, "call", "@reg_env_read", "$1", "$2"], [5, "tup", "$0", "%4"]], ["jmp", [3, "%5"]]),
           block([[6, "copy", "^0"]], ["ret", "%6"], 100), start=2)
    if tco:
        # vm_eval_one_block has an extra start index. Inspect the resulting
        # environment, RET and BR directly in this edition, without renaming
        # registers to those of the 2.3.1 proof.
        expect("vm_eval_one_block",
               block([[15, "copy", "^0"], [16, "tup", "$6", "$7", "$8", "$11", "$12", "$9"],
                      [17, "proj", 4, "%10"], [18, "wsub", "$0", 1], [19, "list_len", "%17"],
                      [20, "call", "@vm_eval_insts_cfg", "%18", "%15", "$2", "$3", "$4", "%17",
                       "%19", "%16", "$14", "$15"]], ["match", "%20", [[6], [7]]], 97), start=5)
        expect("vm_eval_one_block",
               block([[22, "copy", "^0"], [23, "proj", 0, "%22"], [24, "proj", 1, "%22"],
                      [25, "proj", 2, "%10"]], ["match", "%25", [[8], [9]]], 204), start=7)
        expect("vm_eval_one_block",
               block([[141, "copy", "^0"], [142, "eq", "%130", 0]], ["br", "%142", [44], [45]], 97),
               block([[143, "call", "@vm_read_opd", "%141", "%23", "%131", "%9"], [144, "proj", 1, "%143"],
                      [145, "list_of", "i64"], [146, "proj", 4, "%23"], [147, "proj", 0, "%143"],
                      [148, "tup", True, "%144", "$9", "%145", "%146", "%127", "%147"],
                      [149, "inj", 1, 205, "%148"]], ["jmp", [67, "%149"]]), start=43)
        expect("vm_eval_one_block", block([[155, "eq", "%130", 2]], ["br", "%155", [51], [52]]), start=47)
        expect("vm_eval_one_block",
               block([[169, "call", "@vm_read_opd", "%141", "%23", "%131", "%9"],
                      [170, "proj", 0, "%169"], [171, "proj", 0, "%170"], [172, "proj", 1, "%169"],
                      [173, "call", "@val_bool", "%171", "%172"]], ["br", "%173", [53], [54]]), start=51)
        indexes = []
        for pc, dst in [(53, 175), (54, 176)]:
            index = fs["vm_eval_one_block"][pc]["i"][0][-1]
            require(type(index) is int and 0 <= index <= 1, "review branch index")
            expect("vm_eval_one_block", block([[dst, "call", "@get_brt", "%132", index]],
                                              ["jmp", [55, "%" + str(dst)]]), start=pc)
            indexes.append(index)
        return indexes, write

    expect("vm_eval_one_block",
           block([[139, "copy", "^0"], [140, "eq", "%128", 0]], ["br", "%140", [44], [45]], 97),
           block([[141, "call", "@vm_read_opd", "%139", "%21", "%129", "%9"], [142, "proj", 1, "%141"],
                  [143, "list_of", "i64"], [144, "proj", 4, "%21"], [145, "proj", 0, "%141"],
                  [146, "tup", True, "%142", "$9", "%143", "%144", "%125", "%145"],
                  [147, "inj", 1, 202, "%146"]], ["jmp", [67, "%147"]]), start=43)
    expect("vm_eval_one_block", block([[153, "eq", "%128", 2]], ["br", "%153", [51], [52]]), start=47)
    expect("vm_eval_one_block",
           block([[167, "call", "@vm_read_opd", "%139", "%21", "%129", "%9"],
                  [168, "proj", 0, "%167"], [169, "proj", 0, "%168"], [170, "proj", 1, "%167"],
                  [171, "call", "@val_bool", "%169", "%170"]], ["br", "%171", [53], [54]]), start=51)
    indexes = []
    for pc, dst in [(53, 173), (54, 174)]:
        index = fs["vm_eval_one_block"][pc]["i"][0][-1]
        require(type(index) is int and 0 <= index <= 1, "review branch index")
        expect("vm_eval_one_block", block([[dst, "call", "@get_brt", "%130", index]],
                                          ["jmp", [55, "%" + str(dst)]]), start=pc)
        indexes.append(index)
    return indexes, write


def projection_controls(program, *, tco=False):
    # Independent of the image pins. Corrupt only the inspection evidence.
    fs = {f["bind"]: f["body"]["b"] for f in program["declarations"] if f["k"] == "fn"}
    for row, index, change in [(fs["val_bool"][1]["t"][1], 1, 1),  # true replaced by numeric 1
                               (fs["val_i64"][2]["i"][2], 2, 0),  # kind instead of payload
                               (fs["vm_try_fast_inst"][69]["t"], 2, [71]),  # skip immediate equality
                               (fs["reg_env_read"][7]["i"][0], 2, 4)]:  # wrong operand vector
        saved = row[index]
        try:
            row[index] = change
            vm_projection(program, tco=tco)
        except AssertionError:
            pass
        else:
            raise AssertionError(("accepted a corrupt VM projection", row))
        finally:
            row[index] = saved


def exercise_vm(cli, guest, command, root, sentinel, checker, *, vm_232=None):
    tco = vm_232 is not None
    source = vm_232 if tco else HERE / "toolchain/vm_host.bfc"
    vm = root / "vm_host.bfc"
    vm.write_bytes(source.read_bytes())
    profile = tail_profile(digest(source)) if tco else None
    pin = profile["source"] if tco else "63be7d2f91d265fc827b10b2241c752998c31d07fd9e61f5aeb650fab834a532"
    require(digest(vm) == pin,
            "review this interpreter revision")

    def compile_vm(out):
        info = command("self-build", vm, out, "--compiler", guest, "--cross-check")
        require(info["success"] is True and info["cross_checked"] is True and info["sha256"] == digest(out)
                and info["compiler_sha256"] == digest(guest) and info["source_sha256"] == digest(vm), info)
        inspected = command("inspect", out, "--source")
        indexes, payload = vm_projection(inspected, tco=tco)
        if out == original:
            projection_controls(inspected, tco=tco)
        return indexes, payload, info["program_id"]

    original, swapped = root / "vm.bf", root / "swapped.bf"
    route, write, pid = compile_vm(original)
    reviewed = profile["original"] if tco else "1a554d1fbf21597400e73e2459cf5cbab8dc7e05921b3c4d552399651d1b70db"
    require(digest(original) == reviewed,
            "unreviewed VM module")

    def run(*argv, data=""):
        return subprocess.run([cli, *argv], cwd=root, env=dict(os.environ, BAIFAI_COMPILER=str(guest)),
                              text=True, input=data, check=True, timeout=90, capture_output=True).stdout

    part = run("part", vm, "vm_eval_one_block").split("\n;;", 1)[0] + "\n"
    old, new = "(@get_brt tts 0) (@get_brt tts 1)", "(@get_brt tts 1) (@get_brt tts 0)"
    require(part.startswith(";; part ") and part.count(old) == 1, "review the branch mutant")
    run("put", vm, data=part.replace(old, new))
    changed, same_write, bad_pid = compile_vm(swapped)
    require(pid != bad_pid and route == [0, 1] and changed == [1, 0]
            and same_write == write == "$1", "wrong VM control")

    # A separate single fault. Keep the target, postcondition and branch indexes fixed.
    corrupt = root / "boxed.bf"
    vm.write_bytes(source.read_bytes())
    part = run("part", vm, "vm_mk_i64").split("\n;;", 1)[0] + "\n"
    old = "(tup 2 $1 0"
    require(part.startswith(";; part ") and part.count(old) == 1, "review the payload mutant")
    run("put", vm, data=part.replace(old, "(tup 2 -1 0"))
    same_route, bad_write, corrupt_pid = compile_vm(corrupt)
    require(corrupt_pid not in {pid, bad_pid} and same_route == route
            and same(bad_write, -1), "wrong payload control")
    if tco:
        require(digest(swapped) == profile["swapped"] and digest(source) == pin, "changed tail VM")
    broken = profile["boxed"] if tco else "20ba8837269b18ef14efdaf656eb14124c429a9e76c0c105a7e35ba1afa81b94"
    require(digest(corrupt) == broken,
            "unreviewed VM payload mutant")

    def request(image, name, xs, fuel=2000000):
        # eval_export's final arguments are allow_io, trust_verified_contracts, steps and depth.
        return dict(alias="eval_export", args=[dict(bytes=image.read_bytes().hex()), dict(str=name),
                    dict(str=json.dumps(xs)), dict(bool=False), dict(bool=False), dict(i64=fuel), dict(i64=1000)])

    def replay(image, expected, batch):
        req = [dict(id=0, method="load", params=dict(path=str(image)))]
        req += [dict(id=i, method="call_export", params=r) for i, r in enumerate(batch, 1)]
        replies = [json.loads(s) for s in run("serve", data="".join(json.dumps(q)+"\n" for q in req)).splitlines()]
        require(same([r["id"] for r in replies], list(range(len(req))))
                and all(r["ok"] is True and not r.get("omitted") and not r["result"].get("omitted") for r in replies)
                and replies[0]["result"]["program_id"] == expected
                and replies[0]["result"]["total_proven"] is False, "wrong VM image or replay")
        return [r["result"]["value"] for r in replies[1:]]

    pairs = [(-1, 10), (LOW, HIGH), (HIGH, LOW), (0, -1), (-1, LOW), (-1, HIGH)]
    trials = [request(sentinel, "choose", xs) for xs in pairs]
    probes = [request(checker, "admit", [0, -1, 1, 0]), request(sentinel, "choose", [-1, 10], 2),
              request(sentinel, "absent", [-1, 10])]
    boxed = [request(sentinel, "choose", [x, 10]) for x in (LOW, HIGH)]
    rows = replay(original, pid, trials + boxed + probes)
    correct = [dict(tag=1, val=dict(tuple=[str(f if x == -1 else x), "", 3, 6])) for x, f in pairs]
    expected_boxed = [dict(tag=1, val=dict(tuple=[str(x), "", 3, 6])) for x in (LOW, HIGH)]
    require(same(rows[:-3], correct + expected_boxed)
            and same(rows[-3], dict(tag=1, val=dict(tuple=["1", "", 9, 12]))), rows)
    for row, code in zip(rows[-2:], ["E_RESOURCE", "E_QUERY_TARGET"]):
        require(same(row["tag"], 0) and json.loads(row["val"])["code"] == code, row)
    # A wrong VM can misexecute the postcondition the very same way as the body.
    wrong = replay(swapped, bad_pid, trials)
    require(same(wrong, [dict(tag=1, val=dict(tuple=[str(x if x == -1 else f), "", 3, 6])) for x, f in pairs])
            and all(not same(a, b) for a, b in zip(correct, wrong)), wrong)
    lost = replay(corrupt, corrupt_pid, boxed)
    require(same(lost, [dict(tag=1, val=dict(tuple=["10", "", 3, 6]))] * len(boxed)), lost)
    return dict(route=route, swapped_route=changed, original_sha256=digest(original),
                write=write, bad_write=bad_write, corrupt_sha256=digest(corrupt), corrupt_results=len(lost),
                swapped_sha256=digest(swapped), vm_calls=len(rows), changed_results=len(wrong))


def exercise(cli, guest, model, root, *, vm_232=None):
    harness = digest(Path(__file__))
    ids = digest(cli), digest(guest)

    def command(*args, refuse=False):
        p = subprocess.run([cli, *args, "--full", "--json"], cwd=root,
                           env=dict(os.environ, BAIFAI_COMPILER=str(guest)),
                           timeout=60, capture_output=True, text=True)
        require(p.returncode == int(refuse), (args, p.stdout[:600], p.stderr[:600]))
        info = json.loads(p.stdout)
        require(not info.get("omitted") and "overruled_proof" not in info
                and all("overruled_proof" not in diag.get("details", {}) for diag in info.get("diagnostics", [])),
                "omitted or overruled evidence")
        return info

    def build(module):
        alias, src, out = PIN[module]
        f = SOURCE / (module + ".bfc")
        image = root / (module + ".bf")
        require(digest(f) == src, ("source changed", module))
        report = command("build-total", f, image)
        require(report["success"] is True and report["total_proven"] is True
                and report["guest"]["cross_checked"] is True and report["proof_scope"] == scope(image, guest)
                and report["guest"]["compiler_sha256"] == digest(guest) and not report["guest"].get("omitted")
                and not report["holes"] and not report["diagnostics"] and digest(image) == out,
                ("unreviewed build", report))
        program = command("inspect", image)
        fn, = program["declarations"]
        evidence, = report["verification"]
        require(fn["k"] == "fn" and fn["bind"] == alias == evidence["alias"] and fn["post"]
                and "pre" not in fn and not fn["eff"] and fn["out"] == "i64"
                and fn["in"] == ["i64"] * (2 if module == "sentinel" else 4)
                and program["aliases"] == {alias: "#" + fn["node_id"]}
                and fn["node_id"] == evidence["node_id"] and evidence["certificate"]["status"] == "proven"
                and fn["cert"]["status"] == "claimed" and not program["partial"]
                and program["program_id"] == report["program_id"] == report["guest"]["program_id"],
                "wrong interface, alias, certificate or program id")
        return image, program["program_id"], fn["body"]

    def negative(module, old, new, args):
        source = (SOURCE / (module + ".bfc")).read_text()
        require(source.count(old) == 1, "mutant did not match")
        f = root / ("wrong-" + module + ".bfc")
        f.write_text(source.replace(old, new))
        image = f.with_suffix(".bf")
        reply = command("build-total", f, image, refuse=True)
        diag, = reply["diagnostics"]
        alias = PIN[module][0]
        require(not image.exists() and reply["success"] is False and "proof_scope" not in reply
                and not reply.get("total_proven") and diag["alias"] == alias and diag["coord"]["region"] == "post"
                and diag["details"]["verification"] == "refuted" and diag["severity"] == "error"
                and same(diag["details"]["counterexample"], diag["witness"]["entry_args"])
                and diag["code"] == "E_COUNTEREXAMPLE" and diag["details"]["underlying_code"] == "E_POSTCONDITION",
                reply)
        raw = command("self-build", f, image, "--compiler", guest, "--cross-check")
        require(raw["success"] is True and raw["cross_checked"] is True and raw["sha256"] == digest(image)
                and raw["compiler_sha256"] == digest(guest) and raw["source_sha256"] == digest(f), raw)
        info = command("inspect", image)
        node, = info["declarations"]
        frame, = diag["witness"]["call_stack"]
        require(raw["program_id"] == info["program_id"] and info["aliases"] == {alias: "#" + node["node_id"]}
                and node["node_id"] == diag["node_id"] == frame["node_id"] and frame["alias"] == node["bind"] == alias
                and same(frame["args"], diag["witness"]["entry_args"]), "unrelated counterexample")
        cases = [(alias, xs, "E_POSTCONDITION") for xs in [args, diag["details"]["counterexample"]]]
        calls(cli, image, cases, raw["program_id"])
        return image

    sentinel, target_id, body = build("sentinel")
    checker, rule_id, _ = build("checker")
    bad_rule = negative("checker", "(br %0 (b1) (b5))", "(br %0 (b1) (b4))", [1, -1, 1, 1])
    bad_target = negative("sentinel", "(b1 () (ret $1))", "(b1 () (ret $0))", [-1, 1])
    good = project(body)
    bad = project(command("inspect", bad_target)["declarations"][0]["body"])
    require(good == [0, -1, 1, 0] and bad == [0, -1, 0, 0], "unexpected path operands")
    inputs = (LOW, LOW + 1, -2, -1, 0, 1, 2, HIGH - 1, HIGH)
    rules = [("admit", good, 1), ("admit", bad, 0)]
    for i, v in enumerate(good):
        rules.extend(("admit", good[:i] + [x] + good[i+1:], 0) for x in inputs if x != v)
    calls(cli, checker, rules, rule_id, certified=True)
    examples = [("choose", [x, f], f if x == -1 else x) for x in inputs for f in inputs]
    calls(cli, sentinel, examples, target_id, certified=True)
    images = dict(TARGET_BYTES=sentinel, RULE_BYTES=checker, BROKEN_RULE=bad_rule, BROKEN_TARGET=bad_target)
    hashes = {k: digest(f) for k, f in images.items()}
    vm = exercise_vm(cli, guest, command, root, sentinel, checker, vm_232=vm_232)
    if vm_232 is not None:
        profile = tail_profile(digest(vm_232))
        require(vm["original_sha256"] == profile["original"], "mixed VM profile")
        vm.update(profile="2.3.2-call-free" if profile is VM_232 else "node-call-free",
                  source_sha256=profile["source"], tail_calls="unproven")
    proof = kernel(model, root, images, vm)
    require(hashes == {k: digest(f) for k, f in images.items()} and ids == (digest(cli), digest(guest))
            and harness == digest(Path(__file__))
            and all(digest(SOURCE / (m + ".bfc")) == src for m, (_, src, _) in PIN.items()),
            "changed input during replay")
    return dict(cli_sha256=ids[0], compiler_sha256=ids[1], harness_sha256=harness,
                images_sha256=hashes, target_program=target_id, checker_program=rule_id,
                target_vm_calls=len(examples), checker_vm_calls=len(rules), failed_postcondition_calls=4,
                kernel=proof, vm=vm, proven="single_equality_branch_integer_handle_model",
                vm_refinement="unproven", native_refinement="unproven")


if __name__ == "__main__":
    use_tail = len(sys.argv) == 5 and sys.argv[4] == "--vm-2.3.2"
    require(use_tail or len(sys.argv) == 4, "expected CLI COMPILER MODEL [--vm-2.3.2]")
    profile = HERE / "toolchain/vm_host.bfc" if use_tail else None
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(exercise(*(Path(x).resolve() for x in sys.argv[1:4]), Path(tmp).resolve(),
                                  vm_232=profile), sort_keys=True))
