import Loaded

/- Kernel regression for the two verification/loaded images.
   The test harness checks content and payload digests, pins the VM and
   inspects the entry block. This parser covers the single-node ASCII / i64
   profile with one-byte counts, one-byte signed operands in the contract,
   and a conjunction feeding a diamond with an equality at the join.
   Serialized claims never authorize execution or contract elision. -/

open BAIFAIProver.Safety
namespace Loader

set_option maxRecDepth 16384
set_option maxHeartbeats 4000000

structure Post where
  tests : List (Nat × Int)
  yes : Arg
  no : Arg
  deriving DecidableEq

structure Frame where
  code : Program
  post : Post
  pc : Nat
  deriving DecidableEq

abbrev Scan := StateT Bytes Option

private def takeN (n : Nat) : Scan Bytes := do
  let b ← get
  let xs := b.take n
  guard (xs.length = n)
  set (b.drop n)
  return xs

private def expect (xs : Bytes) : Scan Unit := do
  guard ((← takeN xs.length) = xs)

private def small : Scan Nat := do
  let x :: xs ← get | failure
  guard (x < 128)
  set xs
  return x

private def literal : Scan Int := do
  let x ← small
  return if x < 64 then (x : Int) else (x : Int) - 128

private def operand (arity : Nat) : Scan Arg := do
  match ← small with
  | 3 => return .lit (← literal)
  | 4 =>
    let i ← small
    guard (i < arity)
    return .slot i
  | _ => failure

-- Each comparison is EQ $i k. After the first, AND the preceding
-- accumulator with the new comparison. Validate every SSA dependency.
private def comparison (arity j : Nat) : Scan (Nat × Int) := do
  let dst := 2 * j - 1
  expect [dst,32,4]
  let i ← small
  guard (i < arity)
  expect [3]
  let k ← literal
  if j > 0 then expect [dst+1,39,7,dst-1,7,dst]
  return (i,k)

private def arm (arity : Nat) : Scan Arg := do
  expect [0,0,0,1,3,1] -- empty block, jump to b3 with one argument
  operand arity

private def postcondition (arity : Nat) : Scan Post := do
  expect [1,4,0,0] -- present, four blocks, no input or measure on b0
  let n ← small
  guard (n % 2 = 1 ∧ n + 1 < 128)
  let tests ← (List.range (n / 2 + 1)).mapM (comparison arity)
  expect [2,7,n-1,1,0,2,0] -- br %last b1 b2
  let yes ← arm arity
  let no ← arm arity
  expect [1,0,0,2,n,3,6,0,n+1,32,5,7,n,0,7,n+1]
  -- b3 (i64) copies ^0, compares $ret against that copy and returns the equality.
  return ⟨tests, yes, no⟩

private def function (count : Nat) : Scan (Program × Post) := do
  expect [0]
  let arity ← small
  guard (arity = count)
  -- Input and result type indexes, effects, recursive group, rank and pre.
  let signature := [0,arity] ++ List.replicate (arity + 5) 0
  expect (signature.drop 2)
  let post ← postcondition arity
  -- The independent body decoder expects no post. Give it the residual
  -- suffix only after consuming the entire post, including its return.
  let some (n, code) := decode 0 (signature ++ [0] ++ (← get)) | failure
  guard (n = arity)
  return (code,post)

private def container (name aliasName : String) (count : Nat) (certified : Bool) :
    Scan (Program × Post) := do
  let size := (← get).length
  guard (48 ≤ size ∧ size < 65536)
  expect [66,65,73,70,65,73,0,2,if certified then 6 else 0,0,0,0,
          (size-48) % 256,(size-48) / 256,0,0]
  let _ ← takeN 32 -- payload digest checked independently by the harness
  expect [2,0,0,0]
  guard ((← takeN (← small)) = ascii name)
  expect [1,2,1] -- only type is i64, one string
  let label ← takeN (← small)
  expect [0,1] -- no blobs, one node
  let id ← takeN 32
  let len ← takeN 4
  let [lo,hi,0,0] := len | failure
  let node ← takeN (lo + 256 * hi)
  expect ([1,0] ++ id) -- sole alias resolves string zero to this node
  if certified then
    expect ([1] ++ id)
    let claim ← takeN (← small)
    guard (claim = ascii "{\"status\":\"proven\",\"tier\":1,\"solver\":\"native-dbm-zone\"}")
  guard ((← get).isEmpty ∧ label = ascii aliasName)
  let some (value, _) := (function count).run node | failure
  return value

-- Supplied by the checked vm_eval_region_loop entry jump.
def startPC : Nat := VM_START_PC

def entry (b : Bytes) (name aliasName : String) (count : Nat) (certified := true) :
    Option Frame := do
  let ((code,post),_) ← (container name aliasName count certified).run b
  return ⟨code,post,startPC⟩

def choosePost : Post := ⟨[(0,-1)], .slot 1, .slot 0⟩
def admitPost : Post := ⟨[(0,0),(1,-1),(2,1),(3,0)], .lit 1, .lit 0⟩

theorem targetEntry : entry target "sentinel" "choose" 2 =
    some ⟨path 0 (-1) 1 0, choosePost, 0⟩ := by decide +kernel
theorem ruleEntry : entry rule "checker" "admit" 4 =
    some ⟨kernelCode, admitPost, 0⟩ := by decide +kernel

def validate (p : Post) (env : Store Int) (r : Int) : Option Bool := do
  let bits ← p.tests.mapM fun (i,k) => do return ((← env i) == k)
  let expected ← BAIFAIProver.Safety.read env (if bits.all id then p.yes else p.no)
  return r == expected

