"""One-step equations for recursive type tables and nested region passes.

Recursive equations are modular. They quantify over child results, and the
strict closure separately checks that each actual child has a smaller rank.
"""
from self_proof_dispatch import check_suite
from self_proof_modules import indexed_equations, sample

PINS = {
    "hash.ty_bytes": "5c06abe28e3bb1f6230899c47653b552c904d7af0ad8b2f137694fff8d273026",
    "bf.intern_type": "1d665d62fc7a453736cc0496007339bf5c030d63ef7ab16aff2c7e034eece4a5",
    "ir.canonicalize_region": "51fceb261a571eecbbdfccbe36e7c5052f1944f4e9a466689ceb37e73b2bc4a3",
    "hash.resolve_opt_region": "778ad16d34221e4506d54632892c42b83a58a705bdf901ede1b1e9112b1ccb64",
}

DEFS = """
abbrev Entry := W × List W
abbrev Tbl := W → Option W
abbrev Pair := W × W
abbrev Inst := W × W × W × W × W × String × Octets × W × String × Octets × List Pair
abbrev Block := List W × Bool × Option Pair × Option Pair × List Inst ×
  (W × Pair × List (W × List Pair) × String)
"""

ENCODE = """
  let (tag, args) := ir_type_entry_u x0 x1
  let count := sizeW args
  let prefixBytes := bin_u8 tag
  if tag.sle 4 then prefixBytes else
  required (S := Octets) count (fun i acc =>
    let child := sha256_word_u args i
    if (0 : W).sle child && child.slt x1 then
      .inr (acc ++ again x0 child)
    else .inr (acc ++ [0]))
    (fun _ acc => acc) 0
    (if tag.sle 17 then prefixBytes ++ bin_u32_le count else prefixBytes)
"""

INTERN = """
  let known := ir_map_i64_i64_get x3 x1
  if (0 : W).sle known then (known,x2,x3) else
  let (tag,args) := ir_type_entry_u x0 x1
  required (S := List W × List Entry × Tbl) (sizeW args)
    (fun i s =>
      let child := sha256_word_u args i
      let record := fun (r : W × List Entry × Tbl) => (s.1 ++ [r.1],r.2.1,r.2.2)
      if (0 : W).sle child && child.slt x1 then
        .inr (record (again x0 child s.2.1 s.2.2))
      else .inr (record (0,s.2.1,s.2.2)))
    (fun _ s =>
      let idx := sizeW s.2.1
      (idx,s.2.1 ++ [(tag,s.1)],putMap s.2.2 x1 idx))
    0 ([],x2,x3)
"""

CANONICAL = """
  let n := sizeW x0
  required (S := Tbl × W) n (fun i s =>
    let ins := (ir_block_u x0 i).2.2.2.2.1
    required (S := Tbl × W) (sizeW ins) (fun j t =>
      let old := (ir_inst_u ins j).1
      if (0 : W).sle (ir_map_i64_i64_get t.1 old) then .inl (.inl x0)
      else .inr (putMap t.1 old t.2, t.2+1)) (fun _ t => .inr t) 0 s)
    (fun _ renumber =>
      let ids := renumber.1
      required (S := List Block × Bool) n (fun i buildings =>
        let (params,loopFlag,inv,dec,ins,term) := ir_block_u x0 i
        let guard := ir_remap_opt_op inv ids
        let rank := ir_remap_opt_op dec ids
        required (S := List Inst × Bool) (sizeW ins) (fun j out =>
          let (old,opcode,a,b,c,d,e,f,g,h,ops) := ir_inst_u ins j
          let new := ir_map_i64_i64_get ids old
          let operands := ir_remap_ops ops ids
          .inr (out.1 ++ [(new,opcode,a,b,c,d,e,f,g,h,operands.1)],out.2 && operands.2))
          (fun _ out =>
            let tail := ir_remap_term term ids
            .inr (buildings.1 ++ [(params,loopFlag,guard.1,rank.1,out.1,tail.1)],out.2 && tail.2))
          0 ([],buildings.2 && (guard.2 && rank.2)))
        (fun _ result => if result.2 then result.1 else x0) 0 ([],true))
    0 (emptyMap,0)
"""

RESOLVE = """
  match x0 with
  | none => .inr none
  | some blocks =>
    required (S := List Block) (sizeW blocks) (fun i out =>
      let (params,loopFlag,inv,dec,ins,term) := ir_block_u blocks i
      required (S := List Inst) (sizeW ins) (fun j row =>
        let inst := ir_inst_u ins j
        let (dst,opcode,index,_,_,_,_,kind,name,blob,ops) := inst
        let add := fun (id tag : W) (payload : Octets) =>
          row ++ [(dst,opcode,id,0,0,"",[],tag,"",payload,ops)]
        if opcode == 96 then
          if kind == 3 then
            if x1 == some name then .inr (add 0 1 [])
            else
              let ref := ir_map_str_i64_get x2 name
              if (0 : W).sle ref then
                let localId := ir_map_i64_i64_get x3 ref
                if (0 : W).sle localId then .inr (add localId 2 [])
                else .inr (add 0 0 (ir_bytes_u x4 ref))
              else .inl (.inl (.inl "E_NAME: unknown function alias"))
          else .inr (add (if kind == 2 && x5 then 0 else index) kind blob)
        else .inr (row ++ [inst]))
        (fun _ row => .inr (out ++ [(params,loopFlag,inv,dec,row,term)])) 0 [])
      (fun _ out => .inr (some (ir_canonicalize_region out))) 0 []
"""

EXAMPLE = "(list Index (tup 2 (list_new I)) (tup 16 (list I 0 1))) 1"
BLOCKS = sample(96, 3)[len("(some Region "):-1]
SPEC = {
    "hash.ty_bytes": (ENCODE, EXAMPLE, 'b"10020000000200"', (7, 3, 15)),
    "bf.intern_type": (INTERN, EXAMPLE + ' (list_new Index) (map_new I I)',
                       '(tup 1 (list Index (tup 2 (list_new I)) (tup 16 (list I 0 0))) '
                       '(map_put (map_put (map_new I I) 0 0) 1 1))', (24, 2, 2)),
    "ir.canonicalize_region": (CANONICAL, BLOCKS, BLOCKS.replace("(tup 8 ", "(tup 0 "), (31, 2, False)),
    "hash.resolve_opt_region": (RESOLVE, sample(96, 3) + ' (none O<S>) (map_new S I) '
                               '(map_new I I) (list_new Bytes) false',
                               '(err (+ S Region) "E_NAME: unknown function alias")', (58, 2, "lost")),
}


def kernel_test(root, nodes):
    return indexed_equations(root, nodes, SPEC, "CompilerTypes", DEFS)


def check_compiler_types(cli, guest, root, module, lean, closure):
    return check_suite(cli, guest, root, module, lean, SPEC, PINS, kernel_test, "ctypes", __file__, closure)
