"""Required answers for v3 operand, decoder, encoding and VM functions.

Check pure acyclic SSA under common typed operations. Calls are universally
quantified functions, so the equation constrains the choice of callee, all
arguments and all handling of the answer. Callee correctness, the SSA reader,
resource use, the actual VM and native execution remain outside these claims.
The guest executes each example with real callees and an isolated bad answer.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import subprocess

from guarantees import digest, require, scope
from self_proof_lean import VERSION
from self_proof_results import ident

TYPES = """
type Pair = (* I I)
type Br = (* I [Pair])
type Term = (* I Pair [Br] S)
type Inst = (* I I I I I S Bytes I S Bytes [Pair])
type Block = (* [I] B O<Pair> O<Pair> [Inst] Term)
type Region = (+ U [Block])
type Mocks = (* (+ U [I]) (+ U [I]) {S Bytes} {S Bytes})
type Node = (* Bytes O<S> I [I] I I [Bytes] Region Region Region Region Mocks)
type J = (* I I S [I] {S I})
type V = (* I I S Bytes [I] [Pair])
type State = (* [V] I I I I S B Mocks I I I)
type Index = (* I [I])
"""
MOCK = '(tup (none (+ U [I])) (none (+ U [I])) (map_new S Bytes) (map_new S Bytes))'
NODE = f'(tup b"" (none O<S>) 2 (list_new I) 7 0 (list_new Bytes) (none Region) (none Region) (none Region) (none Region) {MOCK})'
STATE = f'(tup (list_new V) 1 2 3 4 "" false {MOCK} 7 8 9)'
REGS = '(list_new I) (list_new B) (map_new I (* I I I)) 0 0 false'
JSON_OBJECT = '(list J (tup 2 7 "" (list_new I) (map_new S I)))'
DICT = '(map_put (map_new S I) "a" 0)'

# Independent Lean equations, an actual BAIFAI example and one typed change
# (instruction number, field in that instruction, wrong value) per equation.
SPEC = {
    "ir.canonicalize_opt_region": (
        'x0.map ir_canonicalize_region',
        '(some Region (list_new Block))', '(some Region (list_new Block))', (2, 2, 0)),
    "ir.remap_opt_op": (
        'match x0 with | none => (none, true) | some v => '
        'let r := ir_remap_op v x1; (some r.1, r.2)',
        '(none O<Pair>) (map_new I I)', '(tup (none O<Pair>) true)', (1, 3, False)),
    "hash.opt_operand_bytes": (
        'match x0 with | none => [0] | some op => 1 :: hash_operand_bytes op',
        '(none O<Pair>)', 'b"00"', (0, 2, "01")),
    "hash.operand_bytes": (
        'let tag := x0.1; let v := x0.2; let first := bin_u8 tag; '
        'if tag == 0 || tag == 4 then first else '
        'if tag == 1 then first ++ bin_u8 v else '
        'if tag == 2 then first ++ bin_i64_le v else first ++ bin_u32_le v',
        '(tup 1 9)', 'b"0109"', (7, 3, 0)),
    "bf.operand_bytes": (
        'let tag := x0.1; let v := x0.2; '
        'if tag == 0 then [0] else if tag == 1 then (if v == 0 then [1] else [2]) else '
        'if tag == 2 then 3 :: bin_sleb64 v else '
        'if tag == 4 then [5] else bin_u8 (tag + 1) ++ bin_uleb128 v',
        '(tup 1 0)', 'b"01"', (6, 2, "02")),
    "bf.decode_operands": (
        'match bin_read_uleb128 x0 x1 with | .inl e => .inl e '
        '| .inr n => bf_decode_n_operands x0 n.2 n.1',
        'b"00" 0', '(ok (+ S (* [Pair] I)) (tup (list_new Pair) 1))', (5, 4, 0)),
    "bf.decode_branch_target": (
        'match bin_read_uleb128 x0 x1 with | .inl e => .inl e | .inr dst => '
        '(match bf_decode_operands x0 dst.2 with | .inl e => .inl e '
        '| .inr args => .inr ((dst.1, args.1), args.2))',
        'b"0300" 0', '(ok (+ S (* Br I)) (tup (tup 3 (list_new Pair)) 2))', (11, 3, 0)),
    "bf.read_type_ref": (
        'match bin_read_uleb128 x1 x2 with | .inl e => .inl e | .inr r => '
        '(match readAt x0 r.1 with | none => .inl "E_MODULE_DECODE: out-of-bounds TypeIdx" '
        '| some t => .inr (t, r.2))',
        '(list I 3 9) b"01" 0', '(ok (+ S Pair) (tup 9 1))', (4, 3, 0)),
    "bf.decode_operand": (
        'match bin_read_u8 x0 x1 with | .inl e => .inl e | .inr r => '
        'let tag := r.1; let next := r.2; '
        'if tag == 0 then .inr ((0, 0), next) else '
        'if tag.sle 2 then .inr ((1, tag - 1), next) else '
        'if tag == 3 then (match bin_read_sleb64 x0 next with | .inl e => .inl e '
        '| .inr s => .inr ((2, s.1), s.2)) else if tag == 5 then .inr ((4, 0), next) else '
        'if tag == 4 || (tag == 6 || tag == 7) then '
        '(match bin_read_uleb128 x0 next with | .inl e => .inl e | .inr u => .inr ((tag - 1, u.1), u.2)) '
        'else .inl "E_MODULE_DECODE: unknown operand tag"',
        'b"0608" 0', '(ok (+ S (* Pair I)) (tup (tup 5 8) 2))', (37, 3, 2)),
    "bin.read_raw_bytes": (
        'match bin_read_uleb128 x0 x1 with | .inl e => .inl e '
        '| .inr n => bin_read_slice x0 n.2 n.1',
        'b"01ab" 0', '(ok (+ S (* Bytes I)) (tup b"ab" 2))', (5, 5, 0)),
    "bin.read_raw_str": (
        'match bin_read_raw_bytes x0 x1 with | .inl e => .inl e | .inr p => '
        '(match decodeUtf8 p.1 with | none => .inl "E_MODULE_DECODE: invalid UTF-8" '
        '| some s => .inr (s, p.2))',
        'b"0141" 0', '(ok (+ S (* S I)) (tup "A" 2))', (9, 3, 0)),
    "bin.read_u32_be_u": (
        'let b := bin_byte_u x0; '
        '((b x1 <<< 24) ||| (b (x1 + 1) <<< 16)) ||| ((b (x1 + 2) <<< 8) ||| b (x1 + 3))',
        'b"01020304" 0', '16909060', (7, 3, 16)),
    "json.utf8_encode_bmp": (
        'let byte := bin_u8; let cont := fun (v : W) => byte (128 ||| (v &&& 63)); '
        'if x0.slt 128 then byte x0 else '
        'if x0.slt 2048 then byte (192 ||| (x0 >>> 6)) ++ cont x0 '
        'else (byte (224 ||| (x0 >>> 12)) ++ cont (x0 >>> 6)) ++ cont x0',
        '8364', 'b"e282ac"', (11, 2, 192)),
    "vm.fs_path_ok": (
        'match octet (encodeUtf8 x0) 0 with | none => false | some c => c != 64',
        '"@x"', 'false', (4, 3, 65)),
    "vm.val_display": (
        'let v := vm_val_u x0 x1; let tag := v.1; let value := v.2.1; '
        'if tag == 0 then "unit" else if tag == 1 then (if value == 0 then "false" else "true") '
        'else if tag == 2 then vm_i64_to_str value else if tag == 3 then "0x" ++ bin_bytes_to_hex v.2.2.2.1 '
        'else if tag == 4 then v.2.2.1 else "<compound>"',
        '(list V (tup 3 0 "" b"ab" (list_new I) (list_new Pair))) 0', '"0xab"', (13, 2, "#")),
    "vm.read_op": (
        'let tag := x0.1; let i := x0.2; '
        'if tag == 0 then (0, x5) else if tag == 1 then ((if i == 0 then 1 else 2), x5) '
        'else if tag == 2 then vm_alloc_i64 x5 i else if tag == 3 then (sha256_word_u x1 i, x5) '
        'else if tag == 4 then (x2, x5) else if tag == 5 then (sha256_word_u x3 i, x5) '
        'else let n := ir_map_i64_i64_get x4 i; ((if n.slt 0 then 0 else n), x5)',
        '(tup 4 0) (list_new I) 9 (list_new I) (map_new I I) (list_new V)',
        '(tup 9 (list_new V))', (14, 2, 0)),
    "vm.tick": (
        'let (a,b,c,d,e,f,g,h,i,j,k) := x0; if (0 : W).slt d then '
        'let cap := if (e * 8).slt 500000 then 500000 else e * 8; '
        'if (c + 1).sle cap then .inr (a,b,c+1,d,e,f,g,h,i,j,k) '
        'else .inl "E_RESOURCE: contract step budget exceeded" '
        'else if (b + 1).sle e then .inr (a,b+1,c,d,e,f,g,h,i,j,k) '
        'else .inl "E_RESOURCE: step budget exceeded"',
        STATE, f'(ok (+ S State) {STATE.replace("1 2 3", "1 3 3")})', (4, 3, 2)),
    "vm.checked_add": (
        '''if x0.saddOverflow x1 then .inl "E_OVERFLOW: signed 64-bit overflow in 'add'" else .inr (x0 + x1)''',
        '9223372036854775807 1', '''(err R<S,I> "E_OVERFLOW: signed 64-bit overflow in 'add'")''', (4, 1, "gt")),
    "vm.checked_sub": (
        '''if x0.ssubOverflow x1 then .inl "E_OVERFLOW: signed 64-bit overflow in 'sub'" else .inr (x0 - x1)''',
        '-9223372036854775808 1', '''(err R<S,I> "E_OVERFLOW: signed 64-bit overflow in 'sub'")''', (4, 1, "gt")),
    "vm.checked_div": (
        '''if x1 == 0 then .inl "E_DIV_ZERO: division by zero in 'div'" else '''
        '''if x0 == 9223372036854775808 && x1 == -1 then .inl "E_OVERFLOW: signed 64-bit overflow in 'div'" '''
        '''else .inr (x0.sdiv x1)''',
        '-7 3', '(ok R<S,I> -2)', (10, 4, "$0")),
    "vm.checked_mod": (
        '''if x1 == 0 then .inl "E_DIV_ZERO: modulo by zero in 'mod'" else '''
        '''if x0 == 9223372036854775808 && x1 == -1 then .inl "E_OVERFLOW: signed 64-bit overflow in 'mod'" '''
        '''else .inr (x0.srem x1)''',
        '-7 3', '(ok R<S,I> -1)', (10, 4, "$0")),
    "wire.parse_branch_target": (
        'let j := json_node_u x0 x1; let fields := j.2.2.2.1; '
        'if j.1 == 4 && (1 : W).sle (sizeW fields) then '
        '(match wire_parse_u32_json x0 (sha256_word_u fields 0) with | .inl e => .inl e '
        '| .inr dst => (match wire_parse_operands_from x0 fields 1 with '
        '| .inl e => .inl e | .inr args => .inr (dst, args))) '
        'else .inl "E_WIRE: branch target must be [block, ...args]"',
        '(list J (tup 4 0 "" (list I 1) (map_new S I)) (tup 2 7 "" (list_new I) (map_new S I))) 0',
        '(ok (+ S Br) (tup 7 (list_new Pair)))', (16, 2, 0)),
    "wire.parse_opt_operand_field": (
        'match x1 x2 with | none => .inr none | some i => '
        'if (json_node_u x0 i).1 == 0 then .inr none else '
        '(match wire_parse_operand x0 i with | .inl e => .inl e | .inr v => .inr (some v))',
        f'{JSON_OBJECT} {DICT} "a"', '(ok (+ S O<Pair>) (some O<Pair> (tup 2 7)))', (6, 3, 2)),
    "wire.parse_operand": (
        'let n := json_node_u x0 x1; let tag := n.1; let s := n.2.2.1; '
        'if tag == 0 then .inr (0,0) else if tag == 1 then .inr (1,n.2.1) else '
        'if tag == 2 then .inr (2,n.2.1) else if tag == 3 then '
        '(if s == "$ret" then .inr (4,0) else let b := encodeUtf8 s; let first := bin_byte_u b 0; '
        'let op : W := if first == 36 then 3 else if first == 94 then 5 else if first == 37 then 6 else -1; '
        'if op.slt 0 then .inl "E_WIRE: invalid operand string sigil" else '
        '(match bin_parse_u32_bytes b 1 with | .inl e => .inl e | .inr r => .inr (op,r))) '
        'else .inl "E_WIRE: invalid operand JSON value"',
        f'{JSON_OBJECT} 0', '(ok (+ S Pair) (tup 2 7))', (11, 2, 1)),
    "wire.parse_mocks_opt": (
        'let empty := Sum.inr (none, none, emptyMap, emptyMap); '
        'match x1 "mocks" with | none => empty | some i => let n := json_node_u x0 i; '
        'if n.1 == 0 then empty else if n.1 == 5 then let obj := n.2.2.2.2; '
        '(match wire_parse_i64_seq_opt x0 obj "clock" with | .inl e => .inl e | .inr clock => '
        '(match wire_parse_i64_seq_opt x0 obj "rand" with | .inl e => .inl e | .inr rand => '
        '(match wire_parse_blob_map_opt x0 obj "fs" with | .inl e => .inl e | .inr fs => '
        '(match wire_parse_blob_map_opt x0 obj "net" with | .inl e => .inl e | .inr net => '
        '.inr (clock,rand,fs,net))))) else .inl "E_WIRE: mocks must be an object"',
        f'{JSON_OBJECT} (map_put (map_new S I) "mocks" 0)',
        '(err (+ S Mocks) "E_WIRE: mocks must be an object")', (5, 2, "other")),
    "check.resolve_operand": (
        'let tag := x0.1; let j := x0.2; if tag.sle 2 then .inr tag else '
        'if tag == 3 then (match readAt x1.2.2.2.1 j with '
        '| none => .inl "E_NAME: parameter out of range" | some t => .inr t) else '
        'if tag == 4 then (if x7 then .inr x1.2.2.2.2.1 else '
        '''.inl "E_NAME: '$ret' is only bound inside 'post' regions") else '''
        'if tag == 5 then (match readAt x2 j with | none => .inl "E_NAME: block parameter out of range" '
        '| some t => .inr t) else (match x4 j with | none => .inl "E_UNBOUND_REG: unbound SSA register" '
        '| some d => if (if d.1 == x5 then d.2.1.slt x6 else ir_bool_u x3 d.1) then .inr d.2.2 '
        'else .inl "E_DOMINANCE: SSA register does not dominate use")',
        f'(tup 2 6) {NODE} {REGS}', '(ok R<S,I> 2)', (3, 4, 0)),
    "check.expect_operand": (
        'match check_resolve_operand x0 x2 x3 x4 x5 x6 x7 x8 with | .inl e => .inl e '
        '| .inr t => if t == x1 then .inr () else .inl "E_TYPE: operand type mismatch"',
        f'(tup 2 6) 1 {NODE} {REGS}', '(err (+ S U) "E_TYPE: operand type mismatch")', (3, 3, 2)),
    "hash.resolve_node_regions": (
        'let (id,alias,k,args,out,eff,deps,pre,post,dec,body,mocks) := x0; '
        'let resolve := fun r => hash_resolve_opt_region r alias x1 x2 x3 x4; '
        'match resolve pre with | .inl e => .inl e | .inr p => '
        '(match resolve post with | .inl e => .inl e | .inr q => '
        '(match resolve dec with | .inl e => .inl e | .inr d => '
        '(match resolve body with | .inl e => .inl e | .inr b => '
        '.inr (id,alias,k,args,out,eff,deps,p,q,d,b,mocks))))',
        f'{NODE} (map_new S I) (map_new I I) (list_new Bytes) true',
        f'(ok (+ S Node) {NODE})', (24, 4, 0)),
    "type_pool.intern": (
        'let canonical := x2 == 16 && sizeW x3 == 0; '
        'let key := ((if canonical then 0 else x2), (if canonical then [] else x3)); '
        'match x1 key with '
        '| none => (sizeW x0, x0 ++ [key], putMap x1 key (sizeW x0)) | some i => (i,x0,x1)',
        '(list_new Index) (map_new Index I) 16 (list_new I)',
        '(tup 0 (list Index (tup 0 (list_new I))) (map_put (map_new Index I) (tup 0 (list_new I)) 0))',
        (0, 3, 15)),
    "sha256.pad": (
        'let n := sizeW x0; let pad := ((120 : W) - ((n + 1) &&& 63)) &&& 63; '
        '(x0 ++ ([128] : Octets)) ++ bin_slice_u (List.replicate 64 0) 0 pad ++ bin_u64_be (n <<< 3)',
        'b""', 'b"80' + '00' * 63 + '"', (1, 2, "00")),
}


def mutant(fn, spec):
    n, field, value = spec[fn["bind"]][3]
    changed = deepcopy(fn)
    ins, = [i for b in changed["body"]["b"] for i in b["i"] if i[0] == n]
    require(ins[field] != value, "unchanged mutation")
    ins[field] = value
    if fn["bind"] == "ir.canonicalize_opt_region":
        ins[4] = None
    return changed


# Node identities commit to the original domains and transitive dependencies.
PINS = {
    "bf.decode_branch_target": "4f7b15c58f78ede5c7fb1191ca0f9c74c5406e193b1e82e496fcddea941894e8",
    "bf.decode_operand": "b584d53738da9fcc0a90d5969276db7f201d772f912bade7cc5961cdfaaca8ca",
    "bf.decode_operands": "b598d4b7f45af411202bc7e7b60432ab5d804c926d59bb11f033bb478a13f2b5",
    "bf.operand_bytes": "02ecc907bc7a8307db171b58cef12836620cb57f5b5cf94a2e2565996f901d8b",
    "bf.read_type_ref": "a3611b12a9aeedcbcee31e556f449c29c85630e6ff9e25c075f564483b3494e5",
    "bin.read_raw_bytes": "d59ca2cb5f5c473c90ccfa22e3a612f69449ab5be7cf58d6a94b4f4271c1a759",
    "bin.read_raw_str": "ed2d570ed13d8fe637b61068abe468a0bb99dc376157d595ea4167b9cb8e0a3c",
    "bin.read_u32_be_u": "b94b7aca9949761d3d52ddf4398c33877d24e55feb7a11577f051a9c84a115b4",
    "check.expect_operand": "034f5174a889bf421612526a904a9ab1fea8f5cb7a55b7d4a021270d596ccef3",
    "check.resolve_operand": "5d55d93de086b8bd30c854fa434ffa84ea091694acbf64f729ecdc5ef85f2e08",
    "hash.operand_bytes": "3a2e895f84d9077abb5c7f64529eaaff80dc6dbcbc9c783419577dc703d0ca3a",
    "hash.opt_operand_bytes": "46c84eabb064ad352ac03f5bb685afd00f4356fa198fc0d993421c65edb79c52",
    "hash.resolve_node_regions": "9b9c7fe8f08d7cdbb27fe74371bd39e807b59f5373aaa9c8e2df8475e8f3dfe2",
    "ir.canonicalize_opt_region": "01282526ab876c90bddc82dd6ba1bccfc4b549aa66bb6d675267b47c596b478f",
    "ir.remap_opt_op": "7ed9df9d1871655501856ded15c4a1f6c425f4161851fd430339589285f023e3",
    "json.utf8_encode_bmp": "e58fbf7dfdf7c5cc3bfd7f944c42d2bf41ef29cf1222686f9099e6ec34ad4e99",
    "sha256.pad": "89e29644e0e02cb8357357bfaffc6dce7995e96557df9d299465e20820fb5f63",
    "type_pool.intern": "d7211409710ae095be6211dcdbb6be2534d99f2e1fe2fd8923d5bf19f0d930e1",
    "vm.checked_add": "814c655799a89cc419c035bc98c8e22275c6280f4f4bb86107fff54c99006a3e",
    "vm.checked_div": "9c05b9c61c10c16f84dbcb3cd8ab1150e7b23ef1ca70a5e382bf0e9133fec75d",
    "vm.checked_mod": "1e44078dfe87197673512f19385d0944b33bc98298a595d6391e314d95326778",
    "vm.checked_sub": "a9d246ba7a77758cd808a8db0a2205aef21cf8954a40239377928a0b913ee608",
    "vm.fs_path_ok": "a33487d13d7d02c96125a254d5d46a744aba08a13b83ed58650d55433e43ebc7",
    "vm.read_op": "1b3e90a8f659c904cb347c40b4a6055994990ff8fa57bd4dd13be76205379ca1",
    "vm.tick": "12d1ac4c1c48ea3e1ce793f29e01cea465bc9b68e4c456e19ed4ed049f584c4b",
    "vm.val_display": "89e7ad9d93b00ab462663b7d7a7fadec06c45aadef974ccbfa46c31df7e25348",
    "wire.parse_branch_target": "479f2063c115f7ade1425c04caaa5ba8c5d923898a3cb652c0a3daaafd33df56",
    "wire.parse_mocks_opt": "efae2ebe87817144c446365d2a2e86e19e1338011b9134d6ccfdb025a8eeb228",
    "wire.parse_operand": "374beaf031373f68778db783e61cb42e7cf70ecbd95e88760ce44853e0c4f814",
    "wire.parse_opt_operand_field": "9ac7477e530682f28af09f3a2b47abe21759107301420ee3767d222412b49216",
}


def check_dispatch(cli, guest, root, module, lean):
    return check_suite(cli, guest, root, module, lean, SPEC, PINS, kernel_test, "dispatch", __file__)


def check_suite(cli, guest, root, module, lean, spec, pins, kernel, label, harness, closure=None):
    def run(*args, fail=False):
        proc = subprocess.run([cli, *args, "--json", "--full"], text=True, stdout=subprocess.PIPE,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest)), timeout=120)
        data = json.loads(proc.stdout)
        require(proc.returncode == int(fail) and not data.get("omitted"),
                (args, proc.returncode, str(data.get("diagnostics") or
                 [t for t in data.get("tests", []) if t["status"] != "passed"])[:1200]))
        return data

    inputs = [cli, guest, Path(__file__), Path(harness)]
    before = list(map(digest, inputs))
    require(spec.keys() == pins.keys(), "missing dispatch targets")
    nodes = {n["bind"]: n for n in module["declarations"] if n["k"] == "fn"}
    for name, key in pins.items():
        node = nodes[name]
        fields = {"k", "bind", "eff", "in", "out", "body", "node_id"}
        if any(i[1] == "call_self" for b in node["body"]["b"] for i in b["i"]):
            fields.add("dec")
        require(set(node) == fields
                and not node["eff"] and node["node_id"] == key and module["aliases"][name] == "#" + key, name)
    src = root / f"{label}.bfc"
    image = root / f"{label}.bf"
    imports = " ".join("@" + n for n in spec)
    examples = [f"test answer.{n}: (assert (== (@{n} {args}) {want}))"
                for n, (_, args, want, *_) in spec.items()]
    src.write_text(f'!bf2 {label}\n!use "rebuilt.bf" ({imports})\n' + TYPES + "\n".join(examples) + "\n")
    proof = run("build-total" if closure is None else "assemble", src, image, "--link", guest)
    view = run("inspect", image)
    require(proof["success"] and not proof["diagnostics"] and proof["guest"]["cross_checked"]
            and proof["guest"]["compiler_sha256"] == digest(guest)
            and proof["guest"]["program_id"] == proof["program_id"] == view["program_id"]
            and not view["partial"], "dispatch linked proof")
    if closure is None:
        require(proof["total_proven"] and proof["proof_scope"] == scope(image, guest), label)
        reports = {r["alias"]: r for r in proof["verification"] if "alias" in r}
        build_scope = proof["proof_scope"]
    else:
        require(set(pins) <= set(closure["proved_functions"]) and proof["guest"]["sha256"] == digest(image),
                "lost prior compiler closure evidence")
        build_scope = closure["proof_scope"]
    linked = {f["bind"]: f for f in view["declarations"] if f.get("bind") in spec}
    for name, node_id in pins.items():
        expected = nodes[name]
        if closure is None:
            report = reports[name]
            cert = report["certificate"]
            require(report["node_id"] == node_id and cert["status"] == "proven", name)
            expected = dict(expected, cert=dict(cert, status="claimed", verdict="proven"))
        require(view["aliases"][name] == "#" + node_id
                and json.dumps(expected, sort_keys=True) == json.dumps(linked[name], sort_keys=True), name)

    def exercise(path, program, fail):
        runlog = run("run", path, "--no-cache", fail=fail)
        rows = runlog["tests"]
        require(runlog["program_id"] == program and runlog["success"] is not fail and len(rows) == len(spec)
                and {r["name"] for r in rows} == {"answer." + n for n in spec}, "missing dispatch examples")
        for r in rows:
            require((r["status"] == "failed" and r["diagnostic"]["code"] == "E_TEST_ASSERT")
                    if fail else r["status"] == "passed", r)

    exercise(image, proof["program_id"], False)
    wire = run("inspect", image, "--source")
    extra = []
    for f in wire["declarations"]:
        if f.get("bind") in spec:
            extra.append(dict(mutant(f, spec), bind="wrong." + f["bind"]))
        elif f["k"] == "test":
            name = f["bind"].removeprefix("answer.")
            inst, = [i for b in f["body"]["b"] for i in b["i"] if i[1] == "call"]
            require(inst[2] == "@" + name, name)
            inst[2] = "@wrong." + name
    wire["declarations"].extend(extra)
    source, bad = root / f"wrong-{label}.bf2.json", root / f"wrong-{label}.bf"
    source.write_text(json.dumps(wire))
    made = run("self-build", source, bad, "--compiler", guest, "--cross-check")
    badview = run("inspect", bad)
    require(made["success"] and made["cross_checked"] and made["compiler_sha256"] == digest(guest)
            and made["wire_sha256"] == digest(source) and made["sha256"] == digest(bad)
            and not badview["partial"] and badview["program_id"] == made["program_id"], "wrong dispatch build")
    altered = {f["bind"]: f for f in badview["declarations"] if f.get("bind", "").startswith("wrong.")}
    for name, node_id in pins.items():
        change = altered["wrong." + name]
        expected = dict(mutant(nodes[name], spec), bind="wrong." + name, node_id=change["node_id"])
        require(change["node_id"] != node_id and json.dumps(change, sort_keys=True)
                == json.dumps(expected, sort_keys=True), ("changed mutation", name))
    exercise(bad, made["program_id"], True)
    cursor = check_cursor_refutation(run, root, guest, nodes) if label == "dispatch" else None
    evidence = kernel(root, nodes) if lean else None
    require(before == list(map(digest, inputs)), "changed dispatch inputs")
    return dict(covered=pins, kernel=evidence, examples=len(examples), rejected_mutants=len(altered),
                reader_refutation=cursor,
                fixture_sha256=digest(src), harness_sha256=before[-1], projector_sha256=before[2], strict_scope=build_scope,
                wrong_image_sha256=made["sha256"])


PRELUDE = """
set_option autoImplicit false
set_option maxRecDepth 4096
set_option maxHeartbeats 1000000
set_option linter.unusedVariables false
abbrev W := BitVec 64
abbrev Octets := List (BitVec 8)
def sizeW {α : Type} (l : List α) : W := BitVec.ofNat 64 l.length
def readAt {α : Type} (l : List α) (i : W) : Option α :=
  if i.toInt < 0 then none else l[i.toNat]?
