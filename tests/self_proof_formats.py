"""Independent result equations for instruction, node and wire formats."""
from self_proof_dispatch import NODE, check_suite
from self_proof_traversals import check_equations

# Both encoders cover all signed tags. A known record has a field-specific
# encoding. The default branch concatenates operands without a count prefix.
LAYOUT = (
    'let start := num reg ++ bin_u8 opcode; let arg := encOp (ir_op_u args 0); '
    'if opcode == 1 then start ++ textBytes else if opcode == 2 then start ++ dataBytes else '
    'if opcode == 48 then start ++ encArgs args else if opcode == 49 then start ++ num slot ++ arg else '
    'if opcode == 50 then start ++ num slot ++ ty a ++ arg else '
    'if opcode == 80 then start ++ ty a else if opcode == 81 then start ++ ty a ++ encArgs args else '
    'if opcode == 86 then start ++ ty a ++ ty b else if opcode == 96 then '
    'let ref := if kind == 0 then 0 :: id else if kind == 1 then [1] else 2 :: num slot; '
    'start ++ ref ++ encArgs args else '
    'if opcode == 127 then start ++ num slot ++ ty a ++ encArgs args else '
    'required (sizeW args) (fun i acc => .inr (acc ++ encOp (ir_op_u args i))) (fun _ acc => acc) 0 start'
)
INST = '(tup 7 3 0 0 0 "" b"" 0 "" b"" (list Pair (tup 0 0)))'
JS = '(list J (tup 4 0 "" (list I 1 2 3) (map_new S I)) (tup 3 0 "match" (list_new I) (map_new S I)) (tup 2 4 "" (list_new I) (map_new S I)) (tup 4 0 "" (list_new I) (map_new S I)))'
SPEC = {
    "hash.inst_bytes": (
        'let (reg,opcode,slot,a,b,text,data,kind,_,id,args) := x1; '
        'let num := bin_u32_le; let encOp := hash_operand_bytes; let encArgs := hash_operands_bytes; '
        'let textBytes := bin_len_u32_bytes (encodeUtf8 text); let dataBytes := bin_len_u32_bytes data; '
        'let ty := hash_ty_bytes x0; ' + LAYOUT,
        f'(list_new Index) {INST}', 'b"070000000300"', (11, 3, 4), (21, "%71")),
    "bf.inst_bytes": (
        'let (reg,opcode,slot,a,b,text,data,kind,_,id,args) := x0; '
        'let num := bin_uleb128; let encOp := bf_operand_bytes; let encArgs := bf_operands_bytes; '
        'let textBytes := num (ir_map_str_i64_get x2 text); let dataBytes := num (ir_map_bytes_i64_get x3 data); '
        'let ty := fun t => num (ir_map_i64_i64_get x1 t); ' + LAYOUT,
        f'{INST} (map_new I I) (map_new S I) (map_new Bytes I)', 'b"070300"', (10, 3, 4), (21, "%78")),
    "hash.canonical_node_bytes": (
        'let (_,_,k,args,out,eff,_,r0,r1,r2,r3,mocks) := x1; '
        'let magic : Octets := [66,65,73,70,65,73,50,58,83,84,82,85,67,84,0]; '
        'let ty := hash_ty_bytes x0; let region := hash_opt_region_bytes x0; '
        'let headBytes := magic ++ bin_u8 k ++ bin_u32_le (sizeW args); '
        'required (sizeW args) (fun i acc => .inr (acc ++ ty (sha256_word_u args i))) '
        '(fun _ acc => acc ++ (ty out ++ bin_u8 eff) ++ ((region r0 ++ region r1) ++ (region r2 ++ region r3)) '
        '++ hash_mocks_bytes mocks) 0 headBytes',
        f'(list_new Index) {NODE}', 'b"424149464149323a5354525543540002' + "00" * 20 + '"', (2, 3, 1), (1, "%4")),
    "hash.term_bytes": (
        'let (tag,op,targets,msg) := x0; let start := bin_u8 tag; let payload := hash_operand_bytes op; '
        'let target := ir_brt_u targets; let append := fun (acc : Octets) i => '
        'acc ++ bin_u32_le (target i).1 ++ hash_operands_bytes (target i).2; '
        'if tag == 0 then start ++ payload else if tag == 1 then append start 0 else '
        'if tag == 2 then append (append (start ++ payload) 0) 1 else if tag == 3 then '
        'required (sizeW targets) (fun i acc => .inr (acc ++ (bin_u32_le (target i).1 ++ hash_operands_bytes (target i).2))) '
        '(fun _ acc => acc) 0 (start ++ payload ++ bin_u32_le (sizeW targets)) else '
        'start ++ bin_len_u32_bytes (encodeUtf8 msg)',
        '(tup 3 (tup 0 0) (list Br (tup 5 (list_new Pair))) "")',
        'b"0300010000000500000000000000"', (48, 3, 4), (9, "%34")),
    "wire.parse_terminator": (
        'let n := json_node_u x0 x1; let fields := n.2.2.2.1; let len := sizeW fields; '
        'let field := sha256_word_u fields; let op := wire_parse_operand x0 (field 1); '
        'let target := fun i => wire_parse_branch_target x0 (field i); '
        'if n.1 == 4 && (1 : W).sle len then let tag := (json_node_u x0 (field 0)).2.2.1; '
        'if tag == "ret" then (if len == 1 then .inr (0,(0,0),[],"") else if len == 2 then '
        '(match op with | .inl e => .inl e | .inr a => .inr (0,a,[],"")) else .inl "E_WIRE: ret expects at most 1 operand") '
        'else if tag == "jmp" then (if len == 2 then (match target 1 with | .inl e => .inl e '
        '| .inr dst => .inr (1,(0,0),[dst],"")) else .inl "E_WIRE: jmp expects target") '
        'else if tag == "br" then (if len == 4 then (match op with | .inl e => .inl e | .inr a => '
        '(match target 2 with | .inl e => .inl e | .inr yes => (match target 3 with | .inl e => .inl e '
        '| .inr no => .inr (2,a,[yes,no],"")))) else .inl "E_WIRE: br expects cond, then, else") '
        'else if tag == "match" then (if len == 3 then (match op with | .inl e => .inl e | .inr a => '
        'let arms := (json_node_u x0 (field 2)).2.2.2.1; required (sizeW arms) (fun i acc => '
        'match wire_parse_branch_target x0 (sha256_word_u arms i) with | .inl e => .inl (.inl e) '
        '| .inr dst => .inr (acc ++ [dst])) (fun _ acc => .inr (3,a,acc,"")) 0 []) '
        'else .inl "E_WIRE: match expects scrutinee and arms") else if tag == "trap" then '
        '(if (2 : W).sle len then .inr (4,(0,0),[],(json_node_u x0 (field 1)).2.2.1) '
        'else .inr (4,(0,0),[],"unreachable")) else .inl "E_WIRE: unknown terminator" '
        'else .inl "E_WIRE: terminator must be non-empty array"',
        f'{JS} 0', '(ok (+ S Term) (tup 3 (tup 2 4) (list_new Br) ""))', (80, 2, 2), (33, "%75")),
    "wire.parse_blob_map_opt": (
        'match x1 x2 with | none => .inr emptyMap | some j => let n := json_node_u x0 j; '
        'if n.1 == 0 then .inr emptyMap else if n.1 == 5 then let obj := n.2.2.2.2; let names := keys obj; '
        'required (sizeW names) (fun i m => match readAt names i with | none => .inl (.inl "E_WIRE: map key oob") '
        '| some key => (match obj key with | none => .inl (.inl "E_WIRE: map val oob") | some id => '
        'let v := json_node_u x0 id; let s := v.2.2.1; let bytes := encodeUtf8 s; '
        'if v.1 == 3 then (if bin_slice_u bytes 0 4 == ([104,101,120,58] : Octets) then '
        '(match sliceText s 4 (sizeW bytes) with | none => .inl (.inl "E_WIRE: hex slice") | some code => '
        '(match bin_hex_to_bytes code with | .inl e => .inl (.inl e) | .inr bs => .inr (putMap m key bs))) '
        'else .inr (putMap m key bytes)) else .inl (.inl "E_WIRE: mock blob must be a string"))) '
        '(fun _ m => .inr m) 0 emptyMap else .inl "E_WIRE: mock blob map must be an object"',
        '(list J (tup 5 0 "" (list_new I) (map_put (map_new S I) "x" 1)) '
        '(tup 3 0 "hex:41" (list_new I) (map_new S I))) (map_put (map_new S I) "fs" 0) "fs"',
        '(ok (+ S {S Bytes}) (map_put (map_new S Bytes) "x" b"41"))', (45, 2, "686578"), (5, "%39")),
    "wire.parse_call_target_str": (
        'let bytes := encodeUtf8 x0; let len := sizeW bytes; let first := bin_byte_u bytes 0; '
        'if x0 == "@self" then .inr (1,"",[]) else if first == 64 then (if (1 : W).slt len then '
        '(match sliceText x0 1 len with | none => .inl "E_WIRE: bad alias slice" | some s => .inr (3,s,[])) '
        '''else .inl "E_WIRE: empty '@alias'") else if first == 35 then (if len == 65 then '''
        '(match sliceText x0 1 65 with | none => .inl "E_WIRE: bad hash slice" | some text => '
        '(match bin_hex_to_bytes text with | .inl e => .inl e | .inr id => .inr (0,"",id))) '
        '''else .inl "E_WIRE: '#hash' must be 64 hex chars") else if len == 64 then '''
        '(match bin_hex_to_bytes x0 with | .inl _ => .inr (3,x0,[]) | .inr id => .inr (0,"",id)) '
        'else .inr (3,x0,[])',
        '"@foo"', '(ok (+ S (* I S Bytes)) (tup 3 "foo" b""))', (12, 3, 0), None),
}

