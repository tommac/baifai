"""Independent requirements for every instruction variant and whole regions.

The guest runs the linked implementations and isolated faulty bodies. Lean
checks the complete inspected SSA against these two answers for arbitrary
typed callees. That does not prove that the underlying type system is sound.
"""
import os
import re
import subprocess

from guarantees import digest, require
from self_proof_dispatch import NODE, PRELUDE, REGS, check_suite, mutant, replay
from self_proof_lean import VERSION
from self_proof_module_checks import DEFS, EMPTY
from self_proof_modules import INDEXED
from self_proof_results import ident
from self_proof_traversals import WALK
from self_proof_wire_results import ACCEPT, comparison

REGION = "check.check_region"
INST = "check.check_inst"
PINS = {
    REGION: "09f942bd43dbd5e018347d527598601bfd3e63780e43a87534279fba8cb4eef8",
    INST: "d91e92a7a0fb72c2ac2f924c4c3d654ac4b3dcb6af3de91d506c1cf3323609bc",
}

LAYOUT = """
abbrev Ledger := W → Option (W × W × W)
abbrev Scan := Ledger × W × Pool
abbrev Checked := Sum String (W × Pool)
abbrev Decision := Sum Checked Scan
abbrev Inferred := Sum String (W × W × Pool)
"""

# Collect all definitions before visiting instructions in dominator order.
# A block can only contribute effects after both metadata operands are checked.
REGION_RULE = """
  let count := sizeW x0
  let visit := fun (defs : Ledger) =>
    let graph := check_compute_dominators x0
    let dom := graph.2.1
    let order := graph.2.2
    required (R := Checked) (S := Scan) (sizeW order) (fun atBlock initial =>
      let b := sha256_word_u order atBlock
      let block := ir_block_u x0 b
      let params := block.1
      let visible := check_boollist_u dom b
      let code := block.2.2.2.2.1
      let limit := sizeW code
      required (S := Scan) limit (fun i state =>
        let inst := ir_inst_u code i
        let (regs,eff,ts,ids,holes) := state
        match check_check_inst inst x5 x6 params visible regs b i x3 ts ids holes with
        | .inl e => .inl (.inl (.inl e))
        | .inr ok =>
          let (ty,used,out,table,seen) := ok
          .inr (putMap regs inst.1 (b,i,ty),eff ||| used,out,table,seen))
        (fun _ state =>
          let (regs,eff,ts,ids,holes) := state
          let done : W → Decision := fun effects => .inr (regs,effects,ts,ids,holes)
          let fail : String → Decision := fun error => .inl (.inl error)
          let optional := fun (arg : Option (W × W)) (ty : W) (next : Decision) =>
            match arg with
            | none => next
            | some value =>
              match check_expect_operand value ty x6 params visible regs b limit x3 with
              | .inl e => fail e
              | .inr _ => next
          let term := block.2.2.2.2.2
          let tag := term.1
          let arms := term.2.2.1
          let operand := check_resolve_operand term.2.1 x6 params visible regs b limit x3
          let edge := fun (j ty : W) =>
            check_check_branch_edge (ir_brt_u arms j) ty x0 dom x6 params visible regs b limit x3 x4
          optional block.2.2.1 1 (optional block.2.2.2.1 2 (
            if tag == 0 then
              match operand with
              | .inl e => fail e
              | .inr ty =>
                if ty == x2 then done eff
                else fail (if x1 then "E_RETURN: return type mismatch"
                           else "E_CONTRACT_TYPE: contract return type mismatch")
            else if tag == 1 then
              match edge 0 (-1) with
              | .inl e => fail e
              | .inr used => done (eff ||| used)
            else if tag == 2 then
              match operand with
              | .inl e => fail e
              | .inr ty =>
                if ty == 1 then
                  match edge 0 (-1) with
                  | .inl e => fail e
                  | .inr left =>
                    match edge 1 (-1) with
                    | .inl e => fail e
                    | .inr right => done (eff ||| (left ||| right))
                else fail "E_CONDITION: 'br' condition must be bool"
            else if tag == 3 then
              match operand with
              | .inl e => fail e
              | .inr ty =>
                let entry := ir_type_entry_u ts ty
                if entry.1 == 17 then
                  if sizeW arms == sizeW entry.2 then
                    required (S := W) (sizeW arms) (fun j flags =>
                      match edge j (sha256_word_u entry.2 j) with
                      | .inl e => .inl (fail e)
                      | .inr used => .inr (flags ||| used))
                      (fun _ flags => done flags) 0 eff
                  else fail "E_MATCH_EXHAUSTIVE: match arm count mismatch"
                else fail "E_TYPE: 'match' scrutinee must be sum"
            else done eff)))
        0 (initial.1,initial.2.1,initial.2.2.1,initial.2.2.2.1,initial.2.2.2.2))
      (fun _ state =>
        let (_,effect,pool,table,used) := state
        .inr (effect,pool,table,used)) 0 (defs,0,x7,x8,x9)
  if (0 : W).slt count then
    if sizeW (ir_block_u x0 0).1 == 0 then
      required (S := Ledger) count (fun b regs =>
        let ops := (ir_block_u x0 b).2.2.2.2.1
        required (S := Ledger) (sizeW ops) (fun i seen =>
          let reg := (ir_inst_u ops i).1
          if seen reg != none then .inl (.inl (.inl "E_DUPLICATE_REG: duplicate SSA register definition"))
          else .inr (putMap seen reg (b,i,-1)))
          (fun _ seen => .inr seen) 0 regs)
        (fun _ defs => visit defs) 0 emptyMap
    else .inl "E_ENTRY_PARAMS: entry block b0 cannot declare block parameters"
  else .inl "E_MODULE_SHAPE: region has no basic blocks"
"""