def octet (s : Octets) (i : W) := (readAt s i).map (BitVec.setWidth 64)
def encodeUtf8 (s : String) : Octets := s.toUTF8.data.toList.map UInt8.toBitVec
def decodeUtf8 (s : Octets) := String.fromUTF8? ⟨(s.map (fun b => UInt8.ofNat b.toNat)).toArray⟩
def emptyMap {K V : Type} : K → Option V := fun _ => none
def putMap {K V : Type} [DecidableEq K] (m : K → Option V) (k : K) (v : V) :=
  fun j => if j = k then some v else m j

theorem addGuard (x y : W) :
    ((x ^^^ (x + y)) &&& (y ^^^ (x + y))).slt 0#64 = x.saddOverflow y := by
  rw [BitVec.slt_zero_eq_msb, BitVec.msb_and, BitVec.msb_xor, BitVec.msb_xor, BitVec.saddOverflow_eq]
  cases x.msb <;> cases y.msb <;> cases (x + y).msb <;> rfl

theorem subGuard (x y : W) :
    ((x ^^^ y) &&& (x ^^^ (x - y))).slt 0#64 = x.ssubOverflow y := by
  rw [BitVec.slt_zero_eq_msb, BitVec.msb_and, BitVec.msb_xor, BitVec.msb_xor, BitVec.ssubOverflow_eq]
  cases x.msb <;> cases y.msb <;> cases (x - y).msb <;> rfl
