"""Ordered type interning and error propagation on the guarded compiler bytes.

These compare exact results of each parser under shared, typed interpretations
of its calls. The kernel checks the folds over signed positions. External
parsing conventions, helper semantics, memory use and runtimes are separate.
"""
from pathlib import Path
import json
import os
import re
import subprocess

from guarantees import digest, require
from self_proof_dispatch import MOCK, PRELUDE, TYPES, mutant, projection, replay, shape
from self_proof_lean import VERSION
from self_proof_modules import INDEXED, Indexed
from self_proof_results import ident
from self_proof_traversals import WALK

INIT = "wire.init_type_pool"
TYPES_LIST = "wire.parse_type_list"
REGION = "wire.parse_opt_region"
BLOCK = "wire.parse_block"
INST = "wire.parse_inst"
DECL = "wire.parse_decl"
DOC = "wire.parse_document"

PINS = {
    INIT: "4823ccc89c435a43449cffb72ffdecdfcb156c641ddd2dbbceed1be9c22ab53f",
    TYPES_LIST: "f1ff942067f9322ea9a1feaea0272f6babcd9dc65fd79173d53144772001656c",
    REGION: "4dd60888cdab25b4e41a63ca2439ce380c10cedb2a6b70d8ecb08ce66453e88b",
    BLOCK: "579de593380f05d324f4df8c876edba5c18532854081e95421a7bf9204e76e5f",
    INST: "97c9b7bc0556100dd4782ed0a271b00ebecb336967e1c13f497d2c4b72e93aac",
    DECL: "fd2ae3fee06b85acb638e6dc98f899b52ada7bb6e29846db136cacb25fea8100",
    DOC: "778c08601409f306a4d0e95e3d686cad5c825c0817629b13e0887fa929abb751",
}

# Explicit examples use the real callee graph, including pool updates,
# type parameters, instructions, declaration defaults and an alias.
def json_cell(tag, *, number=0, text="", members=(), keys=None):
    fields = "(map_new S I)"
    for name, value in (keys or {}).items():
        fields = f'(map_put {fields} "{name}" {value})'
    array = "(list I" + "".join(" " + str(i) for i in members) + ")"
    return f'(tup {tag} {number} "{text}" {array} {fields})'


def arena(*nodes):
    return "(list J " + " ".join(nodes) + ")"


def pool(*tags):
    ts = "(list Index"
    ids = "(map_new Index I)"
    for i, tag in enumerate(tags):
        entry = f"(tup {tag} (list_new I))"
        ts += " " + entry
        ids = f"(map_put {ids} {entry} {i})"
    return ts + ")", ids


BASE, TABLE = pool(0, 1, 2, 3, 4)
NUMBERS = arena(json_cell(3, text="i64"), json_cell(3, text="bool"), json_cell(4, members=(0, 1)))
CODE = arena(json_cell(5, keys={"p": 1, "loop": 3, "t": 4, "i": 6}),
             json_cell(4, members=(2,)), json_cell(3, text="i64"), json_cell(1, number=1),
             json_cell(4, members=(5,)), json_cell(3, text="ret"), json_cell(4, members=(7,)),
             json_cell(4, members=(8, 9, 10)), json_cell(2, number=7), json_cell(3, text="const_str"),
             json_cell(3, text="hello"), json_cell(4, members=(0,)))
ARGS = '(list_new Index) (map_new Index I) (map_put (map_new S Pair) "const_str" (tup 5 6))'
ITEM = '(tup 7 5 0 0 0 "hello" b"" 0 "" b"" (list_new Pair))'
BASIC = (f'(tup (list I 0) true (none O<Pair>) (none O<Pair>) (list Inst {ITEM}) '
         '(tup 0 (tup 0 0) (list_new Br) ""))')
MASTER = arena(json_cell(5, keys={"bind": 1, "k": 2}), json_cell(3, text="run"), json_cell(3, text="test"))
TEST = (f'(tup b"" (some O<S> "run") 1 (list_new I) 0 0 (list_new Bytes) '
        f'(none Region) (none Region) (none Region) (none Region) {MOCK})')
