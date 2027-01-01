"""Exact ordered region read including all five terminators and error propagation."""
from self_proof_dispatch import check_suite
from self_proof_modules import indexed_equations

NAME = "bf.decode_opt_region"
PINS = {NAME: "5e0ef908bae17b29d5f72ad5349f0860aaccf8b38555d9157bb8ff43ddc2e994"}
DEFS = """
abbrev Pair := W × W
abbrev Br := W × List Pair
abbrev Term := W × Pair × List Br × String
abbrev Inst := W × W × W × W × W × String × Octets × W × String × Octets × List Pair
abbrev Block := List W × Bool × Option Pair × Option Pair × List Inst × Term
abbrev Region := Option (List Block)
abbrev BlockState := List Block × W
abbrev Reply := Sum (Sum String (Region × W)) BlockState
"""

FORM = """
  match bin_read_u8 x0 x1 with
  | .inl err => .inl err
  | .inr tag =>
    if tag.1 == 0 then .inr (none,tag.2)
    else if tag.1 == 1 then
      match bin_read_uleb128 x0 tag.2 with
      | .inl err => .inl err
      | .inr count =>
        required (S := BlockState) count.1 (fun _ blocks =>
          let fail := fun err => (Sum.inl (Sum.inl err) : Reply)
          match bin_read_uleb128 x0 blocks.2 with
          | .inl err => fail err
          | .inr nargs =>
            required (S := List W × W) nargs.1 (fun _ params =>
              match bf_read_type_ref x2 x0 params.2 with
              | .inl err => .inl (fail err)
              | .inr ty => .inr (params.1 ++ [ty.1],ty.2))
              (fun _ params =>
                match bin_read_u8 x0 params.2 with
                | .inl err => fail err
                | .inr flags =>
                  if (flags.1 &&& 248) != 0 then fail "E_MODULE_DECODE: unknown block flags" else
                  let optional := fun (bit : W) (p : W) (next : Option Pair → W → Reply) =>
                    if (flags.1 &&& bit) != 0 then
                      match bf_decode_operand x0 p with
                      | .inl err => fail err
                      | .inr op => next (some op.1) op.2
                    else next none p
                  optional 2 flags.2 (fun inv q => optional 4 q (fun rank r =>
                    match bin_read_uleb128 x0 r with
                    | .inl err => fail err
                    | .inr n =>
                      required (S := List Inst × W) n.1 (fun _ ins =>
                        match bf_decode_inst x0 ins.2 x2 x3 x4 x5 with
                        | .inl err => .inl (fail err)
                        | .inr inst => .inr (ins.1 ++ [inst.1],inst.2))
                        (fun _ ins =>
                          let finish := fun (term : Term) (pos : W) =>
                            (Sum.inr (blocks.1 ++ [(params.1,(flags.1 &&& 1) != 0,inv,rank,ins.1,term)],pos) : Reply)
                          match bin_read_u8 x0 ins.2 with
                          | .inl err => fail err
                          | .inr kind =>
                            let atOperand := fun (k : Pair → W → Reply) =>
                              match bf_decode_operand x0 kind.2 with
                              | .inl err => fail err
                              | .inr arg => k arg.1 arg.2
                            let branch := fun (pos : W) (k : Br → W → Reply) =>
                              match bf_decode_branch_target x0 pos with
                              | .inl err => fail err
                              | .inr dest => k dest.1 dest.2
                            if kind.1 == 0 then atOperand (fun v => finish (0,v,[],""))
                            else if kind.1 == 1 then branch kind.2 (fun b => finish (1,(0,0),[b],""))
                            else if kind.1 == 2 then atOperand (fun v p =>
                              branch p (fun yes a => branch a (fun no => finish (2,v,[yes,no],""))))
                            else if kind.1 == 3 then atOperand (fun v p =>
                              match bin_read_uleb128 x0 p with
                              | .inl err => fail err
                              | .inr cases =>
                                required (S := List Br × W) cases.1 (fun _ arms =>
                                  match bf_decode_branch_target x0 arms.2 with
                                  | .inl err => .inl (fail err)
                                  | .inr b => .inr (arms.1 ++ [b.1],b.2))
                                  (fun _ arms => finish (3,v,arms.1,"") arms.2) 0 ([],cases.2))
                            else if kind.1 == 4 then
                              match bin_read_uleb128 x0 kind.2 with
                              | .inl err => fail err
                              | .inr idx =>
                                match readAt x3 idx.1 with
                                | none => fail "E_MODULE_DECODE: out-of-bounds trap StrIdx"
                                | some message => finish (4,(0,0),[],message) idx.2
                            else fail "E_MODULE_DECODE: unknown terminator tag")
                        0 ([],n.2))))
              0 ([],nargs.2))
          (fun _ blocks => .inr (some blocks.1,blocks.2)) 0 ([],count.2)
    else .inl "E_MODULE_DECODE: invalid opt_region tag"
"""
SPEC = {NAME: (FORM, 'b"01010000000400" 0 (list_new I) (list S "trap") (list_new Bytes) (map_new I I)',
               '(ok (+ S (* Region I)) (tup (some Region (list Block (tup (list_new I) false (none O<Pair>) '
               '(none O<Pair>) (list_new Inst) (tup 4 (tup 0 0) (list_new Br) "trap")))) 7))', (146, 3, 5))}


def kernel_test(root, nodes):
    return indexed_equations(root, nodes, SPEC, "RegionReader", DEFS)


def check_region_reader(cli, guest, root, module, lean, closure):
    return check_suite(cli, guest, root, module, lean, SPEC, PINS, kernel_test, "regions", __file__, closure)
