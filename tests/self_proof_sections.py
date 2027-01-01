"""Wire regions, mock sections, and canonical mock bytes in the inspected guest."""
from self_proof_assembly import BODY
from self_proof_dispatch import check_suite
from self_proof_modules import indexed_equations

PINS = {
    "bf.mocks_bytes": "f43a3dd16c69faea6ec897fdaad187824b2b7f50f0e87e1b88d63e72d38128b3",
    "hash.mocks_bytes": "63a0272f1b0d63631187853d11f92e1f4c377302f539dc51c031510ec9f9ddef",
    "bf.opt_region_bytes": "25e4de4db3b90976f91d795b5eaf53becf1164c29f6e261b28de0e0ea161bc88",
}


def mock_format(wire):
    # The binary format uses variable-width pool indices. The canonical format
    # uses length-prefixed contents and always includes all four components.
    num = "bin_uleb128" if wire else "bin_u32_le"
    encode = ("num (ir_map_str_i64_get x1 name) ++ num (ir_map_bytes_i64_get x2 bytes)" if wire else
              "bin_len_u32_bytes (encodeUtf8 name) ++ bin_len_u32_bytes bytes")
    absent = ("if (clock == none && rand == none) && (countKeys fs == 0 && countKeys net == 0) then [0] else "
              if wire else "")
    prefix = "1 :: " if wire else ""
    return f"""
  let (clock,rand,fs,net) := x0
  let num := {num}
  let numbers := fun (items : Option (List W)) (next : Octets → Octets) =>
    match items with
    | none => next [0]
    | some xs => required (S := Octets) (sizeW xs)
        (fun i acc => .inr (acc ++ bin_i64_le (sha256_word_u xs i))) (fun _ data => next data)
        0 (1 :: num (sizeW xs))
  let blobs := fun (m : String → Option Octets) (next : Octets → Octets) =>
    let names := aliasKeys m
    required (S := Octets) (sizeW names)
      (fun i acc => let name := ir_str_u names i
                    match m name with
                    | none => .inr acc
                    | some bytes => .inr (acc ++ ({encode})))
      (fun _ data => next data) 0 (num (sizeW names))
  {absent}numbers clock fun a => numbers rand fun b => blobs fs fun c => blobs net fun d =>
    {prefix}((a ++ b) ++ (c ++ d))
"""


REGION = """
  let leb := bin_uleb128
  let extra := fun (flag bit : W) (item : Option (W × W)) (k : W → Octets → Sum Octets Octets) =>
    match item with
    | none => k flag []
    | some op => k (flag ||| bit) (bf_operand_bytes op)
  match x0 with
  | none => [0]
  | some region =>
    let blocks := ir_canonicalize_region region
    required (S := Octets) (sizeW blocks) (fun i state =>
      let (params,loop,inv,dec,ins,term) := ir_block_u blocks i
      required (S := Octets) (sizeW params) (fun j bytes =>
          .inr (bytes ++ leb (ir_map_i64_i64_get x1 (sha256_word_u params j)))) (fun _ types =>
        extra (if loop then 1 else 0) 2 inv fun flags a => extra flags 4 dec fun tags b =>
          let first := types ++ bin_u8 tags ++ (a ++ b ++ leb (sizeW ins))
          required (S := Octets) (sizeW ins) (fun k acc =>
            .inr (acc ++ bf_inst_bytes (ir_inst_u ins k) x1 x2 x3)) (fun _ encoded =>
              let (tag,op,targets,message) := term
              let prefixBytes := bin_u8 tag
              let done := fun data => Sum.inr (α := Octets) (encoded ++ data)
              let append := fun (s : Octets) j =>
                let target := ir_brt_u targets j
                s ++ leb target.1 ++ bf_operands_bytes target.2
              let withOp := prefixBytes ++ bf_operand_bytes op
              if tag == 0 then done withOp else if tag == 1 then done (append prefixBytes 0)
              else if tag == 2 then done (append (append withOp 0) 1)
              else if tag == 3 then
                required (S := Octets) (sizeW targets) (fun j bytes =>
                  let t := ir_brt_u targets j
                  .inr (bytes ++ (leb t.1 ++ bf_operands_bytes t.2))) (fun _ data => done data)
                  0 (withOp ++ leb (sizeW targets))
              else done (prefixBytes ++ leb (ir_map_str_i64_get x2 message)))
            0 first)
        0 (state ++ leb (sizeW params)))
      (fun _ bytes => bytes) 0 (1 :: leb (sizeW blocks))
"""

MOCK = '(tup (some (+ U [I]) (list I 1)) (none (+ U [I])) (map_new S Bytes) (map_new S Bytes))'
SPEC = {
    "bf.mocks_bytes": (mock_format(True), f'{MOCK} (map_new S I) (map_new Bytes I)',
                       'b"010101' + "01" + "00" * 10 + '"', (19, 2, "00")),
    "hash.mocks_bytes": (mock_format(False), MOCK,
                         'b"0101000000' + "01" + "00" * 16 + '"', (4, 2, "00")),
    "bf.opt_region_bytes": (REGION, f'{BODY} (map_new I I) (map_new S I) (map_new Bytes I)',
                             'b"0101000000000400"', (3, 2, "00")),
}


def kernel_test(root, nodes):
    return indexed_equations(root, nodes, SPEC, "Sections")


def check_sections(cli, guest, root, module, lean, closure):
    return check_suite(cli, guest, root, module, lean, SPEC, PINS, kernel_test, "sections", __file__, closure)