WIRE = b'{"ir_version":2,"declarations":[{"bind":"run","k":"test"}],"aliases":{"public":"run"}}'
TESTS = {
    INIT: (f'{NUMBERS} (map_put (map_new S I) "type_pool" 2)',
           f'(ok (+ S (* [Index] {{Index I}})) (tup {BASE} '
           f'(map_put (map_put {TABLE} (tup -1 (list I 0)) 2) (tup -1 (list I 1)) 1)))', (20, 2, -2)),
    TYPES_LIST: (f'{NUMBERS} (list I 0 1) (list_new Index) (map_new Index I)',
                 f'(ok (+ S (* [I] [Index] {{Index I}})) (tup (list I 0 1) {" ".join(pool(2, 1))}))', (15, 3, 7)),
    INST: (f'{CODE} 7 {ARGS}', f'(ok (+ S (* Inst [Index] {{Index I}})) (tup {ITEM} {" ".join(pool())}))',
           (54, 7, "%27")),
    BLOCK: (f'{CODE} 0 {ARGS}', f'(ok (+ S (* Block [Index] {{Index I}})) (tup {BASIC} {" ".join(pool(2))}))',
            (67, 3, False)),
    REGION: (f'{CODE} (map_put (map_new S I) "body" 11) "body" {ARGS}',
             f'(ok (+ S (* Region [Index] {{Index I}})) (tup (some Region (list Block {BASIC})) {" ".join(pool(2))}))',
             (33, 4, "%24")),
    DECL: (f'{MASTER} 0 {ARGS}', f'(ok (+ S (* Node [Index] {{Index I}})) (tup {TEST} {" ".join(pool())}))',
           (31, 3, 0)),
    DOC: (f'b"{WIRE.hex()}"', f'(ok (+ S (* S [Index] [Node] {{S S}})) (tup "anonymous" {BASE} '
          f'(list Node {TEST}) (map_put (map_new S S) "public" "run")))', (66, 5, "%44")),
}


def check_wire_results(cli, guest, root, module, lean, guarded):
    def run(*args, fail=False):
        proc = subprocess.run([cli, *args, "--json", "--full"], text=True, stdout=subprocess.PIPE,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest)), timeout=120)
        data = json.loads(proc.stdout)
        require(proc.returncode == int(fail) and not data.get("omitted"),
                (args, proc.returncode, str(data.get("diagnostics") or
                 [t for t in data.get("tests", []) if t["status"] != "passed"])[:900]))
        return data

    def exercise(path, program, fail):
        report = run("run", path, "--no-cache", fail=fail)
        tests = report["tests"]
        require(report["program_id"] == program and report["success"] is not fail
                and report["status"] == "complete" and not report["diagnostics"] and len(tests) == len(PINS)
                and {t["name"] for t in tests} == {"answer." + k for k in PINS}, "missing parser examples")
        for t in tests:
            require((t["status"] == "failed" and t["diagnostic"]["code"] == "E_TEST_ASSERT")
                    if fail else t["status"] == "passed", t)

    linked = root / "guarded/progress.bf"
    inputs = [cli, guest, linked, Path(__file__), Path(__file__).with_name("self_proof_dispatch.py"),
              Path(__file__).with_name("self_proof_modules.py")]
    before = list(map(digest, inputs))
    require(before[2] == guarded["candidate_sha256"] and TESTS.keys() == PINS.keys()
            and all(guarded["proved_functions"].get(name) == pin for name, pin in PINS.items()),
            "missing strict guarded parser evidence")
    view = run("inspect", linked)
    require(view["program_id"] == guarded["program_id"] and not view["partial"], "wrong guarded compiler")
    nodes = {f["bind"]: f for f in view["declarations"] if f["k"] == "fn"}
    source, image = (root / ("wire-results" + ext) for ext in (".bfc", ".bf"))
    imports = " ".join("@" + k for k in PINS)
    examples = [f"test answer.{k}: (assert (== (@{k} {args}) {want}))"
                for k, (args, want, _) in TESTS.items()]
    source.write_text(f'!bf2 parsers\n!use "{linked.name}" ({imports})\n' + TYPES + "\n".join(examples) + "\n")
    built = run("assemble", source, image, "--link", linked)
    clean = run("inspect", image)
    require(built["success"] and not built["diagnostics"] and built["guest"]["cross_checked"]
            and built["guest"]["compiler_sha256"] == digest(guest) and built["guest"]["sha256"] == digest(image)
            and built["program_id"] == built["guest"]["program_id"] == clean["program_id"] and not clean["partial"],
            "unverified parser inputs")
    for name, pin in PINS.items():
        original = nodes[name]
        loaded, = [f for f in clean["declarations"] if f.get("bind") == name]
        require(set(original) == {"k", "bind", "in", "out", "eff", "body", "node_id"} and not original["eff"]
                and original["node_id"] == pin and view["aliases"][name] == "#" + pin == clean["aliases"][name]
                and json.dumps(original, sort_keys=True) == json.dumps(loaded, sort_keys=True), name)
    exercise(image, clean["program_id"], False)

    cases = {k: (None, *t) for k, t in TESTS.items()}
    wire = run("inspect", image, "--source")
    bad = []
    for f in wire["declarations"]:
        if f.get("bind") in PINS:
            bad.append(dict(mutant(f, cases), bind="wrong." + f["bind"]))
        elif f["k"] == "test":
            name = f["bind"].removeprefix("answer.")
            call, = [i for b in f["body"]["b"] for i in b["i"] if i[1] == "call"]
            require(call[2] == "@" + name, name)
            call[2] = "@wrong." + name
    wire["declarations"].extend(bad)
    changed, binary = (root / ("wire-results-wrong" + ext) for ext in (".bf2.json", ".bf"))
    changed.write_text(json.dumps(wire))
    made = run("self-build", changed, binary, "--compiler", guest, "--cross-check")
    wrong = run("inspect", binary)
    require(made["success"] and made["cross_checked"] and made["compiler_sha256"] == digest(guest)
            and made["wire_sha256"] == digest(changed) and made["sha256"] == digest(binary)
            and not wrong["partial"] and wrong["program_id"] == made["program_id"], "invalid parser controls")
    for name, pin in PINS.items():
        candidate, = [f for f in wrong["declarations"] if f.get("bind") == "wrong." + name]
        expected = dict(mutant(nodes[name], cases), bind="wrong." + name, node_id=candidate["node_id"])
        require(candidate["node_id"] != pin and json.dumps(candidate, sort_keys=True)
                == json.dumps(expected, sort_keys=True), ("wrong parser mutant", name))
    exercise(binary, made["program_id"], True)
    evidence = kernel_test(root, nodes, cases) if lean else None
    require(before == list(map(digest, inputs)), "changed parser proof inputs")
    return dict(covered=PINS, kernel=evidence, examples=len(TESTS), rejected_mutants=len(bad),
                strict_scope=guarded["proof_scope"], program_id=guarded["program_id"], fixture_sha256=digest(source),
                wrong_image_sha256=digest(binary), harness_sha256=before[3], projector_sha256=before[4:])


