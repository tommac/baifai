"""The complete v3 module layout and pool-building equations over pure callees."""
from self_proof_dispatch import MOCK, check_suite
from self_proof_modules import indexed_equations, sample
from self_proof_pipeline import BINARY

PINS = {
    "bf.collect_region_pools": "308f0a924c83aab30215d8a2aa9d711d70cb55cbea5f0a80258387f88dfa08a5",
    "bf.encode_module": "0556c641ef49d98cb0c1e7a260940f892f0fa69701664bc3fd9fcf9993ec1ca7",
}

LAYOUT = """
abbrev TypeList := List (W × List W)
abbrev TypeRefs := W → Option W
abbrev TypeTables := TypeList × TypeRefs
abbrev TextRefs := String → Option W
abbrev BlobRefs := Octets → Option W
abbrev Constants := TextRefs × BlobRefs
abbrev Pools := TypeList × TypeRefs × TextRefs × BlobRefs × Bool
"""

POOL_EQUATION = """
  match x1 with
  | none => x2
  | some blocks =>
    required (S := Pools) (sizeW blocks) (fun i initial =>
      let b := ir_block_u blocks i
      let params := b.1
      let ins := b.2.2.2.2.1
      let term := b.2.2.2.2.2
      required (S := TypeTables) (sizeW params) (fun j types =>
        let t := bf_intern_type x0 (sha256_word_u params j) types.1 types.2
        .inr t.2) (fun _ paramTypes =>
        required (S := Pools) (sizeW ins) (fun j p =>
          let (_,op,_,a,b',s,y,_,_,_,_) := ir_inst_u ins j
          let text := if op == 1 then putMap p.2.2.1 s 1 else p.2.2.1
          let data := if op == 2 then putMap p.2.2.2.1 y 1 else p.2.2.2.1
          let partialFlag := p.2.2.2.2 || op == 127
          if (op == 50 || op == 80) || (op == 81 || (op == 86 || op == 127)) then
            let first := bf_intern_type x0 a p.1 p.2.1
            if op == 86 then
              let second := bf_intern_type x0 b' first.2.1 first.2.2
              .inr (second.2.1, second.2.2, text, data, partialFlag)
            else .inr (first.2.1, first.2.2, text, data, partialFlag)
          else .inr (p.1,p.2.1,text,data,partialFlag)) (fun _ p =>
          let text := if term.1 == 4 then putMap p.2.2.1 term.2.2.2 1 else p.2.2.1
          .inr (p.1,p.2.1,text,p.2.2.2.1,p.2.2.2.2))
          0 (paramTypes.1,paramTypes.2,initial.2.2))
        0 (initial.1,initial.2.1))
      (fun _ final => final) 0 x2
"""

