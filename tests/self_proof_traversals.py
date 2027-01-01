"""Compare actual bounded SSA traversals with folds over all signed positions.

An indexed loop with one back edge may stop early. The independent equations
specify which answer to return, including error, order and final state. Lean
checks the entry, every transition and exit and derives an adequate bound for
this result model. Separate guest proofs check the actual measure annotations.
"""
from self_proof_dispatch import PRELUDE, check_suite, projection, replay, shape
from self_proof_results import ident

PAIR_LIST = '(list Pair (tup 0 0) (tup 1 1))'
JS_ARGS = '(list J (tup 2 7 "" (list_new I) (map_new S I)))'
JS_SEQ = '(list J (tup 4 0 "" (list I 1) (map_new S I)) (tup 2 9 "clock" (list_new I) (map_new S I)))'

# Independent fold, inputs, result, mutation, loop header and observation bound.
SPEC = {
    "check.build_type_index": (
        'required (sizeW x0) (fun i m => .inr (putMap m (ir_type_entry_u x0 i) i)) (fun _ m => m) 0 emptyMap',
        '(list Index (tup 4 (list_new I)) (tup 4 (list_new I)))',
        '(map_put (map_new Index I) (tup 4 (list_new I)) 1)', (8, 4, 0), (1, "%0")),
    "bf.operands_bytes": (
        'required (sizeW x0) (fun i s => .inr (s ++ bf_operand_bytes (ir_op_u x0 i))) '
        '(fun _ s => s) 0 (bin_uleb128 (sizeW x0))',
        PAIR_LIST, 'b"020002"', (6, 4, 0), (1, "%0")),
    "hash.operands_bytes": (
        'required (sizeW x0) (fun i s => .inr (s ++ hash_operand_bytes (ir_op_u x0 i))) '
        '(fun _ s => s) 0 (bin_u32_le (sizeW x0))',
        PAIR_LIST, 'b"02000000000101"', (6, 4, 0), (1, "%0")),
    "vm.read_ops": (
        'required (sizeW x0) (fun i s => let r := vm_read_op (ir_op_u x0 i) x1 x2 x3 x4 s.2; '
        '.inr (s.1 ++ [r.1],r.2)) (fun _ s => s) 0 ([],x5)',
        f'{PAIR_LIST} (list_new I) 0 (list_new I) (map_new I I) (list_new V)',
        '(tup (list I 0 2) (list_new V))', (8, 4, 0), (1, "%0")),
    "bf.decode_n_operands": (
        'let count := if x2.slt 0 then 0 else x2; '
        'required count (fun _ s => match bf_decode_operand x0 s.2 with '
        '| .inl e => .inl (.inl e) | .inr p => .inr (s.1 ++ [p.1],p.2)) '
        '(fun _ s => .inr s) 0 ([],x1)',
        'b"0002" 0 2', f'(ok (+ S (* [Pair] I)) (tup {PAIR_LIST} 2))', (10, 4, 0), (1, "%1")),
    "wire.parse_operands_from": (
        'required (sizeW x1) (fun i acc => match wire_parse_operand x0 (sha256_word_u x1 i) with '
        '| .inl e => .inl (.inl e) | .inr p => .inr (acc ++ [p])) '
        '(fun _ acc => .inr acc) (if x2.slt 0 then 0 else x2) []',
        f'{JS_ARGS} (list I 1 0) 1', '(ok (+ S [Pair]) (list Pair (tup 2 7)))', (13, 4, 0), (1, "%0")),
    "json.skip_ws": (
        'required (sizeW x0) (fun i _ => let c := bin_byte_u x0 i; '
        'if (c == 32 || c == 10) || (c == 13 || c == 9) then .inr () else .inl i) '
        '(fun i _ => i) x1 ()',
        'b"200a0d0978" 0', '4', (10, 3, 11), (1, "%0")),
    "bin.bytes_lt": (
        'let shorter := (sizeW x0).slt (sizeW x1); '
        'required (if shorter then sizeW x0 else sizeW x1) (fun i _ => '
        'let a := bin_byte_u x0 i; let b := bin_byte_u x1 i; '
        'if a != b then .inl (a.slt b) else .inr ()) (fun _ _ => shorter) 0 ()',
        'b"01aa" b"01bb"', 'true', (11, 1, "gt"), (1, "%3")),
    "bin.bytes_to_hex": (
        'let alphabet : Octets := [48,49,50,51,52,53,54,55,56,57,97,98,99,100,101,102]; '
        'let digit := fun n => bin_slice_u alphabet n (n+1); '
        'required (sizeW x0) (fun i s => let b := bin_byte_u x0 i; '
        '.inr (s ++ (digit (b >>> 4) ++ digit (b &&& 15)))) '
        '(fun _ s => match decodeUtf8 s with | none => "" | some text => text) 0 []',
        'b"ab1f"', '"ab1f"', (10, 3, 7), (1, "%1")),
    "vm.primary_alias": (
        'let names := keys x0; required (sizeW names) (fun i _ => let name := ir_str_u names i; '
        'match x0 name with | none => .inr () | some id => if id == x1 then .inl name else .inr ()) '
        '(fun _ _ => bin_bytes_to_hex x1) 0 ()',
        '(map_put (map_new S Bytes) "name" b"07") b"07"', '"name"', (11, 1, "ne"), (1, "%1")),
    "wire.parse_i64_seq_opt": (
        'match x1 x2 with | none => .inr none | some j => let n := json_node_u x0 j; '
        'if n.1 == 0 then .inr none else if n.1 == 4 then let is := n.2.2.2.1; '
        'required (sizeW is) (fun i acc => let v := json_node_u x0 (sha256_word_u is i); '
        'if v.1 == 2 then .inr (acc ++ [v.2.1]) else .inl (.inl "E_WIRE: mock sequence element must be an integer")) '
        '(fun _ acc => .inr (some acc)) 0 [] else .inl "E_WIRE: mock sequence must be an array"',
        f'{JS_SEQ} (map_put (map_new S I) "clock" 0) "clock"',
        '(ok (+ S (+ U [I])) (some (+ U [I]) (list I 9)))', (26, 3, 0), (5, "%21")),
    "wire.parse_effects_opt": (
        'match x1 "eff" with | none => .inr 0 | some j => let n := json_node_u x0 j; '
        'if n.1 == 4 then let is := n.2.2.2.1; required (sizeW is) (fun i mask => '
        'let name := (json_node_u x0 (sha256_word_u is i)).2.2.1; let bit : W := '
        'if name == "diverge" then 1 else if name == "io.out" then 2 else if name == "fs.read" then 4 else '
        'if name == "clock" then 8 else if name == "rand" then 16 else if name == "net" then 32 else '
        'if name == "fs.write" then 64 else -1; if bit.slt 0 then .inl (.inl "E_WIRE: unknown effect name") '
        'else .inr (mask ||| bit)) (fun _ mask => .inr mask) 0 0 else .inl "E_WIRE: eff must be an array"',
        f'{JS_SEQ} (map_put (map_new S I) "eff" 0)', '(ok R<S,I> 8)', (25, 3, 4), (3, "%42")),
    "bin.parse_u32_bytes": (
        'if (sizeW x0).sle x1 then .inl "E_WIRE: empty register index" else '
        'required (sizeW x0) (fun i acc => let digit := bin_byte_u x0 i; '
        'if (48 : W).sle digit && digit.sle 57 then let v := acc * 10 + (digit - 48); '
        'if (4294967295 : W).slt v then .inl (.inl "E_WIRE: u32 index overflow") else .inr v '
        'else .inl (.inl "E_WIRE: non-digit in u32 index")) (fun _ acc => .inr acc) x1 0',
        'b"253132" 1', '(ok R<S,I> 12)', (15, 3, 11), (3, "%0")),
    "ir.remap_term": (
        'let tag := x0.1; let operand := x0.2.1; let branches := x0.2.2.1; '
        'let use := tag == 0 || (tag == 2 || tag == 3); let main := ir_remap_op operand x1; '
        'required (sizeW branches) (fun i s => let target := ir_brt_u branches i; '
        'let r := ir_remap_ops target.2 x1; .inr (s.1 ++ [(target.1,r.1)], s.2 && r.2)) '
        '(fun _ s => ((tag, (if use then main.1 else operand), s.1, x0.2.2.2), s.2)) '
        '0 ([], if use then main.2 else true)',
        '(tup 1 (tup 0 0) (list Br (tup 7 (list_new Pair))) "br") (map_new I I)',
        '(tup (tup 1 (tup 0 0) (list Br (tup 7 (list_new Pair))) "br") true)', (28, 2, 9), (1, "%14")),
}