class ParserIndex(Indexed):
    """The pool loop forwards the index and table as block parameters."""

    def enter(self, head, env, params, actual, emit):
        if self.fn["bind"] != INIT:
            return super().enter(head, env, params, actual, emit)
        block = self.blocks[head]
        slots = block["p"]
        require(head == 7 and set(block) == {"p", "loop", "dec", "i", "t"}
                and slots[0] == slots[-1] == "i64" and len(slots) == len(params) == 3
                and block["loop"] is True and block["dec"] == "^2"
                and block["i"] == [[18, "lt", "^0", "%17"]]
                and block["t"] == ["br", "%18", [8, "^0", "^1"], [9, "^1"]]
                and self.blocks[8]["p"] == slots[:2] and self.blocks[9]["p"] == slots[1:2]
                and self.defs["%17"] == ["list_len", "%14"], block)
        if self.stack:
            require(self.stack == [head] and self.defs[params[0]] == ["wadd", "^0", 1]
                    and self.defs[params[2]] == ["wsub", "%17", params[0]]
                    and self.blocks[8]["t"] == ["jmp", [head, *params]]
                    and self.blocks[8]["i"][-2][0] == int(params[0][1:]), params)
            return f"(Sum.inr {actual[1]})"
        require(params[0] == 0 and params[-1] == "%17", params)
        finish = emit(9, env, ["table"])
        self.stack.append(head)
        advance = emit(8, env, ["index", "table"])
        self.stack.pop()
        return (f"(indexed (S := {shape(slots[1])}) {env['%17'][0]} (fun index table => {advance}) "
                f"(fun _ table => {finish}) {actual[0]} {actual[1]} {actual[2]})")