# Type and effect table for the wire opcode numbers. These constants, argument
# requirements and diagnostics are independent of the projected instructions.
INST_RULE = """
  let (_,op,index,ty,other,_,_,target,_,key,args) := x0
  let count := sizeW args
  let resolve := fun (i : W) => check_resolve_operand (ir_op_u args i) x2 x3 x4 x5 x6 x7 x8
  let expect := fun (i t : W) => check_expect_operand (ir_op_u args i) t x2 x3 x4 x5 x6 x7 x8
  let returns : W → W → Inferred := fun t flags => .inr (t,flags,x9,x10,x11)
  let pureType := fun (t : W) => returns t 0
  let create : W → List W → W → Inferred := fun kind fields effects =>
    let (number,entries,ids) := type_pool_intern x9 x10 kind fields
    .inr (number,effects,entries,ids,x11)
  let opt := fun (t : W) => create 17 [0,t] 0
  let arity := fun (n : W) (yes : Inferred) =>
    if count == n then yes else .inl "E_ARITY: instruction operand count mismatch"
  let one := fun (a : W) (ok : Inferred) =>
    arity 1 (accept (expect 0 a) fun _ => ok)
  let two := fun (a b : W) (ok : Inferred) =>
    arity 2 (accept (expect 0 a) fun _ => accept (expect 1 b) fun _ => ok)
  let three := fun (a b c : W) (ok : Inferred) =>
    arity 3 (accept (expect 0 a) fun _ => accept (expect 1 b) fun _ => accept (expect 2 c) fun _ => ok)
  let withList := fun (n : W) (next : W → W → Inferred) =>
    arity n (accept (resolve 0) fun t =>
      let entry := ir_type_entry_u x9 t
      if entry.1 == 18 then next t (sha256_word_u entry.2 0)
      else .inl "E_TYPE: expected list operand")
  let withMap := fun (n : W) (next : W → W → W → Inferred) =>
    arity n (accept (resolve 0) fun t =>
      let entry := ir_type_entry_u x9 t
      if entry.1 == 19 then next t (sha256_word_u entry.2 0) (sha256_word_u entry.2 1)
      else .inl "E_TYPE: expected map operand")
  let call : Decl → Inferred := fun node =>
    if node.2.2.1 == 0 then
      let formal := node.2.2.2.1
      if count == sizeW formal then
        required (S := Unit) (sizeW formal) (fun i _ =>
          match expect i (sha256_word_u formal i) with
          | .inl e => .inl (.inl e)
          | .inr _ => .inr ())
          (fun _ _ => returns node.2.2.2.2.1 node.2.2.2.2.2.1) 0 ()
      else .inl "E_ARITY: call argument count mismatch"
    else .inl "E_CALL_TARGET: test nodes cannot be called"
  if op == 1 then arity 0 (pureType 4)
  else if op == 2 then arity 0 (pureType 3)
  else if op == 3 then arity 1 (accept (resolve 0) fun t => pureType t)
  else if op == 21 then one 2 (pureType 2)
  else if (16 : W).sle op && op.sle 30 then two 2 2 (pureType 2)
  else if op == 32 || op == 33 then
    arity 2 (accept (resolve 0) fun a => accept (resolve 1) fun b =>
      if a == b then pureType 1 else .inl "E_TYPE: equality operands must have identical types")
  else if (34 : W).sle op && op.sle 37 then two 2 2 (pureType 1)
  else if op == 38 then one 1 (pureType 1)
  else if op == 39 || op == 40 then two 1 1 (pureType 1)
  else if op == 41 then
    arity 3 (accept (expect 0 1) fun _ => accept (resolve 1) fun a => accept (resolve 2) fun b =>
      if a == b then pureType a else .inl "E_BRANCH: 'sel' arms have different types")
  else if op == 48 then
    required (S := List W) count (fun i fields =>
      match resolve i with
      | .inl e => .inl (.inl e)
      | .inr t => .inr (fields ++ [t]))
      (fun _ fields => if count == 0 then pureType 0 else create 16 fields 0) 0 []
  else if op == 49 then
    arity 1 (accept (resolve 0) fun t =>
      let entry := ir_type_entry_u x9 t
      if entry.1 == 16 then
        match readAt entry.2 index with
        | none => .inl "E_TYPE: tuple projection index out of bounds"
        | some a => pureType a
      else .inl "E_TYPE: 'proj' expects tuple operand")
  else if op == 50 then
    let entry := ir_type_entry_u x9 ty
    arity 1 (if entry.1 == 17 then
      match readAt entry.2 index with
      | none => .inl "E_TYPE: sum injection index out of range"
      | some a => accept (expect 0 a) fun _ => pureType ty
      else .inl "E_TYPE: 'inj' target type must be sum")
  else if op == 64 then one 4 (pureType 2)
  else if op == 65 then one 3 (pureType 2)
  else if op == 66 then two 4 4 (pureType 4)
  else if op == 67 then two 3 3 (pureType 3)
  else if op == 68 then three 4 2 2 (opt 4)
  else if op == 69 then three 3 2 2 (opt 3)
  else if op == 70 then two 3 2 (opt 2)
  else if op == 71 then one 4 (pureType 3)
  else if op == 72 then one 3 (opt 4)
  else if op == 80 then arity 0 (create 18 [ty] 0)
  else if op == 81 then
    required (S := Unit) count (fun i _ =>
      match expect i ty with
      | .inl e => .inl (.inl e)
      | .inr _ => .inr ())
      (fun _ _ => create 18 [ty] 0) 0 ()
  else if op == 82 then withList 1 (fun _ _ => pureType 2)
  else if op == 83 then withList 2 (fun t a => accept (expect 1 a) fun _ => pureType t)
  else if op == 84 then withList 2 (fun _ a => accept (expect 1 2) fun _ => opt a)
  else if op == 85 then
    withList 3 (fun t a => accept (expect 1 2) fun _ => accept (expect 2 a) fun _ => opt t)
  else if op == 86 then arity 0 (create 19 [ty,other] 0)
  else if op == 87 then withMap 1 (fun _ _ _ => pureType 2)
  else if op == 88 then withMap 2 (fun _ k v => accept (expect 1 k) fun _ => opt v)
  else if op == 89 then
    withMap 3 (fun t k v => accept (expect 1 k) fun _ => accept (expect 2 v) fun _ => pureType t)
  else if op == 90 then withMap 2 (fun t k _ => accept (expect 1 k) fun _ => pureType t)
  else if op == 91 then withMap 1 (fun _ k _ => create 18 [k] 0)
  else if op == 96 then
    let nodes := x1.2.2.1
    if target == 1 then call x2
    else if target == 2 then
      match readAt x2.2.2.2.2.2.2.1 index with
      | none => .inl "E_NAME: call_scc index out of bounds"
      | some sibling =>
        match nodes sibling with
        | none => .inl "E_NAME: call_scc targets missing node"
        | some node => call node
    else if target == 0 then
      match nodes key with
      | none => .inl "E_NAME: call targets missing node"
      | some node => call node
    else .inl "E_NAME: unresolved call target"
  else if op == 112 then arity 1 (accept (resolve 0) fun _ => returns 0 2)
  else if op == 113 then arity 0 (returns 2 8)
  else if op == 114 then arity 0 (returns 2 16)
  else if op == 115 then one 4 (create 17 [0,3] 4)
  else if op == 116 then two 4 3 (create 17 [4,3] 32)
  else if op == 117 then three 4 3 1 (create 17 [4,1] 64)
  else if op == 118 then two 4 4 (create 17 [4,1] 64)
  else if op == 119 then one 4 (create 17 [4,1] 64)
  else if op == 120 then
    one 1 (if x2.2.2.1 == 1 then pureType 0
           else .inl "E_ASSERT_CONTEXT: 'assert' only valid in test nodes")
  else if op == 127 then
    if (0 : W).sle (ir_map_i64_i64_get x11 index) then .inl "E_DUPLICATE_HOLE: duplicate hole_id in node"
    else
      required (S := Unit) count (fun i _ =>
        match resolve i with
        | .inl e => .inl (.inl e)
        | .inr _ => .inr ())
        (fun _ _ => .inr (ty,0,x9,x10,putMap x11 index 1)) 0 ()
  else .inl "E_MODULE_SHAPE: unknown opcode"
"""

