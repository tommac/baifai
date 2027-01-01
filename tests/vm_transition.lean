import Loaded

/- Partial, executable semantics for the control path of the pinned guest VM.
   The only generated terms are instruction data from inspect --source.
   Unknown blocks, missing registers, exhausted proof fuel and unsupported
   primitive calls never produce a VM result (not even an E_RESOURCE). -/
namespace Transition
open BAIFAIProver.Safety (Program)
set_option maxRecDepth 16384
set_option maxHeartbeats 4000000

inductive Op where
  | vm_invoke_body | vm_eval_region | vm_set_cdepth | vm_read_opds_loop | blocks_have_loop_dec
  | val_to_json | mk_coord_region | postcondition | bodyName | postName | emptyOpt
  | shl | shr | bit_or | bit_and | and | or | bool_h | is_inline_i64 | inline_i64_h
  | val_eq | get_opd | fast_read_opd
  | copy | eq | ne | ge | gt | lt | le | inj | list_get | list_len | list_new | list_of
  | list_push | map_new | proj | tup | wadd | wmul | wsub
  | cat3 | diag_with_detail | fmt | mk_coord_block | mk_coord_term | pos_or0
  | resource | term_name_u | text | vm_fail | vm_mk_i64 | vm_try_fast_inst
  | get_block | get_brt | get_i | get_inst | reg_env_read | regs_write | val_bool
  | vm_add_steps | vm_contract_cap | vm_eval_insts_cfg | vm_eval_one_block
  | vm_eval_region_loop | vm_fast_budget | vm_read_opd | vm_rem_ticks | vm_step_cap | vm_tick

inductive Ref where
  | input (ix : Nat)
  | reg (ix : Nat)
  | param (ix : Nat)
  | num (v : Int)
  | flag (v : Bool)

structure Inst where
  dst : Nat
  op : Op
  operands : List Ref

structure Edge where
  pc : Nat
  operands : List Ref

inductive Term where
  | ret (v : Ref)
  | jmp (e : Edge)
  | br (v : Ref) (yes no : Edge)
  | cases (v : Ref) (err ok : Nat)

structure Block where
  arity : Nat
  body : List Inst
  term : Term

def original : Op → List (Option Block)
-- INSPECTED
  | _ => []

-- Only vm_eval_one_block differs in the rebuilt swapped image.
def swappedBlocks : List (Option Block) :=
-- SWAPPED

-- Only vm_tick differs in the rebuilt premature-limit image.
def earlyBlocks : List (Option Block) :=
-- EARLY

inductive Image where
  | normal | swapped | early
  deriving DecidableEq

def blocks (fault : Image) : Op → List (Option Block)
  | .vm_eval_one_block => if fault = .swapped then swappedBlocks else original .vm_eval_one_block
  | .vm_tick => if fault = .early then earlyBlocks else original .vm_tick
  | fn => original fn

inductive V where
  | i (n : Int)
  | b (bit : Bool)
  | arr (xs : List V)
  | fields (xs : List V)
  | inj (tag : Nat) (v : V)
  | handle (slot : Nat)
  | arena | limit | other

open V

abbrev RegFile := List (Nat × V)
abbrev Checks := List (Int × Bool × Bool)
abbrev Call := Op → List V → Option V

def resolve (argv params : List V) (rs : RegFile) : Ref → Option V
  | .num n => some (.i n)
  | .flag f => some (.b f)
  | .input n => argv[n]?
  | .param n => params[n]?
  | .reg n => rs.lookup n

def index (n : Int) : Option Nat := if n < 0 then none else some n.toNat

-- Restrict wrapping arithmetic to the no-overflow fragment.
def signed (n : Int) : Option V :=
  if n < -9223372036854775808 || n > 9223372036854775807 then none else some (i n)

-- A symbolic argument handle carries its low bit and equality with the
-- comparison literal. The equality primitive is defined only for this pair.
-- Distinct symbolic handles may denote the same concrete integer.
def compare (tests : Checks) (slot : Nat) (n : Int) : Option V := do
  let (k, _, test) ← tests[slot]?
  guard ((2*k+1) = n)
  return b test