LAYOUT = """
abbrev Ty := W × List W
abbrev Pool := List Ty
abbrev Table := Ty → Option W
abbrev Value (T : Type) := T × Pool × Table
abbrev Parsed (T : Type) := Sum String (Value T)
abbrev Operand := W × W
abbrev Instruction := W × W × W × W × W × String × Octets × W × String × Octets × List Operand
abbrev Term := W × Operand × List (W × List Operand) × String
abbrev Basic := List W × Bool × Option Operand × Option Operand × List Instruction × Term
abbrev Blocks := Option (List Basic)
abbrev Mocks := Option (List W) × Option (List W) × (String → Option Octets) × (String → Option Octets)
abbrev Decl := Octets × Option String × W × List W × W × W × List Octets × Blocks × Blocks × Blocks × Blocks × Mocks
abbrev Document := Sum String (String × Pool × List Decl × (String → Option String))
theorem ltContinue (i n : W) : i.slt n = !(n.sle i) := by
  rw [BitVec.slt_eq_decide, BitVec.sle_eq_decide]
  by_cases h : i.toInt < n.toInt
  · simp [h, Int.not_le.mpr h]
  · simp [h, Int.le_of_not_gt h]
"""

POOL = """
  match x1 "type_pool" with
  | none => .inr type_pool_init
  | some key =>
    let spec := json_node_u x0 key
    if spec.1 == 4 then
      match wire_parse_type_list x0 spec.2.2.2.1 type_pool_init.1 type_pool_init.2 with
      | .inl e => .inl e
      | .inr parsed =>
        required (S := Table) (sizeW parsed.1)
          (fun i ids => .inr (putMap ids (-1,[i]) (sha256_word_u parsed.1 i)))
          (fun _ ids => .inr (parsed.2.1,ids)) 0 parsed.2.2
    else .inl "E_WIRE: type_pool must be an array"
"""

SEQUENCE = """
  required (S := Value (List W)) (sizeW x1)
    (fun i s =>
      match wire_parse_type x0 (sha256_word_u x1 i) s.2.1 s.2.2 with
      | .inl e => .inl (.inl e)
      | .inr value => .inr (s.1 ++ [value.1],value.2.1,value.2.2))
    (fun _ s => .inr (s.1,s.2.1,s.2.2)) 0 ([],x2,x3)
"""

OPTIONAL = """
  let parse : List W → Parsed Blocks := fun ids =>
    if (1 : W).sle (sizeW ids) then
      required (S := Value (List Basic)) (sizeW ids)
        (fun i s =>
          match wire_parse_block x0 (sha256_word_u ids i) s.2.1 s.2.2 x5 with
          | .inl e => .inl (.inl e)
          | .inr b => .inr (s.1 ++ [b.1],b.2.1,b.2.2))
        (fun _ s => .inr (some s.1,s.2.1,s.2.2)) 0 ([],x3,x4)
    else .inl "E_WIRE: empty region"
  match x1 x2 with
  | none => .inr (none,x3,x4)
  | some key =>
    let region := json_node_u x0 key
    if region.1 == 0 then .inr (none,x3,x4)
    else if region.1 == 5 then
      match region.2.2.2.2 "b" with
      | none => .inl "E_WIRE: region object missing 'b'"
      | some b => parse (json_node_u x0 b).2.2.2.1
    else parse region.2.2.2.1
"""