BASE = '(list_new Index) (map_new Index I)'
STATE = f'{BASE} (map_new I I)'
BLOCK = ('(tup (list_new I) false (some O<Pair> (tup 1 1)) (some O<Pair> (tup 2 3)) '
         '(list Inst (tup 12 1 0 0 0 "" b"07" 0 "" b"" (list_new Pair))) '
         '(tup 0 (tup 6 12) (list_new Br) ""))')
HOLE = '(tup 14 127 9 2 0 "" b"" 0 "" b"" (list Pair (tup 1 1) (tup 2 3)))'
SPEC = {
    REGION: (REGION_RULE, f'(list Block {BLOCK}) true 4 false false {EMPTY} {NODE} {STATE}',
             f'(ok (+ S (* I [Index] {{Index I}} {{I I}})) (tup 0 {STATE}))', (47, 2, 1)),
    INST: (INST_RULE, f'{HOLE} {EMPTY} {NODE} {REGS} {STATE}',
           f'(ok (+ S (* I I [Index] {{Index I}} {{I I}})) (tup 2 0 {BASE} (map_put (map_new I I) 9 1)))',
           (708, 4, 2)),
}


def kernel_test(root, nodes):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    lines = [PRELUDE, WALK, INDEXED, DEFS, LAYOUT, ACCEPT]
    claims = {"advancement", "answer", "indexedEquation"}
    wrong = list(lines)
    for name, (equation, *_) in SPEC.items():
        lines.append(comparison(nodes[name], refs, equation))
        wrong.append(comparison(mutant(nodes[name], SPEC), refs, equation))
        claims.add("result_" + ident(name))
    lines.extend("#print axioms " + name for name in sorted(claims))
    evidence = replay(root, "CheckerResults", lines, claims, "checker_results_under_typed_calls_and_indexed_loops")
    script = root / "WrongCheckerResults.lean"
    text = "\n".join(wrong) + "\n"
    script.write_text(text)
    attempted = {i for i, line in enumerate(text.splitlines(), 1) if line.strip() == "all_goals with_reducible rfl"}
    proc = subprocess.run(["lean", "+" + VERSION, script.name], cwd=root, env=dict(os.environ, LEAN_PATH=str(root)),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90, text=True)
    errors = re.findall(r"^WrongCheckerResults\.lean:(\d+):\d+: error: Tactic `rfl` failed:", proc.stdout, re.M)
    require(proc.returncode == 1 and len(errors) == proc.stdout.count("error:") == len(PINS)
            and {int(n) for n in errors} == attempted and "sorry" not in proc.stdout, proc.stdout[:600])
    return dict(evidence, failed_comparisons=sorted(PINS), wrong_test_sha256=digest(script))


def check_checker_results(cli, guest, root, module, lean, closure):
    return check_suite(cli, guest, root, module, lean, SPEC, PINS, kernel_test, "checkerresults", __file__, closure)
