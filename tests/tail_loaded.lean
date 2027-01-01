/- Finite reference executions of the two checked SSA shapes in tail_loaded.py.
   For clocked and noisy, values lie in [-33,33] and counters in [0,36].
   The separate relay only forwards its signed payload. This is a
   reference calculation compared to the guest, not an evaluator for all SSA. -/
namespace LoadedEffects

inductive Action
  | call (args : List Int)
  | variant
  | compare
  | branch
  | jump
  | copy
  | decrement
  | clock
  | combine
  | emit (value : Nat)
  | divZero
  | back (value : Int)
  | check (value : Int)
  | done

-- Read ticks once per instruction and once per terminator. Each call site
-- belongs to its caller. Every dec region consists of its return alone.
def readClock (subtract : Bool) (acc : Int) : List Int → List Action × Int
  | [] => ([.call [0,acc],.variant,.compare,.branch,.jump,.copy,.back acc],acc)
  | x :: xs =>
    let next := if subtract then acc-x else acc+x
    let (actions,result) := readClock subtract next xs
    ([.call [xs.length+1,acc],.variant,.compare,.branch,.decrement,.clock,.combine] ++
      actions ++ [.jump,.copy,.back result],result)

def clocked (subtract : Bool) : List Action :=
  let (actions,result) := readClock subtract 0 [10,11,12]
  actions ++ [.compare,.check result,.done]

-- The trap prevents every pending copy, jump and return. A detailed
-- retry must expose the output of one run from the original store.
def noisy (constant : Bool) : Nat → List Action
  | 0 => [.call [0],.variant,.compare,.branch,.divZero]
  | n+1 => [.call [n+1],.variant,.compare,.branch,.emit (if constant then 1 else n+1),
            .decrement] ++ noisy constant n

inductive Stop
  | passed | steps | depth | denied | divZero | assertion

structure Observation where
  stop : Stop
  steps : Nat
  contracts : Nat
  caller : Nat
  depth : Nat
  output : List Nat
  calls : List (Nat × List Int)
  returns : List (Nat × Int)

def execute (limit depth : Nat) (allow : Bool) : List Action → Observation → Observation
  | [], q => q
  | .variant :: xs, q => execute limit depth allow xs {q with contracts := q.contracts+1}
  | a :: xs, q =>
    let s := {q with steps := q.steps+1, caller := if q.depth == 0 then q.caller+1 else q.caller}
    if s.steps > limit then {s with stop := .steps} else
    match a with
    | .call args =>
      if s.depth+1 ≥ depth then {s with stop := .depth} else
      execute limit depth allow xs {s with depth := s.depth+1, calls := s.calls ++ [(s.depth+1,args)]}
    | .back value =>
      execute limit depth allow xs {s with depth := s.depth-1, returns := s.returns ++ [(s.depth,value)]}
    | .emit value =>
      if allow then execute limit depth allow xs {s with output := s.output ++ [value]}
      else {s with stop := .denied}
    | .divZero => {s with stop := .divZero}
    | .check value =>
      if value == 33 then execute limit depth allow xs s else {s with stop := .assertion}
    | _ => execute limit depth allow xs s

def run (limit depth : Nat) (allow : Bool) (actions : List Action) :=
  execute limit depth allow actions ⟨.passed,0,0,0,0,[],[],[]⟩

-- The pinned strict program calls relay from a non-tail position. Its
-- recursive arm emits the current count and forwards the payload unchanged.
-- The equations count a fully completed path with contracts enabled. Limits
-- and refusals are exercised separately against the loaded interpreter.
structure Completed where
  value : Int
  output : List Int
  steps : Nat
  contracts : Nat

def relay (v : Int) : Nat → Completed
  | 0 => ⟨v,[],2+1+2,2+1+2⟩
  | n+1 =>
    let r := relay v n
    -- compare, branch, emit, subtract, call, then jump, copy and return
    ⟨r.value,Int.ofNat (n+1) :: r.output,2+3+r.steps+3,2+1+r.contracts+2⟩

def caller (n : Nat) (v : Int) : Completed :=
  let r := relay v n
  -- call, emit the result of the nested call, return it to the host
  ⟨r.value,r.output ++ [r.value],1+r.steps+2,2+r.contracts+2⟩

def countdown : Nat → List Int
  | 0 => []
  | n+1 => Int.ofNat (n+1) :: countdown n

theorem relayCosts (n : Nat) (v : Int) :
    relay v n = ⟨v,countdown n,8*n+5,5*n+5⟩ := by
  induction n with
  | zero => rfl
  | succ n ih =>
    simp only [relay,ih,countdown,Completed.mk.injEq]
    exact ⟨True.intro,True.intro,by omega,by omega⟩

theorem callerCosts (n : Nat) (v : Int) :
    caller n v = ⟨v,countdown n ++ [v],8*n+8,5*n+9⟩ := by
  simp only [caller,relayCosts,Completed.mk.injEq]
  exact ⟨True.intro,True.intro,by omega,by omega⟩

#print axioms relayCosts
#print axioms callerCosts
-- OBSERVED

end LoadedEffects