BASIC_BLOCK = """
  let block := json_node_u x0 x1
  let fields := block.2.2.2.2
  let afterParams : List W → Pool → Table → Parsed Basic := fun params pool ids =>
    let afterFlag : Bool → Parsed Basic := fun flag =>
      match wire_parse_opt_operand_field x0 fields "inv" with
      | .inl e => .inl e
      | .inr inv =>
        match wire_parse_opt_operand_field x0 fields "dec" with
        | .inl e => .inl e
        | .inr dec =>
          let finish : List Instruction → Pool → Table → Parsed Basic := fun code out names =>
            match fields "t" with
            | none => .inl "E_WIRE: basic block missing 't'"
            | some t =>
              match wire_parse_terminator x0 t with
              | .inl e => .inl e
              | .inr term => .inr ((params,flag,inv,dec,code,term),out,names)
          match fields "i" with
          | none => finish [] pool ids
          | some key =>
            let seq := json_node_u x0 key
            let items := seq.2.2.2.1
            if seq.1 == 4 then
              required (S := Value (List Instruction)) (sizeW items)
                (fun j s =>
                  match wire_parse_inst x0 (sha256_word_u items j) s.2.1 s.2.2 x4 with
                  | .inl e => .inl (.inl e)
                  | .inr step => .inr (s.1 ++ [step.1],step.2.1,step.2.2))
                (fun _ s => finish s.1 s.2.1 s.2.2) 0 ([],pool,ids)
            else .inl "E_WIRE: i must be an array"
    match fields "loop" with
    | none => afterFlag false
    | some key => afterFlag ((json_node_u x0 key).2.1 == 1)
  if block.1 == 5 then
    match fields "p" with
    | none => afterParams [] x2 x3
    | some key =>
      let seq := json_node_u x0 key
      if seq.1 == 4 then
        match wire_parse_type_list x0 seq.2.2.2.1 x2 x3 with
        | .inl e => .inl e
        | .inr p => afterParams p.1 p.2.1 p.2.2
      else .inl "E_WIRE: p must be an array"
  else .inl "E_WIRE: basic block must be object"
"""

DOCUMENT = """
  match json_parse x0 with
  | .inl e => .inl e
  | .inr parsed =>
    let arena := parsed.2
    let root := json_node_u arena parsed.1
    let fields := root.2.2.2.2
    let document : String → Document := fun name =>
      match fields "declarations" with
      | none => .inl "E_WIRE: missing declarations"
      | some key =>
        let seq := json_node_u arena key
        if seq.1 == 4 then
          match wire_init_type_pool arena fields with
          | .inl e => .inl e
          | .inr start =>
            let decls := seq.2.2.2.1
            required (S := Value (List Decl)) (sizeW decls)
              (fun i s =>
                match wire_parse_decl arena (sha256_word_u decls i) s.2.1 s.2.2 wire_opcode_table with
                | .inl e => .inl (.inl e)
                | .inr d => .inr (s.1 ++ [d.1],d.2.1,d.2.2))
              (fun _ s =>
                match fields "aliases" with
                | none => .inr (name,s.2.1,s.1,emptyMap)
                | some aliasIndex =>
                  let aliases := json_node_u arena aliasIndex
                  if aliases.1 == 5 then
                    let lookup := aliases.2.2.2.2
                    let keys := textKeys lookup
                    required (S := String → Option String) (sizeW keys)
                      (fun j table =>
                        match readAt keys j with
                        | none => .inl (.inl "E_WIRE: alias key")
                        | some src =>
                          match lookup src with
                          | none => .inl (.inl "E_WIRE: alias val")
                          | some idx =>
                            let dest := json_node_u arena idx
                            if dest.1 == 3 then .inr (putMap table src dest.2.2.1)
                            else .inl (.inl "E_WIRE: alias target must be a string"))
                      (fun _ table => .inr (name,s.2.1,s.1,table)) 0 emptyMap
                  else .inl "E_WIRE: aliases must be an object")
              0 ([],start.1,start.2)
        else .inl "E_WIRE: declarations must be an array"
    if root.1 == 5 then
      match fields "ir_version" with
      | none => .inl "E_WIRE: missing ir_version"
      | some id =>
        let version := json_node_u arena id
        if version.1 == 2 && version.2.1 == 2 then
          match fields "name" with
          | none => document "anonymous"
          | some j => document (json_node_u arena j).2.2.1
        else .inl "E_IR_VERSION: expected ir_version 2"
    else .inl "E_WIRE: root must be object"
"""