PINS = {
    "bf.decode_n_operands": "0f8463534c47d5a099eec4232929d909b0adfce06a44c51b2fced58625dbc6e6",
    "bf.operands_bytes": "30915b622904b26635f84068a75663ef960bc9004f045c64e5b08243d31d11e7",
    "bin.bytes_lt": "b3e68f6e3465746cba5731117a05d60044009dfb916b06dff1bb17dea9eb1f27",
    "bin.bytes_to_hex": "1f4979b3aff0142225501b975abe3ce0be47ccbd3a9a8fb52e332448828e3930",
    "bin.parse_u32_bytes": "bf164c482c557837390511a1127d1c5fceec0e3fc8c21533126f1aefd8966f97",
    "check.build_type_index": "827aeacaa16a0f425cc7ea416dabff57adb0497f3a20479f21576d83eef788f9",
    "hash.operands_bytes": "8de0e68512658927cc846151c352e5361c0a462e9a3e1ee9e9b3e493b0e034a2",
    "ir.remap_term": "6297710c81ca8cb18a23a66cd6b10d6721777f2e38e7ae0fb26acc6ad80bc80d",
    "json.skip_ws": "be0869fa88aa4d31e5fb58d43f8024236991178884b51f920a3d72721fc53d17",
    "vm.primary_alias": "cac38a1a9505638dcf38f05ab825506fa02086ef3ec62d753184df280115b79b",
    "vm.read_ops": "069bd19e8664e97070a9c0f8d6a9df2cde35a80ab1a1b13a606f549db037c1d2",
    "wire.parse_effects_opt": "082321b2a61d002c49491ee2584ff60cd4cfbe6efb64ba9e3701580630f45aa0",
    "wire.parse_i64_seq_opt": "dc11161c92d6e8e97ec152edd51cb0874f604f788e4af1aa0b51815450c4dcfe",
    "wire.parse_operands_from": "b970d876cca1d1262bce2450a72b5a0289eb64f32032d6468c65366a15acfab5",
}