def apply (tests : Checks) (call : Call) : Call
  | .copy, [v] => some v
  | .shl, [i x, i 1] => some (i ((BitVec.ofInt 64 x) <<< 1).toInt)
  | .shr, [i x, i 1] => some (i ((BitVec.ofInt 64 x).sshiftRight 1).toInt)
  | .bit_or, [i x, i 1] => some (i ((BitVec.ofInt 64 x) ||| (1 : Word)).toInt)
  | .bit_and, [i x, i 1] => some (i ((BitVec.ofInt 64 x) &&& (1 : Word)).toInt)
  | .bit_and, [handle slot, i 1] => do
    let (_, inline, _) ← tests[slot]?
    return i (if inline then 1 else 0)
  | .and, [b x, b y] => some (b (x && y))
  | .or, [b x, b y] => some (b (x || y))
  | .eq, [handle _, i (-4)] => some (b false)
  | .eq, [handle slot, i n] | .val_eq, [arena, handle slot, i n] => compare tests slot n
  | .eq, [i x, i y] => some (b (x == y))
  | .ne, [i x, i y] => some (b (x != y))
  | .ge, [i x, i y] => some (b (x >= y))
  | .gt, [i x, i y] => some (b (x > y))
  | .lt, [i x, i y] => some (b (x < y))
  | .le, [i x, i y] => some (b (x <= y))
  | .wadd, [i x, i y] => signed (x+y)
  | .wsub, [i x, i y] => signed (x-y)
  | .wmul, [i x, i y] => signed (x*y)
  | .tup, xs => some (fields xs)
  | .proj, [i f, fields xs] => do xs[← index f]?
  | .inj, [i tag, i _, v] => do return inj (← index tag) v
  | .list_new, [] | .list_of, [] => some (arr [])
  | .list_len, [arr xs] => some (i xs.length)
  | .list_get, [arr xs, i n] => do return match xs[← index n]? with
    | some v => inj 1 v
    | none => inj 0 other
  | .list_push, [arr xs, v] => some (arr (xs ++ [v]))
  | .map_new, [] => some other
  | .pos_or0, [i n] => some (i (max n 0))
  | .resource, [] => some limit
  | .text, [] | .cat3, _ | .fmt, _ | .mk_coord_block, _ | .mk_coord_term, _
  | .term_name_u, _ => some other
  | .diag_with_detail, [limit, _, _] => some limit
  | .vm_fail, [st, _, _, limit, _, _, _, _] => some (fields [limit, st])
  | fn, xs => call fn xs

def runInsts (invoke : Call) (args params : List V) (rs : RegFile) : List Inst → Option RegFile
  | [] => some rs
  | inst :: more => do
    let operands ← inst.operands.mapM (resolve args params rs)
    let v ← invoke inst.op operands
    runInsts invoke args params ((inst.dst,v)::rs) more

def finish (lookup : Ref → Option V) (jump : Nat → List V → Option V) : Term → Option V
  | .ret r => lookup r
  | .jmp e => do jump e.pc (← e.operands.mapM lookup)
  | .br r yes no => do
    let .b cond ← lookup r | none
    let e := if cond then yes else no
    jump e.pc (← e.operands.mapM lookup)
  | .cases r err ok => do
    let .inj tag v ← lookup r | none
    if tag = 0 then jump err [v] else if tag = 1 then jump ok [v] else none

-- The two loop headers have no invariant and a nonnegative decreasing variant.
def variant (fn : Op) (pc : Nat) (params : List V) (last : Option Int) : Option (Option Int) := do
  let n ← match fn, pc with
    | .vm_eval_region_loop, 1 => some 6
    | .vm_eval_insts_cfg, 1 => some 5
    | _, _ => some 0
  if n = 0 then return last
  let .i next ← params[n]? | none
  guard (next >= 0)
  if let some prev := last then guard (next < prev)
  return some next

-- The recursion bound is proof fuel, separate from VM tick and call limits.
def run (fault : Image) (tests : Checks) : Nat → Op → List V → Nat → List V → RegFile → Option Int → Option V
  | 0, _, _, _, _, _, _ => none
  | n+1, fn, argv, pc, params, rs, prev => do
    let some block ← (blocks fault fn)[pc]? | none
    guard (block.arity = params.length)
    let dec ← variant fn pc params prev
    let invoke := apply tests (fun op xs => run fault tests n op xs 0 [] [] none)
    let regs ← runInsts invoke argv params rs block.body
    finish (resolve argv params regs) (fun atPc xs => run fault tests n fn argv atPc xs regs dec) block.term

