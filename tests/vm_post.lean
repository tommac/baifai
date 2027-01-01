import VMLoader
import VMTransition

namespace VMPost
open Transition Transition.V
open BAIFAIProver.Safety (Arg Store)
open Loader (Post)
set_option maxRecDepth 65536
set_option maxHeartbeats 6000000

def graph : Op → List (Option Transition.Block)
-- EXTRA
  | op => original op

-- Carry the predicate through the VM's eager AND and register operations.
-- 10 denotes a symbolic Bool and 11 its Boolean handle. Error tags are
-- kept separate from missing evidence. V.handle 4 names the return value.
inductive Tree where
  | leaf (result : V)
  | branch (tests : List V) (yes no : Tree)

def postError := inj 12 other

def eqAtom (x y : V) := fields [x,y]

def primitive : Call
  | .postcondition, [] => some postError
  | .postName, [] => some (inj 13 other)
  | .bodyName, [] => some (inj 14 other)
  | .eq, [inj 13 _, inj 14 _] => some (b false)
  | .emptyOpt, [] => some (inj 0 other)
  | .blocks_have_loop_dec, [arr _, i 4] => some (b false)
  | .mk_coord_region, _ | .val_to_json, _ => some other
  | .vm_fail, [st, _, _, inj 12 _, _, _, _, _] => some (fields [postError,st])
  | .diag_with_detail, [inj 12 _,_,_] => some postError
  | .ne, [handle _, i (-4)] | .ne, [inj 11 _, i (-4)] => some (b true)
  | .eq, [handle _, i (-4)] | .eq, [inj 11 _, i (-4)] => some (b false)
  | .eq, [inj 11 tests, i 4] => some (inj 10 tests)
  | .and, [inj 10 (arr left),inj 10 (arr right)] => some (inj 10 (arr (left ++ right)))
  | .bool_h, [inj 10 tests] => some (inj 11 tests)
  | .val_bool, [arena, inj 11 tests] => some (inj 10 tests)
  -- Immediate handle equality and val_eq denote the same comparison
  -- on well-formed i64 arguments. Normalize to the value-comparison path.
  | .bit_and, [handle _, i 1] => some (i 0)
  | .eq, [handle n, y] | .val_eq, [arena, handle n, y] =>
    some (inj 10 (arr [eqAtom (handle n) y]))
  | op, xs => Transition.apply [] (fun _ _ => none) op xs

abbrev Yield := V → Option Tree
abbrev Invoke := Op → List V → Yield → Option Tree

def insts (call : Invoke) (args params : List V) (rs : RegFile) (k : RegFile → Option Tree) :
    List Inst → Option Tree
  | [] => k rs
  | inst :: tail => do
    let xs ← inst.operands.mapM (resolve args params rs)
    call inst.op xs fun v => insts call args params ((inst.dst,v)::rs) k tail

def finishTree (lookup : Ref → Option V) (jump : Nat → List V → Option Tree)
    (k : Yield) : Term → Option Tree
  | .ret r => do k (← lookup r)
  | .jmp e => do jump e.pc (← e.operands.mapM lookup)
  | .br r yes no => do
    let v ← lookup r
    match v with
    | .b cond =>
      let e := if cond then yes else no
      jump e.pc (← e.operands.mapM lookup)
    | .inj 10 (.arr tests) =>
      let a ← jump yes.pc (← yes.operands.mapM lookup)
      let d ← jump no.pc (← no.operands.mapM lookup)
      return .branch tests a d
    | _ => none
  | .cases r err ok => do
    let .inj tag v ← lookup r | none
    if tag = 0 then jump err [v] else if tag = 1 then jump ok [v] else none

def decValue (fn : Op) (pc : Nat) (params : List V) (last : Option Int) : Option (Option Int) :=
  match fn, pc with
  | .vm_read_opds_loop, 1 => do
    let .i n ← params[3]? | none
    guard (n >= 0)
    if let some prev := last then guard (n < prev)
    return some n
  | _, _ => variant fn pc params last

def run : Nat → Op → List V → Nat → List V → RegFile → Option Int → Yield → Option Tree
  | 0, _, _, _, _, _, _, _ => none
  | n+1, fn, argv, pc, params, rs, prev, k => do
    let some blk ← (graph fn)[pc]? | none
    guard (blk.arity = params.length)
    let dec ← decValue fn pc params prev
    let call : Invoke := fun op xs next =>
      match op with
      | .val_bool | .bool_h => (primitive op xs).bind next
      | _ => if (graph op).isEmpty then (primitive op xs).bind next
             else run n op xs 0 [] [] none next
    insts call argv params rs (fun regs =>
      finishTree (resolve argv params regs)
        (fun target vs => run n fn argv target vs regs dec k) k blk.term) blk.body

