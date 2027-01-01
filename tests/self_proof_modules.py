"""Module identity, dependency sets and encoding of nested regions.

The structural projection checks each counted loop's complete header, data
slots, index and rank update. The kernel compares the resulting nested walks
with independent ordered folds. Keys, byte encoders, digests and other calls
are shared operations. Only guest VM controls instantiate their actual code.
"""
from guarantees import require
from self_proof_dispatch import NODE, PRELUDE, check_suite, projection, replay, shape
from self_proof_results import ident
from self_proof_traversals import WALK

PINS = {
    "hash.standalone_node_id": "15d4f56145d483d36a5ab4e7f4a5158575a94e719aa9b17dbf603ef8e20a1104",
    "hash.program_id": "1464186fe1a66689a84fd2c15d2de296f0bd4ef3bb28e9c97d7a4038f513b2eb",
    "hash.scc_node_ids": "2731996a9e31ed7b0716604c3fc7b5aaae07429b5df0d80d1f220e0b77dcdcdf",
    "hash.collect_region_aliases": "83b983e72397dcba732f54d5959b299222556b260fa72f24198bb29b4e8e9f71",
    "check.collect_region_deps": "8f29cc86e789ad54e7bdeb138b5751c5498ff9ff1f92bacedd21ebe7357d26eb",
    "ir.region_has_holes": "2ab748c7098707df994447142f51abbe5bef8f3b00449870cdcc7f95fc1d8564",
    "hash.opt_region_bytes": "652d97f9df4c3dd9090df97390fa09b5ca02222c799fbeabcacc3864b311ebaf",
}


def sample(op, kind):
    i = f'(tup 8 {op} 0 0 0 "" b"" {kind} "alias" b"07" (list_new Pair))'
    b = f'(tup (list_new I) false (none O<Pair>) (none O<Pair>) (list Inst {i}) (tup 0 (tup 0 0) (list_new Br) ""))'
    return f'(some Region (list Block {b}))'