-- The body decoder collapses EQ and BR into one branch instruction. Expand
-- the two audited bodies back into their single-assignment register layout.
def block : BAIFAIProver.Safety.Instr → Option V
  | .branch .eq slot k yes no =>
    let eq := fields [i slot, i 32, i 0, other, other, other, other,
                arr [fields [i 3, i slot], fields [i 2, i k]]]
    let br := fields [i 2, fields [i 6, i slot],
                 arr [fields [i yes, arr []], fields [i no, arr []]], other]
    some (fields [arr [], b false, inj 0 other, inj 0 other, arr [eq], br])
  | .ret arg =>
    let ret := match arg with
      | .slot j => fields [i 3, i j]
      | .lit v => fields [i 2, i v]
    some (fields [arr [], b false, inj 0 other, inj 0 other, arr [],
                  fields [i 0, ret, arr [], other]])
  | _ => none

def state (steps : Int) :=
  fields [arena, other, other, i steps, i 0, i 0, other, other, other, other]

def body (p : Program) (checks : Checks) (arity : Nat) (steps : Int) (fuel : Int := 16509)
    (fault : Image := .normal) : Option V := do
  let ctx := fields [other, fields [b false,b false,b false,b false,i steps,i 1000,b true,other],other,other]
  let code ← p.mapM block
  let arguments := arr ((List.range arity).map handle)
  run fault checks 64 .vm_eval_region_loop
    [i fuel, state 0, ctx, other, arr code, other, other, arguments, i (-2), inj 0 other] 0 [] [] none

def done (v : V) (steps : Int) := some (inj 1 (fields [v, state steps]))

def exhausted (steps : Int) := some (inj 0 (fields [limit, state steps]))

theorem branch (inline test : Bool) : body (path 0 (-1) 1 0) [(-1,inline,test)] 2 3 =
    done (handle (if test then 1 else 0)) 3 := by
  cases inline <;> cases test <;> rfl

theorem short (inline test : Bool) : body (path 0 (-1) 1 0) [(-1,inline,test)] 2 2 =
    exhausted 3 := by
  cases inline <;> cases test <;> rfl

theorem depth (tests : Checks) : body (path 0 (-1) 1 0) tests 2 3 17 = exhausted 0 := by rfl

theorem swapped : body (path 0 (-1) 1 0) [(-1,true,true)] 2 3 16509 .swapped = done (handle 0) 3 := by rfl

theorem premature : body (path 0 (-1) 1 0) [(-1,true,true)] 2 3 16509 .early = exhausted 3 := by rfl

-- Compose the actual control graph with the loaded arena comparison. The
-- only observed handle bits are the fallback test, low bit and EQ result.
def invoke (p : Program) (a : Arena) (x f : Word) (budget : Int) : Option V := do
  let (u, h) := makeInt a x
  let (v, _) := makeInt u f
  guard (h ≠ -4)
  let cmp ← compareSentinel v h
  body p [(-1,(h &&& 1) != 0,cmp)] 2 budget

def result (p : Program) (a : Arena) (x f : Word) : Option Int := do
  let .inj 1 (.fields [.handle slot, _]) ← invoke p a x f 3 | none
  let (u, h) := makeInt a x
  let (v, g) := makeInt u f
  let output ← [h,g][slot]?
  return (asInt v output).toInt

theorem choose (a : Arena) (x f : Word) (cap : a.length + 1 < 2^62) :
    result (path 0 (-1) 1 0) a x f = some (required x.toInt f.toInt) := by
  have r := readBoth a x f cap
  have k := compareInt a x f cap
  dsimp only at r k
  unfold result invoke
  simp only [guard, ite_eq_left r.2.2.1]
  by_cases equal : x.toInt = -1 <;>
    simp [k,branch,required,equal,done,r.1,r.2.2.2]

theorem depleted (a : Arena) (x f : Word) (cap : a.length + 1 < 2^62) :
    invoke (path 0 (-1) 1 0) a x f 2 = exhausted 3 := by
  have r := readBoth a x f cap
  have k := compareInt a x f cap
  dsimp only at r k
  simp only [invoke,guard,ite_eq_left r.2.2.1]
  simp [k,short]

theorem refinement (a : Arena) (x f : Word) (cap : a.length + 1 < 2^62) :
    (loadOne target "sentinel" "choose" 2 50).bind (fun p => result p a x f) =
    (loadOne target "sentinel" "choose" 2 50).bind
      (fun p => BAIFAIProver.Safety.execute p 2 0 (args x.toInt f.toInt)) := by
  rw [loaded,targetBytes]
  exact choose a x f cap

-- Each check compares a signed slot with one small literal. A matching
-- integer is necessarily inline. A mismatch can be inline or boxed.
def point (k : Int) (small same : Bool) := (k, same || small, same)

