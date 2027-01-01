"""Check compiler linking order, component numbering, node rewrites and alias errors."""
from self_proof_dispatch import check_suite
from self_proof_modules import indexed_equations
from self_proof_module_checks import DEFS

NAME = "hash.integrate_wire_doc"
PINS = {NAME: "527563964b5d890c9b9f4c13ed34b07551c8a29dc0181c5fdb497851f7f80db5"}
TYPES = DEFS + """
abbrev Edges := List (List W)
abbrev Members := Octets × Option String × W
abbrev Indices := W → Option W
abbrev Resolved := List Octets × List Decl
def withIdentity (key : Octets) (group : List Octets) (node : Decl) : Decl :=
  let (_,name,kind,args,ret,eff,_,dec,pre,post,body,mocks) := node
  (key,name,kind,args,ret,eff,group,dec,pre,post,body,mocks)
"""
FORM = """
  let (name,types,nodes,targets) := x0
  let n := sizeW nodes
  required (S := (String → Option W) × Resolved) n (fun i acc =>
    let node := ir_node_u nodes i
    let add := fun names => (names, acc.2.1 ++ [[]], acc.2.2 ++ [node])
    match node.2.1 with
    | none => .inr (add acc.1)
    | some bind =>
      if (0 : W).sle (ir_map_str_i64_get acc.1 bind) then .inl (.inl "E_DUPLICATE: duplicate bind alias")
      else .inr (add (putMap acc.1 bind i)))
    (fun _ input =>
      let names := input.1
      required (S := Edges) n (fun i graph =>
        let (_,_,_,_,_,_,_,dec,pre,post,body,_) := ir_node_u nodes i
        let collect := hash_collect_region_aliases
        let refs := textKeys (collect body (collect post (collect pre (collect dec emptyMap))))
        required (S := List W) (sizeW refs) (fun j adjacent =>
          let node := ir_map_str_i64_get names (ir_str_u refs j)
          .inr (if (0 : W).sle node then adjacent ++ [node] else adjacent))
          (fun _ edges => .inr (graph ++ [edges])) 0 [])
        (fun _ graph =>
          let components := hash_tarjan_sccs n graph
          required (S := Resolved) (sizeW components) (fun i state =>
            let members := ir_i64list_u components i
            let count := sizeW members
            if count == 1 then
              let id := sha256_word_u members 0
              match hash_resolve_node_regions (ir_node_u nodes id) names emptyMap state.1 false with
              | .inl err => .inl (.inl err)
              | .inr node =>
                let key := hash_standalone_node_id types node
                .inr (ir_set_bytes_u state.1 id key,ir_set_node_u state.2 id (withIdentity key [] node))
            else
              required (S := Indices) count
                (fun j table => .inr (putMap table (sha256_word_u members j) 0))
                (fun _ seed =>
                  required (S := Members → Option W) count (fun j ordering =>
                    let id := sha256_word_u members j
                    let original := ir_node_u nodes id
                    match hash_resolve_node_regions original names seed state.1 true with
                    | .inl err => .inl (.inl (.inl err))
                    | .inr node =>
                      let key := (hash_canonical_node_bytes types node,original.2.1,id)
                      .inr (putMap ordering key id))
                    (fun _ ordering =>
                      match hash_refine_scc types nodes names state.1 (memberKeys ordering) with
                      | .inl err => .inl (.inl err)
                      | .inr keys =>
                        required (S := List W × Indices) count (fun j numbered =>
                          match readAt keys j with
                          | none => .inl (.inl (.inl "E_INTERNAL: scc key"))
                          | some key => .inr (numbered.1 ++ [key.2.2],putMap numbered.2 key.2.2 j))
                          (fun _ numbered =>
                            required (S := List Decl) count (fun j rev =>
                              let member := ir_node_u nodes (sha256_word_u numbered.1 j)
                              match hash_resolve_node_regions member names numbered.2 state.1 false with
                              | .inl err => .inl (.inl (.inl err))
                              | .inr node => .inr (rev ++ [node]))
                              (fun _ resolved =>
                                let hashes := hash_scc_node_ids types resolved
                                required (S := Resolved) count (fun j table =>
                                  let pos := sha256_word_u numbered.1 j
                                  let key := ir_bytes_u hashes j
                                  let node := withIdentity key hashes (ir_node_u resolved j)
                                  .inr (ir_set_bytes_u table.1 pos key, ir_set_node_u table.2 pos node))
                                  (fun _ result => .inr result) 0 state)
                              0 [])
                          0 ([],emptyMap))
                    0 emptyMap)
                0 emptyMap)
            (fun _ result =>
              required (S := (Octets → Option Decl) × (String → Option Octets)) n (fun i table =>
                let node := ir_node_u result.2 i
                let allNodes := putMap table.1 node.1 node
                match node.2.1 with
                | none => .inr (allNodes,table.2)
                | some bind => .inr (allNodes,putMap table.2 bind node.1))
                (fun _ table =>
                  let refs := aliasKeys targets
                  required (S := String → Option Octets) (sizeW refs) (fun i bindings =>
                    let alias := ir_str_u refs i
                    match targets alias with
                    | none => .inl (.inl "E_WIRE: alias target")
                    | some text =>
                      match wire_parse_call_target_str text with
                      | .inl err => .inl (.inl err)
                      | .inr target =>
                        if target.1 == 3 then
                          match bindings target.2.1 with
                          | none => .inl (.inl "E_NAME: unknown '@alias' in aliases")
                          | some key => .inr (putMap bindings alias key)
                        else
                          match table.1 target.2.2 with
                          | none => .inl (.inl "E_NAME: alias references missing NodeId")
                          | some _ => .inr (putMap bindings alias target.2.2))
                    (fun _ aliases => .inr (name,types,table.1,aliases,[])) 0 table.2)
                0 (emptyMap,emptyMap))
            0 input.2)
        0 [])
    0 (emptyMap,[],[])
"""

SPEC = {NAME: (FORM,
    '(tup "m" (list_new Index) (list_new Node) (map_put (map_new S S) "a" "@x"))',
    '''(err (+ S (* S [Index] {Bytes Node} {S Bytes} [(* Bytes Bytes)])) "E_NAME: unknown '@alias' in aliases")''',
    (212, 2, "invalid alias"))}


def kernel_test(root, nodes):
    return indexed_equations(root, nodes, SPEC, "Integration", TYPES)


def check_integrate(cli, guest, root, module, lean, closure):
    return check_suite(cli, guest, root, module, lean, SPEC, PINS, kernel_test, "integrate", __file__, closure)