MODULE_EQUATION = """
  let (name,types,nodes,aliases,certs) := x0
  let names := aliasKeys aliases
  let ids := nodeKeys nodes
  let leb := bin_uleb128
  let listSize := fun (l : List W) => leb (sizeW l)
  let remember := fun (s : String) (b : Octets) (p : Constants) => (putMap p.1 s 1,putMap p.2 b 1)
  let addNode := fun (i : W) (p : Pools) =>
    match nodes (ir_bytes_u ids i) with
    | none => Sum.inr (α := Octets) p
    | some n =>
      let (_,_,_,args,out,_,_,a,b,c,d,mocks) := n
      let fs := mocks.2.2.1
      let net := mocks.2.2.2
      let files := aliasKeys fs
      let urls := aliasKeys net
      required (S := TypeTables) (sizeW args) (fun j state =>
        let ty := bf_intern_type types (sha256_word_u args j) state.1 state.2
        .inr ty.2) (fun _ inputs =>
        let result := bf_intern_type types out inputs.1 inputs.2
        let collect := bf_collect_region_pools types
        let init : Pools := (result.2.1, result.2.2, p.2.2)
        let body := collect d (collect c (collect b (collect a init)))
        required (S := Constants) (sizeW files) (fun j state =>
          let file := ir_str_u files j
          match fs file with | none => .inr state | some data => .inr (remember file data state))
          (fun _ fileState =>
            required (S := Constants) (sizeW urls) (fun j state =>
              let url := ir_str_u urls j
              match net url with | none => .inr state | some data => .inr (remember url data state))
              (fun _ complete => .inr (body.1,body.2.1,complete.1,complete.2,body.2.2.2.2))
              0 fileState)
          0 (body.2.2.1,body.2.2.2.1))
        0 (p.1,p.2.1)
  let emitType := fun (table : TypeList) (i : W) (acc : Octets) =>
    let t := ir_type_entry_u table i
    let tag := bin_u8 t.1
    let start := if t.1 == 16 || t.1 == 17 then tag ++ listSize t.2 else tag
    required (S := Octets) (R := Sum Octets Octets) (sizeW t.2)
      (fun j bytes => .inr (bytes ++ leb (sha256_word_u t.2 j)))
      (fun _ bytes => .inr (acc ++ bytes)) 0 start
  let emitNode := fun (typeIds : TypeRefs) (strings : TextRefs) (blobs : BlobRefs) (i : W) (acc : Octets) =>
    let id := ir_bytes_u ids i
    match nodes id with
    | none => Sum.inr (α := Octets) acc
    | some n =>
      let (_,_,kind,args,out,eff,deps,a,b,c,d,mocks) := n
      let typeRef := fun ty => leb (ir_map_i64_i64_get typeIds ty)
      let region := fun r => bf_opt_region_bytes r typeIds strings blobs
      required (S := Octets) (sizeW args) (fun j data => .inr (data ++ typeRef (sha256_word_u args j)))
        (fun _ signature =>
          required (S := Octets) (sizeW deps) (fun j data => .inr (data ++ ir_bytes_u deps j))
            (fun _ prefixBytes =>
              let body := prefixBytes ++ (region a ++ region b) ++ ((region c ++ region d) ++ bf_mocks_bytes mocks strings blobs)
              .inr (acc ++ (id ++ bin_u32_le (sizeW body) ++ body)))
            0 (signature ++ (typeRef out ++ bin_u8 eff) ++ leb (sizeW deps)))
        0 (bin_u8 kind ++ listSize args)
  let frame := fun (holes hasCert : Bool) (payload : Octets) =>
    let flags : W := (if holes then 1 else 0) ||| (if hasCert then 2 else 0)
    let magic : Octets := [66,65,73,70,65,73,0,2]
    let lengthField := ([0,0] : Octets) ++ bin_u32_le (sizeW payload)
    magic ++ bin_u16_le flags ++ lengthField ++ sha256_digest payload ++ payload
  let addCerts := fun (holes : Bool) (payload : Octets) =>
    let yes := (0 : W).slt (sizeW certs)
    let done := frame holes yes
    if yes then
      required (S := Octets) (sizeW certs) (fun i acc =>
        match readAt certs i with
        | none => .inl (done acc)
        | some cert => .inr (acc ++ (cert.1 ++ bin_raw_bytes cert.2)))
        (fun _ bytes => done bytes) 0 (payload ++ leb (sizeW certs))
    else done payload
  let assemble := fun (p : Pools) =>
    let texts := textKeys p.2.2.1
    let data := blobKeys p.2.2.2.1
    let start := bin_u32_le 2 ++ bin_raw_str name ++ leb (sizeW p.1)
    required (S := Octets) (sizeW p.1) (emitType p.1) (fun _ table =>
      required (S := Octets × TextRefs) (sizeW texts) (fun i state =>
        let s := ir_str_u texts i
        .inr (state.1 ++ bin_raw_str s, putMap state.2 s i)) (fun _ strings =>
        required (S := Octets × BlobRefs) (sizeW data) (fun i state =>
          let blob := ir_bytes_u data i
          .inr (state.1 ++ bin_raw_bytes blob, putMap state.2 blob i)) (fun _ blobs =>
          required (S := Octets) (sizeW ids) (emitNode p.2.1 strings.2 blobs.2) (fun _ encoded =>
            required (S := Octets) (sizeW names) (fun i acc =>
              let alias := ir_str_u names i
              match aliases alias with
              | none => .inr acc
              | some id => .inr (acc ++ (leb (ir_map_str_i64_get strings.2 alias) ++ id)))
              (fun _ bytes => addCerts p.2.2.2.2 bytes) 0 (encoded ++ leb (sizeW names)))
            0 (blobs.1 ++ leb (sizeW ids)))
          0 (strings.1 ++ leb (sizeW data),emptyMap))
        0 (table ++ leb (sizeW texts),emptyMap))
      0 start
  required (S := TextRefs) (sizeW names)
    (fun i acc => .inr (putMap acc (ir_str_u names i) 1))
    (fun _ initial => required (S := Pools) (sizeW ids) addNode (fun _ p => assemble p)
      0 ([],emptyMap,initial,emptyMap,false)) 0 emptyMap
"""

ID = 'b"f2843256ea735e88e1ebdff812b4652380074f87e28e08e4d5c566b413590057"'
BODY = ('(some Region (list Block (tup (list_new I) false (none O<Pair>) (none O<Pair>) '
        '(list_new Inst) (tup 0 (tup 3 0) (list_new Br) ""))))')
EXAMPLE = (f'(tup {ID} (some O<S> "example") 0 (list I 0) 0 0 (list_new Bytes) '
           f'(none Region) (none Region) (none Region) {BODY} {MOCK})')
MODULE = (f'(tup "reader" (list Index (tup 2 (list_new I))) (map_put (map_new Bytes Node) {ID} {EXAMPLE}) '
          f'(map_put (map_new S Bytes) "example" {ID}) (list_new (* Bytes Bytes)))')
POOLS = '(tup (list_new Index) (map_new I I) (map_new S I) (map_new Bytes I) false)'
SPEC = {
    "bf.encode_module": (MODULE_EQUATION, MODULE, f'b"{BINARY}"', (35, 3, 1)),
    "bf.collect_region_pools": (POOL_EQUATION, f'(list_new Index) {sample(1, 0)} {POOLS}',
                                POOLS.replace('(map_new S I)', '(map_put (map_new S I) "" 1)'), (48, 4, 2)),
}


def kernel_test(root, nodes):
    return indexed_equations(root, nodes, SPEC, "Assembly", LAYOUT)


def check_assembly(cli, guest, root, module, lean, closure):
    return check_suite(cli, guest, root, module, lean, SPEC, PINS, kernel_test, "assembly", __file__, closure)
