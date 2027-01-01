import VMLoader
import VMTransition

/- Compose only the two inspected entries. In particular, the transition
   projection starts at block zero, so a different start PC cannot use it.
   The result check uses the parsed predicate in the integer model. It does
   not run the VM's contract interpreter or account for its extra ticks. -/

open BAIFAIProver.Safety (Program Store)
open Loader

namespace Chain
set_option maxRecDepth 16384
set_option maxHeartbeats 4000000

def invoke (frame : Option Frame) (run : Program → Option Int) (env : Store Int) :
    Option Int := do
  let f ← frame
  guard (f.pc = 0)
  let v ← run f.code
  guard (← validate f.post env v)
  return v

def choose (a : Arena) (x f : Word) :=
  invoke (entry target "sentinel" "choose" 2) (fun p => Transition.result p a x f)
    (args x.toInt f.toInt)

def check (w x y z : Word) :=
  invoke (entry rule "checker" "admit" 4) (fun p => Transition.check p w x y z)
    (descriptor w.toInt x.toInt y.toInt z.toInt)

theorem loadedTarget (a : Arena) (x f : Word) (cap : a.length + 1 < 2^62) :
    choose a x f = some (required x.toInt f.toInt) ∧
    choose a x f = checked (entry target "sentinel" "choose" 2) 2 (args x.toInt f.toInt) := by
  rw [runTarget]
  unfold choose
  rw [targetEntry]
  simp [invoke, guard, Transition.choose a x f cap, chooseSpec]

theorem loadedChecker (w x y z : Word) :
    check w x y z = some (verdict w.toInt x.toInt y.toInt z.toInt) ∧
    check w x y z = checked (entry rule "checker" "admit" 4) 5
      (descriptor w.toInt x.toInt y.toInt z.toInt) ∧
    check 0 (-1) 1 0 = some 1 := by
  suffices all : ∀ i k a b, check i k a b =
      some (verdict i.toInt k.toInt a.toInt b.toInt) by
    rw [runRule]
    refine ⟨all w x y z,all w x y z,?_⟩
    rw [all]
    decide +kernel
  intro w x y z
  unfold check
  rw [ruleEntry]
  have eq : Transition.check kernelCode w x y z =
      some (verdict w.toInt x.toInt y.toInt z.toInt) := by
    rw [Transition.admit,exactVerdict]
    rfl
  simp [invoke,guard,eq,admitSpec]

-- An accepted descriptor actually describes the image selected for
-- execution. The antecedent is inhabited, as shown by loadedChecker.
theorem loadedAdmission (w x y z : Word) (a : Arena) (u f : Word)
    (cap : a.length + 1 < 2^62) (ok : check w x y z = some 1) :
    (entry target "sentinel" "choose" 2).map Frame.code =
        some (path w.toInt.toNat x.toInt y.toInt.toNat z.toInt.toNat) ∧
    choose a u f = some (required u.toInt f.toInt) := by
  refine ⟨?_,(loadedTarget a u f cap).1⟩
  rw [(loadedChecker w x y z).1] at ok
  unfold verdict at ok
  split at ok
  · rename_i h
    rw [targetEntry,h.1,h.2.1,h.2.2.1,h.2.2.2]
    rfl
  · contradiction

theorem depleted (a : Arena) (x f : Word) (cap : a.length + 1 < 2^62) :
    (entry target "sentinel" "choose" 2).bind
      (fun frame => if frame.pc = 0 then Transition.invoke frame.code a x f 2 else none)
      = Transition.exhausted 3 := by
  rw [targetEntry]
  exact Transition.depleted a x f cap

end Chain

#print axioms Chain.loadedTarget
#print axioms Chain.loadedChecker
#print axioms Chain.loadedAdmission
#print axioms Chain.depleted