# The type map returned by each field flows into its successor. Only the
# last pool and map are returned, along with the four individual regions.
DECLARATION = """
  let fields := (json_node_u x0 x1).2.2.2.2
  let field := fun i => (json_node_u x0 i).2.2.1
  let named : Option String → Parsed Decl := fun name =>
    let kind : String → Parsed Decl := fun k =>
      let test := k == "test"
      let inputs : List W → Pool → Table → Parsed Decl := fun args pool ids =>
        let output : W → Pool → Table → Parsed Decl := fun result p m =>
          accept (wire_parse_effects_opt x0 fields) fun effects =>
          accept (wire_parse_opt_region x0 fields "dec" p m x4) fun dec =>
          accept (wire_parse_opt_region x0 fields "pre" dec.2.1 dec.2.2 x4) fun pre =>
          accept (wire_parse_opt_region x0 fields "post" pre.2.1 pre.2.2 x4) fun post =>
          accept (wire_parse_opt_region x0 fields "body" post.2.1 post.2.2 x4) fun body =>
          accept (wire_parse_mocks_opt x0 fields) fun mocks =>
          .inr (([],name,(if test then 1 else 0),args,result,effects,[],
                 dec.1,pre.1,post.1,body.1,mocks),body.2.1,body.2.2)
        match fields "out" with
        | none => if test then output 0 pool ids else .inl "E_WIRE: fn missing 'out'"
        | some index =>
          accept (wire_parse_type x0 index pool ids) fun t =>
          output t.1 t.2.1 t.2.2
      if k == "fn" || test then
        match fields "in" with
        | none => inputs [] x2 x3
        | some i =>
          let seq := json_node_u x0 i
          if seq.1 == 4 then
            accept (wire_parse_type_list x0 seq.2.2.2.1 x2 x3) fun ts =>
            inputs ts.1 ts.2.1 ts.2.2
          else .inl "E_WIRE: in must be an array"
      else .inl "E_WIRE: unknown kind"
    match fields "k" with
    | none =>
      match fields "kind" with
      | none => .inl "E_WIRE: missing declaration 'k'"
      | some i => kind (field i)
    | some i => kind (field i)
  match fields "bind" with
  | none =>
    match fields "name" with
    | none => named none
    | some i => named (some (field i))
  | some i => named (some (field i))
"""

# Opcode class controls arity, payload format, type consumption and the
# first explicit operand. Preserve the first error and both target fields.
INSTRUCTION = """
  let array := json_node_u x0 x1
  let xs := array.2.2.2.1
  let atIndex := sha256_word_u xs
  let len := sizeW xs
  if array.1 == 4 && (2 : W).sle len then
    accept (wire_parse_u32_json x0 (atIndex 0)) fun dst =>
    let name := json_node_u x0 (atIndex 1)
    if name.1 == 3 then
      match x4 name.2.2.1 with
      | none => .inl "E_WIRE: unknown opcode"
      | some info =>
        let opcode := info.1
        let k := info.2
        let count := len - 2
        let first := json_node_u x0 (atIndex 2)
        let argNum := wire_parse_u32_json x0 (atIndex 2)
        let ty := fun pos => wire_parse_type x0 (atIndex pos) x2 x3
        let args := wire_parse_operands_from x0 xs
        let plain : W → W → List Operand → Parsed Instruction := fun field tag operands =>
          .inr ((dst,opcode,field,0,0,"",[],tag,"",[],operands),x2,x3)
        let typed : W → Value W → List Operand → Parsed Instruction := fun field t operands =>
          .inr ((dst,opcode,field,t.1,0,"",[],0,"",[],operands),t.2.1,t.2.2)
        if k.sle 5 then
          if k == 5 || count == k - 1 then
            accept (args 2) fun operands => plain 0 (if opcode == 96 then 1 else 0) operands
          else .inl "E_WIRE: wrong operand count for opcode"
        else if k == 6 then
          if count == 1 && first.1 == 3 then
            .inr ((dst,opcode,0,0,0,first.2.2.1,[],0,"",[],[]),x2,x3)
          else .inl "E_WIRE: const_str expects 1 string"
        else if k == 7 then
          if count == 1 && first.1 == 3 then
            accept (bin_hex_to_bytes first.2.2.1) fun bytes =>
            .inr ((dst,opcode,0,0,0,"",bytes,0,"",[],[]),x2,x3)
          else .inl "E_WIRE: const_bytes expects 1 hex string"
        else if k == 8 then
          if count == 2 then
            accept argNum fun field =>
            accept (args 3) (plain field 0)
          else .inl "E_WIRE: proj expects 2 args"
        else if k == 9 then
          if count == 3 then
            accept argNum fun tag =>
            accept (ty 3) fun typ =>
            accept (args 4) (typed tag typ)
          else .inl "E_WIRE: inj expects 3 args"
        else if k == 10 then
          if count == 1 then accept (ty 2) fun typ => typed 0 typ []
          else .inl "E_WIRE: list_new expects 1 type"
        else if k == 11 then
          if (1 : W).sle count then
            accept (ty 2) fun typ =>
            accept (args 3) (typed 0 typ)
          else .inl "E_WIRE: list_of expects type"
        else if k == 12 then
          if count == 2 then
            accept (ty 2) fun key =>
            accept (wire_parse_type x0 (atIndex 3) key.2.1 key.2.2) fun value =>
            .inr ((dst,opcode,0,key.1,value.1,"",[],0,"",[],[]),value.2.1,value.2.2)
          else .inl "E_WIRE: map_new expects 2 types"
        else if k == 13 then
          if (1 : W).sle count && first.1 == 3 then
            accept (wire_parse_call_target_str first.2.2.1) fun target =>
            accept (args 3) fun operands =>
            .inr ((dst,opcode,0,0,0,"",[],target.1,target.2.1,target.2.2,operands),x2,x3)
          else .inl "E_WIRE: call requires target string"
        else if k == 14 then
          if (1 : W).sle count then
            accept argNum fun index =>
            accept (args 3) (plain index 2)
          else .inl "E_WIRE: call_scc requires index"
        else if (2 : W).sle count then
          accept argNum fun id =>
          accept (ty 3) fun typ =>
          accept (args 4) (typed id typ)
        else .inl "E_WIRE: hole requires id and type"
    else .inl "E_WIRE: opcode must be a string"
  else .inl "E_WIRE: instruction must be [dst, op, ...]"
"""