"""


def shape(ty):
    if type(ty) is str:
        return {"str": "String", "bytes": "Octets", "bool": "Bool", "i64": "W", "unit": "Unit"}[ty]
    (tag, arg), = ty.items()
    if tag == "tuple":
        return "(" + " × ".join(map(shape, arg)) + ")"
    if tag == "list":
        return f"(List {shape(arg)})"
    if tag == "map":
        return f"({shape(arg[0])} → Option {shape(arg[1])})"
    require(tag == "sum" and len(arg) == 2 and arg[0] in ("unit", "str"), ty)
    return f"(Option {shape(arg[1])})" if arg[0] == "unit" else f"(Sum String {shape(arg[1])})"


def projection(fn, refs, traversal=None, indexed=None):
    """Translate every pure SSA instruction and branch, refusing unknown forms."""
    blocks = fn["body"]["b"]
    active, visited, deps = set(), set(), set()
    header, stop = traversal or (None, None)
    if traversal:
        control = blocks[header]
        types = control["p"]
        require(set(control) == {"i", "p", "t", "dec", "loop"} and control["loop"] is True and types[0] == types[-1] == "i64",
                ("missing loop annotations", control))
        copies = control["i"][:len(types)]
        require(all(i[1:] == ["copy", f"^{j}"] for j, i in enumerate(copies))
                and control["dec"] == "%" + str(copies[-1][0])
                and all(copies[-1][0] != i[0] for i in control["i"][len(types):]), "changed loop measure")

        def pack(items):
            return "(" + ", ".join(items) + ")" if len(items) != 1 else items[0]

        def visit(env, params):
            start, *data, ghost = params
            initial = pack(data)
            if header in active:
                return f"Sum.inr ({start}, {initial}, {ghost})"
            values = ["state" + ".2" * i + (".1" if i + 1 < len(data) else "") for i in range(len(data))]
            state_ty = "(" + " × ".join(map(shape, types[1:-1])) + ")" if data else "Unit"
            loop = region(header, env, ["index", *values, "rank"])
            bound = str(stop) if type(stop) is int else f"steps {start} {env[stop][0]}"
            return (f"(walk (fun (index : W) (state : {state_ty}) (rank : W) => {loop}) "
                    f"({bound} + 1) {start} {initial} {ghost})")
    require(set(fn["body"]) == {"b"}, fn["bind"])

    def region(index, inherited, slots):
        require(type(index) is int and 0 <= index < len(blocks) and index not in active, index)
        active.add(index)
        visited.add(index)
        row = blocks[index]
        loop = index == header or index in getattr(indexed, "cutpoint_headers", ())
        keys = {"i", "p", "t", "dec", "loop"} if loop else {"i", "p", "t"}
        require(set(row) == keys and len(slots) == len(row["p"]), row)
        env = {k: v for k, v in inherited.items() if not k.startswith("^")}
        env.update({f"^{i}": (s, t) for i, (s, t) in enumerate(zip(slots, row["p"]))})

        def val(arg):
            if arg is None:
                return "()", "unit"
            if type(arg) is bool:
                return str(arg).lower(), "bool"
            if type(arg) is int:
                return f"({arg} : W)", "i64"
            return env[arg]

        def arg(x):
            return val(x)[0]

        def inst(op, operands):
            if op == "call_self":
                require([val(x)[1] for x in operands] == fn["in"], operands)
                return "again " + " ".join(map(arg, operands)), fn["out"]
            if op == "call":
                callee, *xs = operands
                dep = refs[callee]
                deps.add(callee)
                require([val(x)[1] for x in xs] == dep["in"], dep["bind"])
                return ident(dep["bind"]) + " " + " ".join(map(arg, xs)), dep["out"]
            if op == "proj":
                n, x = operands
                v, ty = val(x)
                size = len(ty["tuple"])
                require(type(n) is int and 0 <= n < size, operands)
                return v + ".2" * n + (".1" if n + 1 < size else ""), ty["tuple"][n]
            if op == "inj":
                tag, ty, x = operands
                require(tag in (0, 1) and val(x)[1] == ty["sum"][tag], operands)
                if ty["sum"][0] == "unit":
                    return "some " + arg(x) if tag else "none", ty
                return ("Sum.inr " if tag else "Sum.inl ") + arg(x), ty
            if op == "list_of":
                return "[" + ", ".join(map(arg, operands[1:])) + "]", {"list": operands[0]}
            if op == "list_new":
                return "[]", {"list": operands[0]}
            if op == "map_new":
                return "emptyMap", {"map": operands}
            if op == "tup":
                return "(" + ", ".join(map(arg, operands)) + ")", {"tuple": [val(x)[1] for x in operands]}
            if op == "const_bytes":
                return "[" + ", ".join(map(str, bytes.fromhex(operands[0]))) + "]", "bytes"
            if op == "const_str":
                s, = operands
                require(s.isascii() and s.isprintable(), s)
                return json.dumps(s), "str"
            if op == "copy":
                return val(operands[0])
            a, ty = val(operands[0])
            if op == "not":
                require(ty == "bool" and len(operands) == 1, operands)
                return f"!{a}", "bool"
            if op == "str_to_bytes":
                return f"encodeUtf8 {a}", "bytes"
            if op == "bytes_to_str":
                return f"decodeUtf8 {a}", {"sum": ["unit", "str"]}
            if op == "str_slice":
                return f"sliceText {a} {arg(operands[1])} {arg(operands[2])}", {"sum": ["unit", "str"]}
            if op == "str_len":
                return f"sizeW (encodeUtf8 {a})", "i64"
            if op == "map_len":
                return f"countKeys {a}", "i64"
            if op == "map_keys":
                key_ty = ty["map"][0]
                key_op = indexed.key_op(ty) if indexed else "keys"
                require(indexed or key_ty == "str", ty)
                return f"{key_op} {a}", {"list": key_ty}
            if op in ("bytes_len", "list_len"):
                return f"sizeW {a}", "i64"
            b = arg(operands[1])
            if op == "map_get":
                return f"{a} {b}", {"sum": ["unit", ty["map"][1]]}
            if op == "map_put":
                return f"putMap {a} {b} {arg(operands[2])}", ty
            if op == "list_set" and hasattr(indexed, "cutpoint_headers"):
                require(val(operands[2])[1] == ty["list"], operands)
                return f"writeAt {a} {b} {arg(operands[2])}", {"sum": ["unit", ty]}
            if op == "list_get":
                return f"readAt {a} {b}", {"sum": ["unit", ty["list"]]}
            if op == "byte_at":
                return f"octet {a} {b}", {"sum": ["unit", "i64"]}
            if op == "list_push":
                return f"{a} ++ [{b}]", ty
            if op == "sel":
                return f"if {a} then {b} else {arg(operands[2])}", val(operands[1])[1]
            if op in ("lt", "gt", "ge", "le"):
                if op in ("gt", "ge"):
                    a, b = b, a
                test = "slt" if op in ("lt", "gt") else "sle"
                return f"BitVec.{test} {a} {b}", "bool"
            if op in ("shl", "ushr"):
                amount = operands[1]
                if type(amount) is not int:
                    amount = f"({b}.toNat % 64)"
                else:
                    amount %= 64
                return f"{a} {'<<<' if op == 'shl' else '>>>'} {amount}", "i64"
            if op in ("div", "mod"):
                return f"BitVec.{'sdiv' if op == 'div' else 'srem'} {a} {b}", "i64"
            symbol = {"eq": "==", "ne": "!=", "wadd": "+", "wsub": "-", "wmul": "*", "or": "||",
                      "and": "&&", "bit_or": "|||", "bit_and": "&&&", "bit_xor": "^^^",
                      "bytes_concat": "++", "str_concat": "++"}[op]
            return f"{a} {symbol} {b}", "bool" if op in ("eq", "ne") else ty

        lets = []
        for reg, op, *args in row["i"]:
            require(type(reg) is int and reg >= 0 and f"%{reg}" not in env, reg)
            expr, t = inst(op, args)
            env[f"%{reg}"] = (f"r{reg}", t)
            lets.append(f"let r{reg} : {shape(t)} := {expr}; ")
        label, operand, *rest = row["t"]
        if label == "jmp":
            dest, *params = operand
            actual = list(map(arg, params))
            if indexed and blocks[dest].get("loop"):
                visited.add(dest)
                out = indexed.enter(dest, env, params, actual, region)
            else:
                out = visit(env, actual) if dest == header else region(dest, env, actual)
        elif label == "trap" and hasattr(indexed, "trap"):
            out = indexed.trap(index, operand)
        elif label == "ret":
            out, ty = val(operand)
            require(ty == fn["out"], ty)
            if traversal:
                out = ("Sum.inl " if header in active else "some ") + out
            if indexed:
                out = indexed.result(out)
        elif label == "br":
            (yes, *lhs), (no, *rhs) = rest
            y = region(yes, env, list(map(arg, lhs)))
            n = region(no, env, list(map(arg, rhs)))
            out = f"(if {arg(operand)} then {y} else {n})"
        else:
            require(label == "match", label)
            ((left,), (right,)), = rest
            v, ty = val(operand)
            require([blocks[i]["p"][0] for i in (left, right)] == ty["sum"], ty)
            p = f"p{index}"
            option = ty["sum"][0] == "unit"
            fail, ok = ("none", "some") if option else (".inl " + p, ".inr")
            lhs = region(left, env, ["()" if option else p])
            rhs = region(right, env, [p])
            out = f"(match {v} with | {fail} => {lhs} | {ok} {p} => {rhs})"
        active.remove(index)
        return "".join(lets) + out

    initial = {f"${i}": (f"x{i}", t) for i, t in enumerate(fn["in"])}
    body = indexed.cases(region, initial) if hasattr(indexed, "cutpoint_headers") else region(0, initial, [])
    require(visited == set(range(len(blocks))), fn["bind"])
    return body, [refs[key] for key in sorted(deps)]


def kernel_test(root, nodes):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    lines = [PRELUDE]
    claims = {"addGuard", "subGuard"}
    for name, (equation, *_) in SPEC.items():
        fn = nodes[name]
        body, callees = projection(fn, refs)
        k = ident(name)
        args = [(ident(f["bind"]), " → ".join(map(shape, [*f["in"], f["out"]]))) for f in callees]
        args += [(f"x{i}", shape(t)) for i, t in enumerate(fn["in"])]
        params = " ".join(f"({n} : {t})" for n, t in args)
        values = " ".join(n for n, _ in args)
        lines.append(f"def observed_{k} {params} : {shape(fn['out'])} :=\n  {body}")
        lines.append(f"def required_{k} {params} : {shape(fn['out'])} :=\n  {equation}")
        pf = {"vm.checked_add": "unfold observed_vm_checked_add required_vm_checked_add; dsimp only; rw [← addGuard] <;> rfl",
              "vm.checked_sub": "unfold observed_vm_checked_sub required_vm_checked_sub; dsimp only; rw [← subGuard] <;> rfl",
              "ir.canonicalize_opt_region": "cases x0 <;> rfl"}.get(name, "rfl")
        lines.append(f"theorem result_{k} {params} : observed_{k} {values} = required_{k} {values} := by\n  {pf}")
        claims.add("result_" + k)
    lines.extend("#print axioms " + n for n in sorted(claims))
    return replay(root, "Dispatch", lines, claims, "inspected_acyclic_ssa_under_shared_typed_operations_and_arbitrary_pure_callees")


def replay(root, label, lines, claims, scope_name):
    script = root / f"{label}.lean"
    script.write_text("\n".join(lines) + "\n")
    proc = subprocess.run(["lean", "+" + VERSION, script.name], cwd=root,
                          env=dict(os.environ, LEAN_PATH=str(root)), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, timeout=90)
    require(proc.returncode == 0 and "sorry" not in proc.stdout, proc.stdout[:1600])
    printed = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                         proc.stdout, re.M)
    require(len(printed) == len(claims) and {n for n, _ in printed} == claims, proc.stdout[:800])
    axioms = {a for _, used in printed for a in used.split(", ") if a}
    require(axioms <= {"propext", "Quot.sound", "Classical.choice"}, sorted(axioms))
    return dict(version=VERSION, claims=sorted(claims), axioms=sorted(axioms), test_sha256=digest(script),
                scope=scope_name)


def check_cursor_refutation(run, root, guest, nodes):
    """A successful, wrapped cursor on an empty input violates the EOF requirement."""
    name = "bin.read_u16_le"
    key = "414a698824d65c430d4cf26456ea3a564db3f0cc49c5d39be36c53fa9e912304"
    src, image = (root / ("cursor-wrap" + suffix) for suffix in (".bfc", ".bf"))
    src.write_text("""
