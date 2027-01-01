import VMLoaderChain
import VMPost

/- One execution in the projected semantics. The result is measured after
   resolving its handle. Both postconditions now run the inspected contract
   graph, including the counter and the check of the returned subject. -/
namespace Execution
open BAIFAIProver.Safety (Program Store)
open Loader
set_option maxHeartbeats 4000000
set_option maxRecDepth 16384

open Transition

-- Require the exact projected body state accepted at the post continuation.
-- Only the subject handle gets a new symbolic name. Preserve elapsed steps.
def capture : Option V → Option (V × Int)
  | some (.inj 1 (.fields [v, .fields [.arena, .other, .other, .i t, .i 0,
                .i 0, .other, .other, .other, .other]])) => some (v, t)
  | _ => none

theorem captured (v : V) (t : Int) :
    capture (done v t) = some (v,t) ∧ state t = VMPost.st t 0 ∧
    capture (exhausted t) = none := by exact ⟨rfl,rfl,rfl⟩

def targetExit (a : Arena) (x f : Word) (p : Program) : Option (Int × Int) := do
  let (.handle slot, t) ← capture (Transition.invoke p a x f 3) | none
  let (u, h) := makeInt a x
  let (v, g) := makeInt u f
  let output ← [h,g][slot]?
  return ((asInt v output).toInt, t)

theorem targetState (a : Arena) (x f : Word) (cap : a.length + 1 < 2^62) :
    targetExit a x f (path 0 (-1) 1 0) = some (required x.toInt f.toInt, 3) := by
  have r := readBoth a x f cap
  have k := compareInt a x f cap
  dsimp only at r k
  unfold targetExit Transition.invoke
  simp only [guard, ite_eq_left r.2.2.1]
  by_cases equal : x.toInt = -1 <;>
    simp [k,Transition.branch,required,equal,(captured _ _).1,r.1,r.2.2.2]

def checkerExit (a : Arena) (w x y z : Word) (p : Program) : Option (Int × Int) := do
  let tests ← prepare makeInt a [(w,0),(x,-1),(y,1),(z,0)]
  let (.i h,t) ← capture (body p tests 4 9) | none
  if h = 3 then some ((1 : Int),t) else if h = 1 then some ((0 : Int),t) else none

theorem checkerState (a : Arena) (w x y z : Word) (cap : a.length + 3 < 2^62) :
    checkerExit a w x y z kernelCode =
      some (verdict w.toInt x.toInt y.toInt z.toInt, VMPost.checkerSteps w.toInt x.toInt y.toInt) := by
  have small : ∀ q ∈ ([(w,0),(x,-1),(y,1),(z,0)] : Pairs), inlineable q.2 = true := by
    intro q h
    simp at h
    rcases h with rfl | rfl | rfl | rfl <;> dsimp only <;> decide +kernel
  have ok := prepareExact a _ (by simp; omega) small
  unfold checkerExit
  rw [ok]
  change (do
    let (.i h,t) ← capture (body kernelCode [(0,inlineable w,w.toInt == 0),
        (-1,inlineable x,x.toInt == -1),(1,inlineable y,y.toInt == 1),
        (0,inlineable z,z.toInt == 0)] 4 9) | none
    if h = 3 then some ((1 : Int),t) else if h = 1 then some ((0 : Int),t) else none) = _
  rw [← pointValid w 0 (by decide), ← pointValid x (-1) (by decide),
      ← pointValid y 1 (by decide), ← pointValid z 0 (by decide), routes, (captured _ _).1]
  by_cases h : w.toInt = 0 <;> by_cases j : x.toInt = -1 <;>
    by_cases k : y.toInt = 1 <;> by_cases l : z.toInt = 0 <;>
    simp [verdict,VMPost.checkerSteps,h,j,k,l]

def execute (start : Option Frame) (run : Program → Option (Int × Int))
    (arity : Nat) (env : Store Int) : Option Int := do
  let frame ← start
  guard (frame.pc = 0)
  let (value,steps) ← run frame.code
  guard (← VMPost.verify frame.post arity steps env value)
  return value

def runTarget (a : Arena) (x f : Word) :=
  execute (entry target "sentinel" "choose" 2)
    (targetExit a x f) 2 (args x.toInt f.toInt)

def runChecker (a : Arena) (w x y z : Word) :=
  execute (entry rule "checker" "admit" 4)
    (checkerExit a w x y z) 4 (descriptor w.toInt x.toInt y.toInt z.toInt)

theorem targetResult (a : Arena) (x f : Word) (space : a.length + 1 < 2^62) :
    runTarget a x f = some (required x.toInt f.toInt) := by
  unfold runTarget
  rw [targetEntry]
  simp [execute, guard, targetState a x f space, VMPost.choose, chooseSpec]

theorem checkerResult (a : Arena) (w x y z : Word) (space : a.length + 3 < 2^62) :
    runChecker a w x y z = some (verdict w.toInt x.toInt y.toInt z.toInt) := by
  unfold runChecker
  rw [ruleEntry]
  simp [execute, guard, checkerState a w x y z space, VMPost.admit, admitSpec]

theorem exactAdmission (a : Arena) (w x y z : Word) (space : a.length + 3 < 2^62) :
    runChecker a w x y z = some 1 ↔
      w.toInt = 0 ∧ x.toInt = -1 ∧ y.toInt = 1 ∧ z.toInt = 0 := by
  rw [checkerResult a w x y z space]
  unfold verdict
  split <;> simp_all

theorem admittedExecution (a b : Arena) (w x y z u f : Word)
    (checkerSpace : a.length + 3 < 2^62) (targetSpace : b.length + 1 < 2^62)
    (accepted : runChecker a w x y z = some 1) :
    (entry target "sentinel" "choose" 2).map Frame.code =
        some (path w.toInt.toNat x.toInt y.toInt.toNat z.toInt.toNat) ∧
    runTarget b u f = some (required u.toInt f.toInt) := by
  obtain ⟨h₁,h₂,h₃,h₄⟩ := (exactAdmission a w x y z checkerSpace).mp accepted
  refine ⟨?_, targetResult b u f targetSpace⟩
  rw [targetEntry, h₁, h₂, h₃, h₄]
  rfl

-- The acceptance premise is inhabited. Test the previously exhibited false
-- admission even after the postcondition graph is included.
theorem controls :
    runChecker [] 0 (-1) 1 0 = some 1 ∧
    runChecker [] 0 (-9223372036854775808) 1 0 = some 0 := by
  have space : ([] : Arena).length + 3 < 2^62 := by decide
  rw [checkerResult [] 0 (-1) 1 0 space, checkerResult [] 0 (-9223372036854775808) 1 0 space]
  decide +kernel

end Execution
#print axioms Execution.captured
#print axioms Execution.targetState
#print axioms Execution.checkerState
#print axioms Execution.targetResult
#print axioms Execution.checkerResult
#print axioms Execution.exactAdmission
#print axioms Execution.admittedExecution
#print axioms Execution.controls