-- Reconstitute the exact EQ/AND/BR, single-argument JMPs, COPY/EQ/RET
-- instructions recognized by Loader.postcondition.
def opnd (kind n : Int) := fields [i kind,i n]
def inst (dst : Nat) (op : Int) (xs : List V) :=
  fields [i dst, i op, i 0, other, other, other, other, arr xs]
def compare (test : (Nat × Int) × Nat) :=
  let dst := 2 * test.2 - 1
  let cmp := inst dst 32 [opnd 3 test.1.1,opnd 2 test.1.2]
  if test.2 = 0 then [cmp] else
    [cmp, inst (dst+1) 39 [opnd 6 (dst-1 : Nat),opnd 6 dst]]
def blk (params ops : List V) (code : Int) (operand : V) (targets : List V) :=
  fields [arr params,b false,inj 0 other,inj 0 other,arr ops,fields [i code,operand,arr targets,other]]
def arm (arg : Arg) :=
  let operand := match arg with
    | .slot j => opnd 3 j
    | .lit k => opnd 2 k
  blk [] [] 1 other [fields [i 3, arr [operand]]]
def region (p : Post) :=
  let ops := p.tests.zipIdx.flatMap compare
  let n := ops.length
  arr [blk [] ops 2 (opnd 6 (n-1 : Nat)) [fields [i 1,arr []],fields [i 2,arr []]],
       arm p.yes, arm p.no,
       blk [i 0] [inst n 3 [opnd 5 0], inst (n+1) 32 [opnd 4 0,opnd 6 n]] 0 (opnd 6 (n+1 : Nat)) []]

def st (steps contracts : Int) :=
  fields [arena, other, other, i steps, i contracts, i 0, other, other, other, other]

-- Enter vm_invoke_body at the successful body continuation. The existing
-- body result is handle 4. Do not grant the caller permission to elide post.
def invoke (p : Post) (arity : Nat) (steps : Int) :=
  let ctx := fields [other,fields [b false,b false,b false,b false,i (if arity = 2 then 3 else 9),i 1000,b true,other],other,other]
  let regs := fields [other,other,inj 1 (region p),other]
  let args := arr ((List.range arity).map handle)
  run 94 .vm_invoke_body [i 16511,other,ctx,other,args,inj 0 other,b false,b false]
    38 [fields [handle 4, st steps 0]] [(12,regs)] none (fun v => some (.leaf v))

def decision (steps contracts : Int) (rhs : V) :=
  Tree.branch [eqAtom (handle 4) rhs]
    (.leaf (inj 1 (fields [handle 4, st steps contracts])))
    (.leaf (inj 0 (fields [postError, st steps contracts])))

theorem targetGraph : invoke Loader.choosePost 2 3 =
    some (.branch [eqAtom (handle 0) (i (-1))] (decision 3 6 (handle 1)) (decision 3 6 (handle 0))) := by rfl

def ruleGraph (s : Int) := Tree.branch
    [eqAtom (handle 0) (i 1), eqAtom (handle 1) (i (-1)),
     eqAtom (handle 2) (i 3), eqAtom (handle 3) (i 1)]
    (decision s 12 (i 3)) (decision s 12 (i 1))

theorem checkerGraph : invoke Loader.admitPost 4 9 = some (ruleGraph 9) := by rfl

-- Both inspected equality arms feed the same expression to the join. The
-- low-bit abstraction chooses arm 71 because this observation is identical.
def eqArm (pc x : Nat) (y : V) :=
  run 9 .vm_try_fast_inst [arena] pc [] [(0,i 32),(3,handle x),(151,y)] none
    (fun v => some (.leaf v))

theorem equivalentArms (x y : Nat) :
    eqArm 70 x (handle y) = eqArm 71 x (handle y) ∧
    eqArm 70 x (i (-1)) = eqArm 71 x (i (-1)) ∧
    eqArm 70 x (i 1) = eqArm 71 x (i 1) ∧
    eqArm 70 x (i 3) = eqArm 71 x (i 3) ∧
    eqArm 71 x (handle y) = some (.leaf (inj 11 (arr [eqAtom (handle x) (handle y)]))) := by
  refine ⟨?_,?_,?_,?_,?_⟩
  · refine Eq.trans (b := some (.leaf (inj 11 (arr [eqAtom (handle x) (handle y)])))) ?_ ?_ <;> rfl
  · refine Eq.trans (b := some (.leaf (inj 11 (arr [eqAtom (handle x) (i (-1))])))) ?_ ?_ <;> rfl
  · refine Eq.trans (b := some (.leaf (inj 11 (arr [eqAtom (handle x) (i 1)])))) ?_ ?_ <;> rfl
  · refine Eq.trans (b := some (.leaf (inj 11 (arr [eqAtom (handle x) (i 3)])))) ?_ ?_ <;> rfl
  · rfl

