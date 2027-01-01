"""Independent ordered checks for program acceptance, effect accounting and identity.

Each projection checks the SSA including error return order. Checks of each region,
the graph algorithm and the digest constructors retain their own obligations.
"""
from self_proof_dispatch import NODE, check_suite
from self_proof_modules import indexed_equations

PINS = {
    "check.check_module": "9b5a3a6d6c2cf688d53ac70a49fe55056a78cffb43a5a04ada89a4079c456b9e",
    "hash.verify_module_hashes": "b04737bd5fc15888d9425ed2cff39351fabf172e7f18ca13740b547f194a8be7",
    "check.check_node": "c8c9b1bed7fb49cb27572c390fa0aa0b324e99d32f27e1a464908f611d23c701",
}

IDENTITY = """
  let ts := x0.2.1
  let lookup := x0.2.2.1
  let keys := nodeKeys lookup
  required (S := Unit) (sizeW keys) (fun i _ =>
    let key := ir_bytes_u keys i
    match lookup key with
    | none => .inl (.inl "E_NODE_HASH_MISMATCH: missing node")
    | some node =>
      let siblings := node.2.2.2.2.2.2.1
      if sizeW siblings == 0 then
        if hash_standalone_node_id ts node == key then .inr ()
        else .inl (.inl "E_NODE_HASH_MISMATCH: standalone node hash mismatch")
      else if (2 : W).sle (sizeW siblings) then
        required (S := List Decl) (sizeW siblings) (fun j members =>
          match lookup (ir_bytes_u siblings j) with
          | none => .inl (.inl (.inl "E_NODE_HASH_MISMATCH: missing SCC sibling"))
          | some sibling =>
            if sibling.2.2.2.2.2.2.1 == siblings then .inr (members ++ [sibling])
            else .inl (.inl (.inl "E_NODE_HASH_MISMATCH: inconsistent scc_members")))
          (fun _ members =>
            if hash_scc_node_ids ts members == siblings then .inr ()
            else .inl (.inl "E_NODE_HASH_MISMATCH: SCC digest mismatch")) 0 []
      else .inl (.inl "E_NODE_HASH_MISMATCH: singleton scc_members"))
    (fun _ _ => .inr ()) 0 ()
"""

MODULE = """
  let ts := x0.2.1
  let nodes := x0.2.2.1
  let ids := nodeKeys nodes
  let n := sizeW ids
  required (S := Octets → Option W) n (fun i index => .inr (putMap index (ir_bytes_u ids i) i))
    (fun _ index =>
      required (S := List (List W) × List Bool) n (fun i graph =>
        match nodes (ir_bytes_u ids i) with
        | none => .inl (.inl "E_INTERNAL: missing node")
        | some node =>
          let (_,_,_,_,_,_,group,dec,pre,post,body,_) := node
          let collect := fun r state => check_collect_region_deps r index state
          let deps := collect body (collect post (collect pre (collect dec ((0 : W).slt (sizeW group), []))))
          required (S := Bool) (sizeW deps.2)
            (fun j seen => .inr (seen || (sha256_word_u deps.2 j == i)))
            (fun _ self => .inr (graph.1 ++ [deps.2],graph.2 ++ [self])) 0 deps.1)
        (fun _ graph =>
          let components := hash_tarjan_sccs n graph.1
          required (S := List Bool) (sizeW components) (fun i flags =>
            let members := ir_i64list_u components i
            if (1 : W).slt (sizeW members) then
              required (S := List Bool) (sizeW members)
                (fun j marked => .inr (ir_set_bool_u marked (sha256_word_u members j) true))
                (fun _ marked => .inr marked) 0 flags
            else .inr flags)
            (fun _ recursive =>
              required (S := List Entry × (Entry → Option W)) n (fun i pool =>
                match nodes (ir_bytes_u ids i) with
                | none => .inl (.inl "E_INTERNAL: missing node")
                | some node =>
                  match check_check_node x0 node (ir_bool_u recursive i) pool.1 pool.2 with
                  | .inl err => .inl (.inl err)
                  | .inr next => .inr (next.1,next.2))
                (fun _ _ => .inr (hash_program_id x0)) 0 (ts,check_build_type_index ts))
            0 graph.2)
        0 ([],[]))
    0 emptyMap
"""