WALK = """
variable {S R : Type}

def steps (i stop : W) := (stop.toInt - i.toInt).toNat

def walk (body : W → S → W → Sum R (W × S × W)) :
    Nat → W → S → W → Option R
  | 0, _, _, _ => none
  | fuel+1, i, s, ghost =>
    match body i s ghost with
    | .inl r => some r
    | .inr t => walk body fuel t.1 t.2.1 t.2.2

def positions : Nat → W → List W
  | 0, _ => []
  | n+1, i => i :: positions n (i+1)

def foldUntil (advance : W → S → Sum R S) (finish : W → S → R) :
    List W → W → S → R
  | [], i, s => finish i s
  | j :: rest, _, s =>
    match advance j s with
    | .inl r => r
    | .inr t => foldUntil advance finish rest (j+1) t

def required (stop : W) (advance : W → S → Sum R S) (finish : W → S → R)
    (i : W) (s : S) : R :=
  foldUntil advance finish (positions (steps i stop) i) i s

def step (stop : W) (advance : W → S → Sum R S) (finish : W → S → R)
    (i : W) (s : S) (_ : W) : Sum R (W × S × W) :=
  if stop.sle i then .inl (finish i s) else
    match advance i s with
    | .inl r => .inl r
    | .inr t => .inr (i+1, t, stop - (i+1))

theorem advancement (stop i : W) (h : i.toInt < stop.toInt) :
    (i+1).toInt = i.toInt+1 := by
  rw [BitVec.toInt_add]
  have one : (1 : W).toInt = 1 := by decide
  rw [one]
  have lo := BitVec.le_toInt i
  have hi := BitVec.toInt_lt (x := stop)
  apply Int.bmod_eq_of_le <;> omega

theorem answer (stop : W) (advance : W → S → Sum R S) (finish : W → S → R)
    (i : W) (s : S) (ghost : W) :
    walk (step stop advance finish) (steps i stop + 1) i s ghost =
    some (required stop advance finish i s) := by
  unfold required
  generalize h : steps i stop = n
  induction n generalizing i s ghost with
  | zero =>
    have close : stop.toInt ≤ i.toInt := by unfold steps at h; omega
    simp [walk, step, BitVec.sle_eq_decide, close, positions, foldUntil]
  | succ n ih =>
    have lt : i.toInt < stop.toInt := by unfold steps at h; omega
    have less : steps (i+1) stop = n := by
      unfold steps at h ⊢
      rw [advancement stop i lt]
      omega
    rw [walk, positions, foldUntil]
    simp only [step, BitVec.sle_eq_decide, decide_eq_true_eq, ite_eq_right (Int.not_le.mpr lt)]
    cases a : advance i s with
    | inl r => rfl
    | inr t => exact ih (i+1) t (stop-(i+1)) less

theorem compareWalk (stop : W) (advance : W → S → Sum R S) (finish : W → S → R)
    (body : W → S → W → Sum R (W × S × W)) (i : W) (s : S) (ghost : W)
    (same : ∀ j t rank, body j t rank = step stop advance finish j t rank) :
    walk body (steps i stop + 1) i s ghost = some (required stop advance finish i s) := by
  have eq : body = step stop advance finish := funext fun j => funext fun t => funext (same j t)
  rw [eq]
  exact answer stop advance finish i s ghost
"""