theorem pointValid (x : Word) (k : Int) (tiny : k = 0 ∨ k = -1 ∨ k = 1) :
    point k (inlineable x) (x.toInt == k) = (k, inlineable x, x.toInt == k) := by
  by_cases h : x.toInt = k
  · have val : x = BitVec.ofInt 64 k := by
      apply BitVec.toInt_inj.mp
      rw [h]
      rcases tiny with rfl | rfl | rfl <;> decide +kernel
    rw [val]
    rcases tiny with rfl | rfl | rfl <;> decide +kernel
  · simp [point,h]

def cost (p q r : Bool) : Int := if p then (if q then (if r then 9 else 7) else 5) else 3

theorem routes (a b c d p q r s : Bool) :
    body kernelCode [point 0 a p, point (-1) b q, point 1 c r, point 0 d s] 4 9 =
    done (i (if p && q && r && s then 3 else 1)) (cost p q r) := by
  cases p
  · cases a <;> rfl
  cases q
  · cases b <;> rfl
  cases r
  · cases c <;> rfl
  cases s
  · cases d <;> rfl
  · rfl

def check (p : Program) (w x y z : Word) : Option Int := do
  let tests := [(0,inlineable w,w.toInt == 0),(-1,inlineable x,x.toInt == -1),
                (1,inlineable y,y.toInt == 1),(0,inlineable z,z.toInt == 0)]
  let .inj 1 (.fields [.i h, _]) ← body p tests 4 9 | none
  if h = 3 then some 1 else if h = 1 then some 0 else none

theorem admit (w x y z : Word) :
    check kernelCode w x y z = decidePath w.toInt x.toInt y.toInt z.toInt := by
  unfold check
  dsimp only
  rw [← pointValid w 0 (by decide), ← pointValid x (-1) (by decide),
      ← pointValid y 1 (by decide), ← pointValid z 0 (by decide), routes, exactVerdict]
  by_cases h : w.toInt = 0 <;> by_cases j : x.toInt = -1 <;>
    by_cases k : y.toInt = 1 <;> by_cases l : z.toInt = 0 <;> simp [done,h,j,k,l]

theorem selfCheck (w x y z : Word) (a : Arena) (u f : Word) (cap : a.length + 1 < 2^62)
    (ok : (loadOne rule "checker" "admit" 4 86).bind (fun p => check p w x y z) = some 1) :
    result (path w.toInt.toNat x.toInt y.toInt.toNat z.toInt.toNat) a u f =
      some (required u.toInt f.toInt) := by
  rw [ruleBytes] at ok
  change check kernelCode w x y z = some 1 at ok
  rw [admit, exactVerdict] at ok
  split at ok
  · rename_i good
    rw [good.1,good.2.1,good.2.2.1,good.2.2.2]
    exact choose a u f cap
  · contradiction

-- Allocate every descriptor word first. The four comparisons all read the
-- *final* arena, including slots appended for arguments they do not inspect.
abbrev Alloc := Arena → Word → Arena × Word
abbrev Pairs := List (Word × Word)

def after (mk : Alloc) (a : Arena) : Pairs → Arena
  | [] => a
  | (x,_) :: tail => after mk (mk a x).1 tail

theorem extension (a : Arena) (xs : Pairs) : ∃ more, after makeInt a xs = a ++ more := by
  induction xs generalizing a with
  | nil => exact ⟨[], (List.append_nil _).symm⟩
  | cons p tail ih =>
    obtain ⟨extra,eq⟩ := ih (makeInt a p.1).1
    rw [after,eq]
    unfold makeInt putInt
    split
    · exact ⟨extra,rfl⟩
    · exact ⟨[(2,p.1)] ++ extra, List.append_assoc _ _ _⟩

def readLiteral (a : Arena) (h k : Word) : Option (Int × Bool × Bool) := do
  guard (h ≠ -4)
  if (h &&& 1) != 0 then return (k.toInt, true, h == tag k)
  if h = tag k then return (k.toInt,false,true)
  guard (kind a h = 2)
  let n := asInt a h
  let cmp : Word := if n = k then 0 else if n.toInt < k.toInt then -1 else 1
  return (k.toInt,false,cmp == 0)