NODE_RULE = """
  let (_,_,kind,params,result,effects,_,dec,pre,post,body,mocks) := x1
  let test := kind == 1
  let divergence := (effects &&& 1) != 0
  let badType := (0 : W).slt (sizeW params) || result != 0
  let contracts := dec != none || (pre != none || post != none)
  if test && (badType || contracts) then .inl "E_MODULE_SHAPE: invalid test node signature or contracts"
  else if x2 && (!divergence && dec == none) then .inl "E_DIVERGE: recursive function requires 'dec' or 'diverge'"
  else
    let checkPure := fun (r : Option (List Block)) (ty : W) (isPost : Bool)
        (s : Pool) (next : Pool → Sum String Types) =>
      match r with
      | none => next s
      | some region =>
        match check_check_region region false ty isPost false x0 x1 s.1 s.2.1 s.2.2 with
        | .inl err => .inl err
        | .inr t =>
          if t.1 == 0 then next (t.2.1,t.2.2.1,t.2.2.2)
          else .inl "E_CONTRACT_EFFECT: contract region must be pure and terminating"
    checkPure dec 2 false (x3,x4,emptyMap) (fun a =>
      checkPure pre 1 false a (fun b =>
        checkPure post 1 true b (fun c =>
          match body with
          | none => .inl "E_BODY: declaration has no body region"
          | some region =>
            match check_check_region region true result false divergence x0 x1 c.1 c.2.1 c.2.2 with
            | .inl err => .inl err
            | .inr t =>
              let (entropy,clock,files,output) := mocks
              let sources : W := (if entropy != none then 8 else 0) ||| (if clock != none then 16 else 0)
              let io : W := (if (0 : W).slt (countKeys files) then 68 else 0) |||
                            (if (0 : W).slt (countKeys output) then 32 else 0)
              let allowed := effects ||| (if test then sources ||| io else 0)
              if (t.1 &&& (allowed ^^^ 127)) == 0 then .inr (t.2.1,t.2.2.1)
              else .inl "E_EFFECT: body uses undeclared effect")))
"""
DEFS = """
abbrev Entry := W × List W
abbrev Types := List Entry × (Entry → Option W)
abbrev Pool := List Entry × (Entry → Option W) × (W → Option W)
abbrev Inst := W × W × W × W × W × String × Octets × W × String × Octets × List (W × W)
abbrev Block := List W × Bool × Option (W × W) × Option (W × W) × List Inst ×
  (W × (W × W) × List (W × List (W × W)) × String)
def opEq : BEq Inst := inferInstance
attribute [local instance] opEq
def blockEq : BEq Block := inferInstance
attribute [local instance] blockEq
abbrev Region := Option (List Block)
abbrev Decl := Octets × Option String × W × List W × W × W × List Octets × Region × Region ×
  Region × Region × (Option (List W) × Option (List W) × (String → Option Octets) × (String → Option Octets))
"""

EMPTY = '(tup "" (list_new Index) (map_new Bytes Node) (map_new S Bytes) (list_new (* Bytes Bytes)))'
ONE = EMPTY.replace('(map_new Bytes Node)', f'(map_put (map_new Bytes Node) b"01" {NODE})')
SPEC = {
    "hash.verify_module_hashes": (IDENTITY, ONE, '(err (+ S U) "E_NODE_HASH_MISMATCH: standalone node hash mismatch")',
                                  (21, 2, "wrong digest")),
    "check.check_module": (MODULE, ONE, '(err (+ S S) "E_BODY: declaration has no body region")',
                           (88, 5, True)),
    "check.check_node": (NODE_RULE, f'{EMPTY} {NODE} true (list_new Index) (map_new Index I)',
                         '''(err (+ S (* [Index] {Index I})) "E_DIVERGE: recursive function requires 'dec' or 'diverge'")''',
                         (30, 2, "lost divergence")),
}


def kernel_test(root, nodes):
    return indexed_equations(root, nodes, SPEC, "ModuleChecks", DEFS)


def check_module_checks(cli, guest, root, module, lean, closure):
    return check_suite(cli, guest, root, module, lean, SPEC, PINS, kernel_test, "modulechecks", __file__, closure)