SPEC = {
    "hash.standalone_node_id": (
        'sha256_digest (encodeUtf8 "BAIFAI2:NODE\\x00" ++ hash_canonical_node_bytes x0 x1)',
        f'(list_new Index) {NODE}', 'b"5fe4964ccf932d27a19de8e5f1957facb573f012151e14d6b5d38b12a9d9d476"',
        (1, 2, "00")),
    "hash.scc_node_ids": (
        'let n := sizeW x1; let start := encodeUtf8 "BAIFAI2:SCC\\x00" ++ bin_u32_le n; '
        'required (S := Octets) n (fun i acc => .inr (acc ++ bin_len_u32_bytes '
        '(hash_canonical_node_bytes x0 (ir_node_u x1 i)))) (fun _ group => '
        'let base := encodeUtf8 "BAIFAI2:SCC_MEMBER\\x00" ++ sha256_digest group; '
        'required (S := List Octets) n (fun i ids => .inr (ids ++ [sha256_digest (base ++ bin_u32_le i)])) '
        '(fun _ ids => ids) 0 []) 0 start',
        f'(list_new Index) (list Node {NODE})',
        '(list Bytes b"6bdd403c3fb48ee5da3c5f26308ebc909533b252584b708492c995f04368988a")', (22, 3, 1)),
    "hash.program_id": (
        'let ids := nodeKeys x0.2.2.1; let names := aliasKeys x0.2.2.2.1; '
        'let start := encodeUtf8 "BAIFAI2:PROGRAM\\x00" ++ bin_u32_le (sizeW ids); '
        'required (S := Octets) (sizeW ids) (fun i acc => .inr (acc ++ ir_bytes_u ids i)) '
        '(fun _ head => required (S := Octets) (sizeW names) (fun i acc => '
        'let key := ir_str_u names i; match x0.2.2.2.1 key with | none => .inr acc '
        '| some id => .inr (acc ++ (bin_len_u32_bytes (encodeUtf8 key) ++ id))) '
        '(fun _ bytes => bin_bytes_to_hex (sha256_digest bytes)) 0 (head ++ bin_u32_le (sizeW names))) 0 start',
        '(tup "" (list_new Index) (map_new Bytes Node) (map_new S Bytes) (list_new (* Bytes Bytes)))',
        '"130135e14cf6b6d53d0a0d12f5a192117897c97ad6ef47e9dce6757484ffbf34"', (4, 2, "00")),
    "ir.region_has_holes": (
        'match x0 with | none => false | some bs => required (S := Unit) (sizeW bs) '
        '(fun i _ => let ins := (ir_block_u bs i).2.2.2.2.1; required (S := Unit) (sizeW ins) '
        '(fun j _ => if (ir_inst_u ins j).2.1 == 127 then .inl (.inl true) else .inr ()) '
        '(fun _ _ => .inr ()) 0 ()) (fun _ _ => false) 0 ()',
        sample(127, 0), 'true', (15, 3, 126)),
    "hash.collect_region_aliases": (
        'match x0 with | none => x1 | some bs => required (S := String → Option W) (sizeW bs) '
        '(fun i names => let ins := (ir_block_u bs i).2.2.2.2.1; '
        'required (S := String → Option W) (sizeW ins) (fun j acc => '
        'let (_,opcode,_,_,_,_,_,kind,name,_,_) := ir_inst_u ins j; '
        '.inr (if opcode == 96 && kind == 3 then putMap acc name 1 else acc)) '
        '(fun _ acc => .inr acc) 0 names) (fun _ names => names) 0 x1',
        sample(96, 3) + ' (map_new S I)', '(map_put (map_new S I) "alias" 1)', (19, 3, 2)),
    "check.collect_region_deps": (
        'match x0 with | none => x2 | some bs => required (S := Bool × List W) (sizeW bs) '
        '(fun i deps => let ins := (ir_block_u bs i).2.2.2.2.1; '
        'required (S := Bool × List W) (sizeW ins) (fun j s => '
        'let (_,opcode,_,_,_,_,_,kind,_,id,_) := ir_inst_u ins j; '
        'if opcode == 96 then let target := if kind == 0 then ir_map_bytes_i64_get x1 id else -1; '
        '.inr (s.1 || (kind == 1 || kind == 2), (if (0 : W).sle target then s.2 ++ [target] else s.2)) '
        'else .inr s) (fun _ s => .inr s) 0 deps) (fun _ deps => deps) 0 x2',
        sample(96, 0) + ' (map_put (map_new Bytes I) b"07" 4) (tup false (list_new I))',
        '(tup false (list I 4))', (27, 3, 3)),
    "hash.opt_region_bytes": (
        'match x1 with | none => [0] | some region => let bs := ir_canonicalize_region region; '
        'required (S := Octets) (sizeW bs) (fun i bytes => '
        'let (params,loop,inv,dec,ins,term) := ir_block_u bs i; '
        'required (S := Octets) (sizeW params) (fun j acc => '
        '.inr (acc ++ hash_ty_bytes x0 (sha256_word_u params j))) (fun _ types => '
        'let flags : Octets := if loop then [1] else [0]; '
        'let tags := hash_opt_operand_bytes inv ++ hash_opt_operand_bytes dec; '
        'required (S := Octets) (sizeW ins) (fun k acc => .inr (acc ++ hash_inst_bytes x0 (ir_inst_u ins k))) '
        '(fun _ body => .inr (body ++ hash_term_bytes term)) 0 (types ++ flags ++ tags ++ bin_u32_le (sizeW ins))) '
        '0 (bytes ++ bin_u32_le (sizeW params))) (fun _ bytes => bytes) 0 (1 :: bin_u32_le (sizeW bs))',
        '(list_new Index) (some Region (list_new Block))', 'b"0100000000"', (3, 2, "00")),
}