def kernel_test(root, nodes):
    extra = {"vm.primary_alias": [("keys", "(String → Option Octets) → List String")]}
    return check_equations(root, nodes, SPEC, "Traversals", extra)


def check_equations(root, nodes, spec, label, extra):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    lines = [PRELUDE, WALK]
    claims = {"advancement", "answer", "compareWalk"}
    for name, (equation, _, _, _, traversal) in spec.items():
        fn = nodes[name]
        body, callees = projection(fn, refs, traversal)
        k = ident(name)
        args = [(ident(f["bind"]), " → ".join(map(shape, [*f["in"], f["out"]]))) for f in callees]
        args.extend(extra.get(name, ()))
        args += [(f"x{i}", shape(t)) for i, t in enumerate(fn["in"])]
        params = " ".join(f"({n} : {t})" for n, t in args)
        values = " ".join(n for n, _ in args)
        result = shape(fn["out"])
        if traversal:
            state = " × ".join(map(shape, fn["body"]["b"][traversal[0]]["p"][1:-1])) or "Unit"
            equation = equation.replace("required ", f"required (S := {state}) (R := {result}) ")
        else:
            body = f"some ({body} : {result})"
        lines.append(f"def observed_{k} {params} : Option {result} :=\n  {body}")
        lines.append(f"def required_{k} {params} : {result} :=\n  {equation}")
        lines.append(f"""theorem result_{k} {params} :
    observed_{k} {values} = some (required_{k} {values}) := by
  unfold observed_{k} required_{k}
  try dsimp only
  {("repeat (rw [apply_ite some]; apply ite_congr rfl; intro; rfl; intro)" if name.endswith(".inst_bytes") else "")}
  repeat' first | rfl | apply compareWalk | split
  all_goals
    intro j t rank
    dsimp only [step]
    repeat' first | rfl | split
""")
        claims.add("result_" + k)
    lines.extend("#print axioms " + n for n in sorted(claims))
    return replay(root, label, lines, claims, "fold_results_under_shared_typed_operations_and_pure_calls")


def check_traversals(cli, guest, root, module, lean):
    return check_suite(cli, guest, root, module, lean, SPEC, PINS, kernel_test, "traversals", __file__)