theorem readLiteralExact (a more : Arena) (x k : Word)
    (cap : a.length < 2^62) (small : inlineable k = true) :
    readLiteral ((makeInt a x).1 ++ more) (makeInt a x).2 k =
      some (k.toInt, inlineable x, x.toInt == k.toInt) := by
  have valid := readAfterPush a more x cap
  dsimp only at valid
  have same : (x.toInt == k.toInt) = (x == k) := by
    rw [Bool.eq_iff_iff, beq_iff_eq, beq_iff_eq, BitVec.toInt_inj]
  simp only [readLiteral, guard, ite_eq_left valid.2.2, ite_eq_left valid.2.1, valid.1, same]
  unfold makeInt putInt
  split
  · rename_i sx
    have eq : (tag x == tag k) = (x == k) := by
      rw [Bool.eq_iff_iff, beq_iff_eq, beq_iff_eq]
      constructor
      · intro h
        rw [← untag x sx, h, untag k small]
      · exact congrArg tag
    have yes : ((tag x &&& 1) != 0) = true := bne_iff_ne.mpr (oddTag x)
    simp only [yes, ite_true, eq, sx]
    rfl
  · rename_i sx
    obtain ⟨low,_,_⟩ := boxIndex a.length cap
    have ne : (BitVec.ofNat 64 a.length <<< 1) ≠ tag k := by
      intro e
      rw [e] at low
      exact oddTag k low
    have diff : x ≠ k := by intro e; exact sx (e.symm ▸ small)
    have no : ((BitVec.ofNat 64 a.length <<< 1 &&& 1) != 0) = false := by
      rw [low]; rfl
    simp only [no, Bool.false_eq_true, ite_false, ite_eq_right ne, ite_eq_right diff,
                beq_eq_false_iff_ne.mpr diff, Bool.not_eq_true _ |>.mp sx]
    split <;> rfl

def prepare (mk : Alloc) (a : Arena) : Pairs → Option Checks
  | [] => some []
  | (x,k) :: tail => do
    let (u,h) := mk a x
    let test ← readLiteral (after mk u tail) h k
    return test :: (← prepare mk u tail)

def observation (p : Word × Word) := (p.2.toInt, inlineable p.1, p.1.toInt == p.2.toInt)

theorem prepareExact (a : Arena) (xs : Pairs) (cap : a.length + xs.length ≤ 2^62)
    (small : ∀ p ∈ xs, inlineable p.2 = true) :
    prepare makeInt a xs = some (xs.map observation) := by
  induction xs generalizing a with
  | nil => rfl
  | cons p xs ih =>
    obtain ⟨x,k⟩ := p
    simp only [List.length_cons] at cap
    obtain ⟨more,eq⟩ := extension (makeInt a x).1 xs
    have len : (makeInt a x).1.length ≤ a.length + 1 := by
      unfold makeInt putInt
      split <;> simp
    have now := readLiteralExact a more x k (by omega) (small (x,k) (by simp))
    have rest := ih (makeInt a x).1 (by omega) (fun z hz => small z (List.mem_cons_of_mem _ hz))
    simp [prepare,eq,now,rest,observation]

def checkedBy (mk : Alloc) (a : Arena) (p : Program) (w x y z : Word) : Option Int := do
  let tests ← prepare mk a [(w,0),(x,-1),(y,1),(z,0)]
  let .inj 1 (.fields [.i h, _]) ← body p tests 4 9 | none
  if h = 3 then some 1 else if h = 1 then some 0 else none

theorem fourInputs (a : Arena) (w x y z : Word) (p : Program) (cap : a.length + 3 < 2^62) :
    checkedBy makeInt a p w x y z = check p w x y z := by
  have small : ∀ q ∈ ([(w,0),(x,-1),(y,1),(z,0)] : Pairs), inlineable q.2 = true := by
    intro q h
    simp at h
    rcases h with rfl | rfl | rfl | rfl <;> dsimp only <;> decide +kernel
  have ok := prepareExact a _ (by simp; omega) small
  unfold checkedBy
  rw [ok]
  rfl

theorem admittedResult (a : Arena) (w x y z : Word) (cap : a.length + 3 < 2^62)
    (ok : (loadOne rule "checker" "admit" 4 86).bind
       (fun p => checkedBy makeInt a p w x y z) = some 1)
    (b : Arena) (u f : Word) (room : b.length + 1 < 2^62) :
    result (path w.toInt.toNat x.toInt y.toInt.toNat z.toInt.toNat) b u f =
      some (required u.toInt f.toInt) := by
  simp only [fourInputs a w x y z _ cap] at ok
  exact selfCheck w x y z b u f room ok

theorem forgedDescriptor :
    checkedBy badInt [] kernelCode 0 (-9223372036854775808) 1 0 = some 1 ∧
    checkedBy makeInt [] kernelCode 0 (-9223372036854775808) 1 0 = some 0 := by
  constructor <;> rfl

end Transition