class Indexed:
    """Recognize complete while-index-less-than-length loops, including nested exits."""

    def __init__(self, fn):
        self.fn = fn
        self.blocks = fn["body"]["b"]
        self.stack = []
        self.defs = {f"%{reg}": code for b in self.blocks for reg, *code in b["i"]}
        self.keys = {}

    def key_op(self, ty):
        kind = ty["map"][0]
        if kind == {"tuple": ["bytes", {"sum": ["unit", "str"]}, "i64"]}:
            name = "memberKeys"
        elif ty["map"][1] == "i64":
            name = {"str": "textKeys", "bytes": "blobKeys"}[kind]
        else:
            name = {"str": "aliasKeys", "bytes": "nodeKeys"}[kind]
        sig = f"{shape(ty)} → List {shape(ty['map'][0])}"
        require(self.keys.setdefault(name, sig) == sig, name)
        return name

    def result(self, value):
        for _ in self.stack:
            value = f"(Sum.inl {value})"
        return value

    def enter(self, head, env, params, actual, emit):
        h = self.blocks[head]
        types = h["p"]
        require(len(types) >= 2 and len(actual) == len(types) and types[0] == types[-1] == "i64", head)
        copies = [i[0] for i in h["i"][:-1]]
        compare, op, idx, stop = h["i"][-1]
        tag, test, (done, *payload), (more,) = h["t"]
        require(set(h) == {"i", "p", "loop", "dec", "t"} and h["loop"] is True
                and h["i"][:-1] == [[r, "copy", f"^{j}"] for j, r in enumerate(copies)]
                and len(copies) == len(types) and h["dec"] == f"%{copies[-1]}"
                and op == "ge" and idx == f"%{copies[0]}" and tag == "br" and test == f"%{compare}", h)
        start, *items, rank = actual
        state = items[0] if len(items) == 1 else "(" + ", ".join(items) + ")"
        if head in self.stack:
            # Both branches must use the same ordered increment and measure.
            # Rank and guard copies are omitted from the data environment.
            require(self.stack[-1] == head and self.defs[params[0]] == ["wadd", idx, 1], params)
            sub, bound, count = self.defs[params[-1]]
            require(sub == "wsub" and bound == stop and self.defs[count] == ["wadd", idx, 1], params)
            return f"(Sum.inr {state})"
        # The walk equation holds for every signed bound. Negative decoded
        # counts execute zero iterations, just as the signed guard requires.
        counted = self.defs[stop][0] == "list_len"
        decoded = self.fn["bind"] == "bf.decode_opt_region" and self.defs[stop][:2] == ["proj", 0]
        require(params[0] == 0 and type(params[0]) is int and params[-1] == stop
                and (counted or decoded), (head, params))
        suffix = str(head)
        i, s = "i" + suffix, "s" + suffix
        ty = " × ".join(map(shape, types[1:-1])) or "Unit"
        local = dict(env)
        local[idx] = (i, "i64")
        for j, reg in enumerate(copies[1:-1]):
            field = ".2" * j + (".1" if j + 1 < len(items) else "")
            local[f"%{reg}"] = (s + field, types[j+1])
        finish = emit(done, local, [local[p][0] for p in payload])
        self.stack.append(head)
        advance = emit(more, local, [])
        self.stack.pop()
        return (f"(indexed (S := {ty}) {env[stop][0]} (fun {i} {s} => {advance}) "
                f"(fun {i} {s} => {finish}) {start} {state} {rank})")


INDEXED = """
def indexed (stop : W) (advance : W → S → Sum R S) (finish : W → S → R)
    (i : W) (s : S) (rank : W) : R :=
  (walk (step stop advance finish) (steps i stop + 1) i s rank).get (by rw [answer]; rfl)

theorem indexedEquation (stop : W) (advance : W → S → Sum R S) (finish : W → S → R)
    (i : W) (s : S) (rank : W) : indexed stop advance finish i s rank =
    required stop advance finish i s := by
  unfold indexed
  simp only [answer, Option.get_some]
"""


def kernel_test(root, nodes):
    return indexed_equations(root, nodes, SPEC, "Modules")


def indexed_equations(root, nodes, spec, label, definitions=""):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    lines = [PRELUDE, WALK, INDEXED, definitions]
    claims = {"indexedEquation", "answer", "advancement"}
    for name, (equation, *_) in spec.items():
        fn = nodes[name]
        indexed = Indexed(fn)
        body, callees = projection(fn, refs, indexed=indexed)
        k = ident(name)
        args = [(ident(f["bind"]), " → ".join(map(shape, [*f["in"], f["out"]]))) for f in callees]
        if any(ins[1] == "call_self" for b in fn["body"]["b"] for ins in b["i"]):
            args.append(("again", " → ".join(map(shape, [*fn["in"], fn["out"]]))))
        if any(ins[1] == "map_len" for b in fn["body"]["b"] for ins in b["i"]):
            args.append(("countKeys", "(String → Option Octets) → W"))
        args += list(indexed.keys.items()) + [(f"x{i}", shape(t)) for i, t in enumerate(fn["in"])]
        params = " ".join(f"({n} : {t})" for n, t in args)
        values = " ".join(n for n, _ in args)
        lines.append(f"def observed_{k} {params} : {shape(fn['out'])} :=\n  {body}")
        lines.append(f"def required_{k} {params} : {shape(fn['out'])} :=\n  {equation}")
        lines.append(f"""theorem result_{k} {params} : observed_{k} {values} = required_{k} {values} := by
  unfold observed_{k} required_{k}
  try simp only [indexedEquation]
  all_goals rfl
""")
        claims.add("result_" + k)
    lines.extend("#print axioms " + n for n in sorted(claims))
    return replay(root, label, lines, claims, "nested_indexed_regions_and_ids_under_shared_keys_hashes_and_calls")


def check_modules(cli, guest, root, module, lean, closure):
    return check_suite(cli, guest, root, module, lean, SPEC, PINS, kernel_test, "modules", __file__, closure)