EQUATIONS = {INIT: POOL, TYPES_LIST: SEQUENCE, REGION: OPTIONAL, BLOCK: BASIC_BLOCK,
             DECL: DECLARATION, INST: INSTRUCTION, DOC: DOCUMENT}

ACCEPT = """
macro "accept " x:term:max ppSpace f:term : term =>
  `(match ($x) with | .inl e => .inl e | .inr a => ($f) a)
"""


def comparison(fn, refs, equation):
    indexed = ParserIndex(fn)
    body, callees = projection(fn, refs, indexed=indexed)
    args = [(ident(d["bind"]), " → ".join(map(shape, [*d["in"], d["out"]]))) for d in callees]
    args.extend(indexed.keys.items())
    args.extend((f"x{i}", shape(t)) for i, t in enumerate(fn["in"]))
    params = " ".join(f"({n} : {t})" for n, t in args)
    values = " ".join(n for n, _ in args)
    key = ident(fn["bind"])
    result = shape(fn["out"])
    rewrite = 'simp only [indexedEquation]' if any(b.get("loop") for b in fn["body"]["b"]) else 'skip'
    return f"""
def observed_{key} {params} : {result} :=
  {body}

def required_{key} {params} : {result} :=
{equation}

theorem result_{key} {params} : observed_{key} {values} = required_{key} {values} := by
  unfold observed_{key} required_{key}
  {rewrite}
  all_goals with_reducible rfl
"""


def kernel_test(root, nodes, cases):
    require(EQUATIONS.keys() == PINS.keys(), "missing parser equations")
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    lines = [PRELUDE, WALK, INDEXED, LAYOUT, ACCEPT]
    claims = {"advancement", "answer", "indexedEquation", "ltContinue"}
    wrong = list(lines)
    for name, equation in EQUATIONS.items():
        lines.append(comparison(nodes[name], refs, equation))
        wrong.append(comparison(mutant(nodes[name], cases), refs, equation))
        claims.add("result_" + ident(name))
    lines.extend("#print axioms " + name for name in sorted(claims))
    evidence = replay(root, "WireResults", lines, claims, "guarded_parser_equations_under_typed_calls_and_key_order")
    script = root / "WrongWireResults.lean"
    text = "\n".join(wrong) + "\n"
    script.write_text(text)
    attempted = {i for i, line in enumerate(text.splitlines(), 1) if line.strip() == "all_goals with_reducible rfl"}
    proc = subprocess.run(["lean", "+" + VERSION, script.name], cwd=root, env=dict(os.environ, LEAN_PATH=str(root)),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90, text=True)
    errors = re.findall(r"^WrongWireResults\.lean:(\d+):\d+: error: Tactic `rfl` failed:", proc.stdout, re.M)
    require(proc.returncode == 1 and len(errors) == proc.stdout.count("error:") == len(PINS)
            and {int(n) for n in errors} == attempted and "sorry" not in proc.stdout, proc.stdout[:600])
    return dict(evidence, failed_comparisons=sorted(PINS), wrong_test_sha256=digest(script))