def descriptor (i k y n : Int) :=
  inputs 4 (fun j => match j with | 0 => i | 1 => k | 2 => y | _ => n)

def verdict (i k y n : Int) : Int :=
  if i = 0 ∧ k = -1 ∧ y = 1 ∧ n = 0 then 1 else 0

theorem chooseSpec (x f r : Int) :
    validate choosePost (args x f) r = some (r == required x f) := by
  by_cases h : x = -1 <;>
    simp [validate, choosePost, args, inputs, required, BAIFAIProver.Safety.read, h]

theorem admitSpec (i k y n r : Int) :
    validate admitPost (descriptor i k y n) r = some (r == verdict i k y n) := by
  simp [validate, admitPost, descriptor, inputs, verdict]
  split <;> split <;> first | rfl | omega

-- The budget here counts reduced model instructions, not guest VM ticks.
def checked (frame : Option Frame) (fuel : Nat) (env : Store Int) : Option Int := do
  let f ← frame
  let r ← execute f.code fuel f.pc env
  guard (← validate f.post env r)
  return r

theorem runTarget (x f : Int) :
    checked (entry target "sentinel" "choose" 2) 2 (args x f) = some (required x f) := by
  have run := loaded x f
  rw [targetBytes] at run
  change execute (path 0 (-1) 1 0) 2 0 (args x f) = _ at run
  rw [targetEntry]
  simp [checked,guard,run,chooseSpec]

theorem runRule (i k y n : Int) :
    checked (entry rule "checker" "admit" 4) 5 (descriptor i k y n)
      = some (verdict i k y n) := by
  have run := exactVerdict i k y n
  unfold decidePath at run
  rw [ruleBytes] at run
  change execute kernelCode 5 0 (descriptor i k y n) = some (verdict i k y n) at run
  rw [ruleEntry]
  simp [checked,guard,run,admitSpec]

theorem handleResult (a : Arena) (x f : Word) (cap : a.length + 1 < 2^62) :
    execHandles makeInt a x f =
      checked (entry target "sentinel" "choose" 2) 2 (args x.toInt f.toInt) := by
  rw [handleRefinement a x f cap,loaded,runTarget]

theorem checkerSound (i k y n : Int)
    (h : checked (entry rule "checker" "admit" 4) 5 (descriptor i k y n) = some 1)
    (x f : Int) : execute (path i.toNat k y.toNat n.toNat) 2 0 (args x f)
      = some (required x f) := by
  rw [runRule] at h
  apply sound
  exact ⟨i.toNat,k,y.toNat,n.toNat,rfl,by
    rw [exactVerdict]
    unfold verdict at h
    split at h
    · obtain ⟨rfl,rfl,rfl,rfl⟩ := ‹i = 0 ∧ k = -1 ∧ y = 1 ∧ n = 0›
      decide
    · contradiction⟩

-- Reject malformed inputs at the parser even when tested in isolation
-- from the digest checks. No mutant is a new approved image.
theorem malformed :
    entry target "sentinel" "admit" 2 = none ∧
    entry rule "checker" "admit" 3 = none ∧
    entry (target.set 200 1) "sentinel" "choose" 2 = none ∧
    entry (target.set 201 0) "sentinel" "choose" 2 = none ∧
    entry (target.set 105 89) "sentinel" "choose" 2 = none ∧
    entry (target.set 162 4) "sentinel" "choose" 2 = none ∧
    entry (rule.set 162 3) "checker" "admit" 4 = none ∧
    entry (target.set 181 1) "sentinel" "choose" 2 = none ∧
    entry (target.set 234 0) "sentinel" "choose" 2 = none ∧
    entry (target.set 270 0) "sentinel" "choose" 2 = none := by decide +kernel

-- Rebuilt with only the required true arm changed. Both images are
-- uncertified. The prior test parser skips both changes.
def changedTarget : Bytes := VM_CHANGED_TARGET
def changedRule : Bytes := VM_CHANGED_RULE

theorem changedContracts :
    loadOne changedTarget "sentinel" "choose" 2 50 false = some (path 0 (-1) 1 0) ∧
    entry changedTarget "sentinel" "choose" 2 false =
      some ⟨path 0 (-1) 1 0, {choosePost with yes := .slot 0}, 0⟩ ∧
    checked (entry changedTarget "sentinel" "choose" 2 false) 2 (args (-1) 10) = none ∧
    loadOne changedRule "checker" "admit" 4 86 false = some kernelCode ∧
    entry changedRule "checker" "admit" 4 false =
      some ⟨kernelCode, {admitPost with yes := .lit 0}, 0⟩ ∧
    checked (entry changedRule "checker" "admit" 4 false) 5 (descriptor 0 (-1) 1 0) = none :=
  by decide +kernel

-- The original strict build rejected both. Check the uncertified
-- images and the same witness calls under the decoded contracts.
theorem wrongBodies :
    entry brokenTarget "sentinel" "choose" 2 false =
      some ⟨path 0 (-1) 0 0, choosePost, 0⟩ ∧
    checked (entry brokenTarget "sentinel" "choose" 2 false) 2 (args (-1) 1) = none ∧
    entry brokenRule "checker" "admit" 4 false =
      some ⟨kernelCode.set 0 (.branch .eq 0 0 1 4), admitPost, 0⟩ ∧
    checked (entry brokenRule "checker" "admit" 4 false) 5 (descriptor 1 (-1) 1 1) = none :=
  by decide +kernel

end Loader