PINS = {
    "bf.inst_bytes": "444ee83c9c34d084e20794df4f14570e6d8eb51f5fe39529e1e8dde2d3eb6962",
    "hash.canonical_node_bytes": "b2e914e0b1fa6374ceebcef597595f1803350be9f7ce4ef6ddab6974f0c05721",
    "hash.inst_bytes": "4b38932538fb766353dec2a90a3b50a28ec129c101e02c8778171c2d426fe46e",
    "hash.term_bytes": "617a4932b3d14d5d20e39863b2339521358f24dc979db73981eb828e9737e4fc",
    "wire.parse_blob_map_opt": "5f7fb34d935431b2a6599ad17da1fe8706a4f3d10229e832917bbda10fe6f8a0",
    "wire.parse_call_target_str": "7d72643b14ea9371e56ce87a12e130131abbacb153da1344fb49e0d37690e2bd",
    "wire.parse_terminator": "fccc6054aff1bdbc1cadc1b360209461364979a0ece7ac4b54878939d88a9754",
}


def kernel_test(root, nodes):
    slice_op = ("sliceText", "String → W → W → Option String")
    extra = {"wire.parse_blob_map_opt": [("keys", "(String → Option W) → List String"), slice_op],
             "wire.parse_call_target_str": [slice_op]}
    return check_equations(root, nodes, SPEC, "Formats", extra)


def check_formats(cli, guest, root, module, lean):
    return check_suite(cli, guest, root, module, lean, SPEC, PINS, kernel_test, "formats", __file__)