theorem checkerCosts (s : Int) (h : s = 3 ∨ s = 5 ∨ s = 7 ∨ s = 9) :
    invoke Loader.admitPost 4 s = some (ruleGraph s) := by
  rcases h with rfl | rfl | rfl | rfl
  · rfl
  · rfl
  · rfl
  · exact checkerGraph

def wrongTarget : Post := {Loader.choosePost with yes := .slot 0}
def wrongRule : Post := {Loader.admitPost with yes := .lit 0}

theorem wrongTargetGraph : invoke wrongTarget 2 3 =
    some (.branch [eqAtom (handle 0) (i (-1))] (decision 3 6 (handle 0)) (decision 3 6 (handle 0))) := by rfl
theorem wrongRuleGraph : invoke wrongRule 4 9 = some (.branch
    [eqAtom (handle 0) (i 1), eqAtom (handle 1) (i (-1)),
     eqAtom (handle 2) (i 3), eqAtom (handle 3) (i 1)]
    (decision 9 12 (i 1)) (decision 9 12 (i 1))) := by rfl

-- Interpret only well-formed argument references and the observed inline
-- integer handles. A missing value cannot yield a postcondition failure.
def value (env : Store Int) (r : Int) : V → Option Int
  | .handle 4 => some r
  | .handle n => env n
  | .i (-1) => some (-1)
  | .i 1 => some 0
  | .i 3 => some 1
  | _ => none

def test (env : Store Int) (r : Int) : V → Option Bool
  | .fields [x,y] => do return (← value env r x) == (← value env r y)
  | _ => none

def observe (env : Store Int) (r : Int) : Tree → Option Bool
  | .leaf (.inj 1 (.fields [.handle 4,_])) => some true
  | .leaf (.inj 0 (.fields [.inj 12 _,_])) => some false
  | .branch terms yes no => do
    let bits ← terms.mapM (test env r)
    if bits.all id then observe env r yes else observe env r no
  | _ => none

def verify (p : Post) (arity : Nat) (steps : Int) (env : Store Int) (r : Int) :=
  (invoke p arity steps).bind (observe env r)

theorem choose (x f r : Int) :
    verify Loader.choosePost 2 3 (args x f) r = Loader.validate Loader.choosePost (args x f) r := by
  unfold verify
  rw [targetGraph,Loader.chooseSpec]
  by_cases h : x = -1 <;>
    simp [observe,test,value,eqAtom,decision,postError,args,BAIFAIProver.Safety.inputs,required,h] <;> split <;> simp_all

def checkerSteps (w x y : Int) := cost (w == 0) (x == -1) (y == 1)
theorem stepRange (w x y : Int) :
    checkerSteps w x y = 3 ∨ checkerSteps w x y = 5 ∨ checkerSteps w x y = 7 ∨ checkerSteps w x y = 9 := by
  unfold checkerSteps cost
  split <;> first | decide +kernel | split <;> first | decide +kernel | split <;> decide +kernel

theorem admit (w x y z r : Int) :
    verify Loader.admitPost 4 (checkerSteps w x y) (Loader.descriptor w x y z) r =
      Loader.validate Loader.admitPost (Loader.descriptor w x y z) r := by
  unfold verify
  rw [checkerCosts _ (stepRange _ _ _),Loader.admitSpec]
  simp [observe,test,value,eqAtom,decision,postError,ruleGraph,Loader.descriptor,
        BAIFAIProver.Safety.inputs,Loader.verdict]
  split <;> split <;> simp_all <;> first | omega | split <;> omega

def fromEntry (f : Option Loader.Frame) (arity : Nat) (steps : Int) (env : Store Int) (r : Int) := do
  let frame ← f
  verify frame.post arity steps env r

theorem changed :
    fromEntry (Loader.entry Loader.changedTarget "sentinel" "choose" 2 false) 2 3 (args (-1) 10) 10 = some false ∧
    fromEntry (Loader.entry Loader.changedRule "checker" "admit" 4 false) 4 9
      (Loader.descriptor 0 (-1) 1 0) 1 = some false := by
  rw [Loader.changedContracts.2.1, Loader.changedContracts.2.2.2.2.1]
  change verify wrongTarget 2 3 (args (-1) 10) 10 = some false ∧
      verify wrongRule 4 9 (Loader.descriptor 0 (-1) 1 0) 1 = some false
  unfold verify
  rw [wrongTargetGraph,wrongRuleGraph]
  exact ⟨rfl,rfl⟩

end VMPost