!bf2 reader
!use "rebuilt.bf" (@bin.read_u16_le)
type Answer = (+ S (* I I))
test require_eof: (assert (== (@bin.read_u16_le b"" 9223372036854775807)
                              (err Answer "E_MODULE_DECODE: u16 EOF")))
test observed: (assert (== (@bin.read_u16_le b"" 9223372036854775807)
                           (ok Answer (tup 0 -9223372036854775807))))
""")
    build = run("assemble", src, image, "--link", guest)
    view = run("inspect", image)
    linked, = [f for f in view["declarations"] if f.get("bind") == name]
    report = run("run", image, "--no-cache", fail=True)
    cases = {row["name"]: row for row in report["tests"]}
    require(build["success"] and not build["diagnostics"] and build["guest"]["cross_checked"]
            and build["guest"]["compiler_sha256"] == digest(guest) and build["guest"]["sha256"] == digest(image)
            and build["guest"]["program_id"] == view["program_id"] == build["program_id"] == report["program_id"]
            and not view["partial"] and view["aliases"][name] == "#" + key and linked["node_id"] == key
            and json.dumps(linked, sort_keys=True) == json.dumps(nodes[name], sort_keys=True)
            and len(report["tests"]) == len(cases) == 2 and not report["success"]
            and cases["require_eof"]["status"] == "failed" and cases["observed"]["status"] == "passed"
            and cases["require_eof"]["diagnostic"]["code"] == "E_TEST_ASSERT" and name not in SPEC,
            "lost v3 wrapped cursor witness")
    return dict(function=name, node_id=key, program_id=view["program_id"], fixture_sha256=digest(src),
                input_hex="", start=9223372036854775807, expected="EOF", returned=[0, -9223372036854775807])
