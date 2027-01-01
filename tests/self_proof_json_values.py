"""Check the guarded recursive JSON value result, including both container loops.

The string, integer, whitespace and slicing operations have shared typed
semantics. This checks the composition and full recursion of the value parser.
It does not turn a permissive token reader into a JSON grammar guarantee.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from guarantees import digest, require
from self_proof_dispatch import PRELUDE, projection, replay, shape
from self_proof_guarded import IMAGE, PROGRAM
from self_proof_decimal import NAME, NEW, VALUE, SHARED, SKIP

STRING = "json.parse_string"
PUSH = "json.push_node"
SLICE = "bin.slice_u"
PINS = {
    VALUE: SHARED[VALUE],
    STRING: "f256b1f04f2134eb3352679e52665d7c6aa0541355ddf070889b73ca359da563",
    PUSH: "15ccc267aad0411914f6b113989c01c551db642feec6d4cc8e70fe8cee3f3226",
    SLICE: "67f92989bad0b45d94a543d4a8e3c2fb2673df6c0c8523f716cfdabb3d9aaffb",
    SKIP: SHARED[SKIP], NAME: NEW,
}


class Containers:
    """Project both checked loop headers and translate the two exact rank latches."""

    def __init__(self, fn):
        blocks = fn["body"]["b"]
        self.active = None
        self.headers = {}
        msg = "E_WIRE: invalid JSON cursor progress"
        require(blocks[57] == dict(p=[], i=[[199, "const_str", msg], [200, "inj", 0, fn["out"], "%199"]],
                                   t=["ret", "%200"]), "unexpected guard rejection")
        for head, latch, rank, reg in ((13, 60, 42, 203), (28, 61, 100, 207)):
            h = blocks[head]
            types = h["p"]
            old, new = f"%{rank}", f"%{reg}"
            require(set(h) == {"i", "p", "t", "loop", "dec"} and h["loop"] is True
                    and h["dec"] == old and len(types) == 4 and types[0] == types[-1] == "i64"
                    and h["i"][:4] == [[rank-3+i, "copy", f"^{i}"] for i in range(4)], head)
            require(blocks[latch] == dict(p=types, i=[
                [reg, "copy", "^3"], [reg+1, "ge", new, 0], [reg+2, "lt", new, old],
                [reg+3, "and", f"%{reg+1}", f"%{reg+2}"]],
                t=["br", f"%{reg+3}", [head, "^0", "^1", "^2", new], [57]]), "changed backedge guard")
            # The Lean loop operator tests this exact conjunction and sends a
            # refusal to block 57. Keep the four actual incoming SSA operands.
            blocks[latch] = dict(p=types, i=[], t=["jmp", [head, "^0", "^1", "^2", "^3"]])
            self.headers[head] = (len(blocks), shape(types[1]))
            blocks.append(dict(p=types, i=h["i"], t=h["t"]))

    def result(self, value):
        return f"Sum.inl {value}" if self.active else value

    def enter(self, head, env, params, actual, emit):
        pos, fields, arena, rank = actual
        if self.active:
            require(head == self.active and params == ["^0", "^1", "^2", "^3"], "mixed container loop")
            return f"Sum.inr ({pos}, ({fields}, {arena}), {rank})"
        self.active = head
        block, ty = self.headers[head]
        body = emit(block, env, ["index", "state.1", "state.2", "rank"])
        self.active = None
        return (f"(collect exhausted (fun (index : W) (state : {ty} × Nodes) (rank : W) => {body}) "
                f"{pos} ({fields}, {arena}) {rank})")


CONTAINERS = """
abbrev Keys := String → Option W
abbrev Nodes := List (W × W × String × List W × Keys)
abbrev Value := W × W × Nodes
abbrev Result := Sum String Value
abbrev Parser := Octets → W → Nodes → Result
abbrev Transition (S : Type) := Sum Result (W × S × W)
abbrev Action (S : Type) := W → S → W → Transition S

structure Readers where
  skip : Octets → W → W
  int : Octets → W → Sum String (W × W)
  str : Octets → W → Sum String (String × W)
  slice : Octets → W → W → Octets

def stalled : Result := .inl "E_WIRE: invalid JSON cursor progress"
def smaller (next old : W) := (0 : W).sle next && next.slt old

variable {S : Type}

def iterate (exhausted : Result) (body : Action S) : Nat → W → S → W → Result
  | 0, _, _, _ => exhausted
  | fuel+1, i, s, rank =>
    match body i s rank with
    | .inl r => r
    | .inr (j,t,next) =>
      if smaller next rank then iterate exhausted body fuel j t next else stalled

def collect (fallback : Result) (body : Action S) (i : W) (s : S) (rank : W) :=
  iterate fallback body (rank.toInt.toNat + 1) i s rank

theorem backEdge (next rank : W) (safe : smaller next rank = true) :
    next.toInt.toNat < rank.toInt.toNat := by
  simp only [smaller, Bool.and_eq_true, BitVec.slt_eq_decide, BitVec.sle_eq_decide, decide_eq_true_eq,
             show (0 : W).toInt = 0 by decide] at safe
  omega

theorem stableLoop (a b : Result) (body : Action S) (fuel extra : Nat) (i : W) (s : S) (rank : W)
    (enough : rank.toInt.toNat < fuel) (also : rank.toInt.toNat < extra) :
    iterate a body fuel i s rank = iterate b body extra i s rank := by
  induction fuel generalizing extra i s rank with
  | zero => omega
  | succ fuel ih =>
    cases extra with
    | zero => omega
    | succ extra =>
      rw [iterate,iterate]
      cases body i s rank with
      | inl r => rfl
      | inr rest =>
        rcases rest with ⟨j,t,next⟩
        dsimp only
        split
        · rename_i h
          have := backEdge next rank h
          exact ih _ _ _ _ (by omega) (by omega)
        · rfl

theorem noLoopCutoff (fallback : Result) (body : Action S) (i : W) (s : S) (rank : W) :
    collect fallback body i s rank = collect stalled body i s rank :=
  stableLoop _ _ _ _ _ _ _ _ (by omega) (by omega)

-- Eliminate both the artificial stopping answer and the fuel from a loop step.
theorem collectStep (body : Action S) (i : W) (s : S) (rank : W) :
    collect stalled body i s rank =
      match body i s rank with
      | .inl r => r
      | .inr (j,t,next) =>
        if smaller next rank then collect stalled body j t next else stalled := by
  unfold collect
  rw [iterate]
  cases body i s rank with
  | inl r => rfl
  | inr state =>
    rcases state with ⟨j,t,next⟩
    dsimp only
    split
    · rename_i h
      exact stableLoop _ _ _ _ _ _ _ _ (backEdge _ _ h) (by omega)
    · rfl
"""


REQUIRED = """
abbrev Elements := List W × Nodes
abbrev Members := Keys × Nodes
abbrev Request (A : Type) := W → Nodes → (Value → Transition A) → Transition A

def remaining (bytes : Octets) (i : W) : W :=
  let left := sizeW bytes - i
  if left.slt 0 then 0 else left

def request (again : Parser) (xs : Octets) (parent : W) : Request S :=
  fun i nodes thenDo =>
    if (remaining xs i).slt (remaining xs parent) then
      match again xs i nodes with
      | .inl e => .inl (.inl e)
      | .inr v => thenDo v
    else .inl stalled

def appendValue (nodes : Nodes) (pos tag num : W) (s : String) (items : List W) (keys : Keys) : Result :=
  .inr (sizeW nodes, pos, nodes ++ [(tag,num,s,items,keys)])

def literal (nodes : Nodes) (pos tag num : W) : Result := appendValue nodes pos tag num "" [] emptyMap
def array (nodes : Nodes) (pos : W) (items : List W) := appendValue nodes pos 4 0 "" items emptyMap
def object (nodes : Nodes) (pos : W) (keys : Keys) := appendValue nodes pos 5 0 "" [] keys

def arrayRow (env : Readers) (xs : Octets) (parse : Request Elements) : Action Elements :=
  fun i s _ => parse i s.2 fun child =>
    let ids := s.1 ++ [child.1]
    let nodes := child.2.2
    let atSep := env.skip xs child.2.1
    match octet xs atSep with
    | none => .inl (.inl "E_WIRE: EOF expecting ',' or ']'")
    | some sep =>
      if sep == 93 then .inl (array nodes (atSep+1) ids)
      else if sep == 44 then
        let start := env.skip xs (atSep+1)
        .inr (start, (ids,nodes), remaining xs start)
      else .inl (.inl "E_WIRE: expected ',' or ']' in array")

def objectRow (env : Readers) (xs : Octets) (parse : Request Members) : Action Members :=
  fun i s _ =>
    match env.str xs i with
    | .inl e => .inl (.inl e)
    | .inr key =>
      let colon := env.skip xs key.2
      match octet xs colon with
      | none => .inl (.inl "E_WIRE: EOF expecting ':'")
      | some c =>
        if c == 58 then
          parse (colon+1) s.2 fun child =>
            let keys := putMap s.1 key.1 child.1
            let nodes := child.2.2
            let atSep := env.skip xs child.2.1
            match octet xs atSep with
            | none => .inl (.inl "E_WIRE: EOF expecting ',' or '}'")
            | some sep =>
              if sep == 125 then .inl (object nodes (atSep+1) keys)
              else if sep == 44 then
                let start := env.skip xs (atSep+1)
                .inr (start,(keys,nodes),remaining xs start)
              else .inl (.inl "E_WIRE: expected ',' or '}' in object")
        else .inl (.inl "E_WIRE: expected ':' in object")

def valueAt (env : Readers) (exhausted : Result) (readArray : Request Elements) (readObject : Request Members)
    (xs : Octets) (start : W) (nodes : Nodes) : Result :=
  let i := env.skip xs start
  match octet xs i with
  | none => .inl "E_WIRE: unexpected EOF in JSON"
  | some token =>
    if token == 34 then
      match env.str xs i with
      | .inl e => .inl e
      | .inr text => appendValue nodes text.2 3 0 text.1 [] emptyMap
    else if token == 91 then
      let j := env.skip xs (i+1)
      match octet xs j with
      | none => .inl "E_WIRE: EOF inside '['"
      | some c => if c == 93 then array nodes (j+1) []
                  else collect exhausted (arrayRow env xs readArray) j ([],nodes) (remaining xs j)
    else if token == 123 then
      let j := env.skip xs (i+1)
      match octet xs j with
      | none => .inl "E_WIRE: EOF inside '{'"
      | some c => if c == 125 then object nodes (j+1) emptyMap
                  else collect exhausted (objectRow env xs readObject) j (emptyMap,nodes) (remaining xs j)
    else if token == 116 then
      if env.slice xs i (i+4) == [116,114,117,101] then literal nodes (i+4) 1 1
      else .inl "E_WIRE: invalid literal 'true'"
    else if token == 102 then
      if env.slice xs i (i+5) == [102,97,108,115,101] then literal nodes (i+5) 1 0
      else .inl "E_WIRE: invalid literal 'false'"
    else if token == 110 then
      if env.slice xs i (i+4) == [110,117,108,108] then literal nodes (i+4) 0 0
      else .inl "E_WIRE: invalid literal 'null'"
    else
      match env.int xs i with
      | .inl e => .inl e
      | .inr num => literal nodes num.2 2 num.1

theorem projected (env : Readers) (exhausted : Result) (again : Parser) (xs : Octets) (i : W) (nodes : Nodes) :
    observed env exhausted again xs i nodes =
      valueAt env exhausted (request again xs i) (request again xs i) xs i nodes := by
  rfl
"""


INDUCTION = """
def depth (xs : Octets) (i : W) : Nat := (remaining xs i).toInt.toNat

theorem measureMatches (xs : Octets) (i : W) (nodes : Nodes) :
    (callRank xs i nodes).toInt.toNat = depth xs i := by rfl

theorem nonnegative (xs : Octets) (i : W) : 0 ≤ (remaining xs i).toInt := by
  unfold remaining
  dsimp only
  rw [BitVec.slt_eq_decide,show (0 : W).toInt = 0 by decide]
  split
  · decide
  · rename_i h
    simp only [decide_eq_true_eq, Int.not_lt] at h
    exact h

theorem childSmaller (xs : Octets) (i child : W)
    (safe : (remaining xs child).slt (remaining xs i) = true) :
    depth xs child < depth xs i := by
  rw [BitVec.slt_eq_decide,decide_eq_true_eq] at safe
  have := nonnegative xs child
  unfold depth
  omega

theorem childrenAgree (xs : Octets) (i : W) (left right : Parser)
    (ih : ∀ j nodes, depth xs j < depth xs i → left xs j nodes = right xs j nodes) :
    request (S:=S) left xs i = request right xs i := by
  funext j nodes k
  unfold request
  split
  · rename_i safe
    rw [ih j nodes (childSmaller xs i j safe)]
  · rfl

def required (env : Readers) (parse : Parser) : Parser := fun xs i nodes =>
  valueAt env stalled (request parse xs i) (request parse xs i) xs i nodes

theorem descent (env : Readers) (fallback : Result) (xs : Octets) (i : W) (nodes : Nodes)
    (left right : Parser)
    (ih : ∀ j ns, depth xs j < depth xs i → left xs j ns = right xs j ns) :
    observed env fallback left xs i nodes = required env right xs i nodes := by
  rw [projected,childrenAgree (S:=Elements) xs i left right ih,childrenAgree (S:=Members) xs i left right ih]
  unfold required valueAt
  simp only [noLoopCutoff]

def execute (env : Readers) (fallback : Result) : Nat → Parser
  | 0 => fun _ _ _ => fallback
  | k+1 => observed env fallback (execute env fallback k)

theorem stable (env : Readers) (a b : Result) (m n : Nat) (xs : Octets) (i : W) (nodes : Nodes)
    (enough : depth xs i < m) (also : depth xs i < n) :
    execute env a m xs i nodes = execute env b n xs i nodes := by
  induction m generalizing i nodes n with
  | zero => omega
  | succ m ih =>
    cases n with
    | zero => omega
    | succ n =>
      rw [execute,execute]
      exact (descent env a xs i nodes _ (execute env b n)
        (fun j ns h => ih _ _ _ (by omega) (by omega))).trans
        (descent env b xs i nodes _ _ (fun _ _ _ => rfl)).symm

def answer (env : Readers) : Parser := fun xs i nodes =>
  execute env stalled (depth xs i + 1) xs i nodes

theorem recursiveAnswer (env : Readers) (xs : Octets) (i : W) (nodes : Nodes) :
    answer env xs i nodes = required env (answer env) xs i nodes := by
  unfold answer
  rw [execute]
  apply descent
  intro j ns h
  exact stable env _ _ _ _ _ _ _ h (by omega)

theorem uniqueAnswer (env : Readers) (other : Parser)
    (spec : ∀ xs i ns, other xs i ns = required env other xs i ns) (xs : Octets) (i : W) (nodes : Nodes) :
    answer env xs i nodes = other xs i nodes := by
  generalize h : depth xs i = k
  induction k using Nat.strongRecOn generalizing i nodes with
  | ind k ih =>
    rw [recursiveAnswer,spec]
    have agree : ∀ j ns, depth xs j < depth xs i → answer env xs j ns = other xs j ns :=
      fun j ns small => ih _ (by omega) j ns rfl
    unfold required
    rw [childrenAgree (S:=Elements) xs i _ _ agree, childrenAgree (S:=Members) xs i _ _ agree]

theorem parseValue (env : Readers) (fallback : Result) (xs : Octets) (i : W) (nodes : Nodes) :
    execute env fallback ((callRank xs i nodes).toInt.toNat + 1) xs i nodes = answer env xs i nodes := by
  rw [measureMatches,answer]
  exact stable env _ _ _ _ _ _ _ (by omega) (by omega)
"""


def kernel_test(folder, nodes):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    fn = deepcopy(nodes[VALUE])
    arena, deps = projection(nodes[PUSH], refs)
    require(not deps, "push must remain pure")
    rank, deps = projection(dict(fn, body=fn["dec"], out="i64"), refs)
    require(not deps, "changed recursive measure")
    body, deps = projection(fn, refs, indexed=Containers(fn))
    require({d["bind"] for d in deps} == set(PINS) - {VALUE}, "changed value parser calls")
    lines = [PRELUDE, CONTAINERS,
             "def json_push_node (x0 : Nodes) (x1 x2 : W) (x3 : String) (x4 : List W) (x5 : Keys) : W × Nodes := " + arena,
             "def callRank (x0 : Octets) (x1 : W) (_ : Nodes) : W := " + rank,
             """def observed (env : Readers) (exhausted : Result) (again : Parser)
    (x0 : Octets) (x1 : W) (x2 : Nodes) : Result :=
  let json_skip_ws := env.skip
  let json_parse_int := env.int
  let json_parse_string := env.str
  let bin_slice_u := env.slice
  """ + body, REQUIRED, INDUCTION]
    claims = {"backEdge", "stableLoop", "noLoopCutoff", "collectStep", "projected", "measureMatches",
              "nonnegative", "childSmaller", "childrenAgree", "descent", "stable", "recursiveAnswer",
              "uniqueAnswer", "parseValue"}
    lines.extend("#print axioms " + n for n in sorted(claims))
    return replay(folder, "Values", lines, claims, "guarded_recursive_values_under_shared_typed_token_readers")

def select(view):
    require(not view["partial"] and view["ir_version"] == 2, "partial JSON inspection")
    selected = {n["bind"]: n for n in view["declarations"] if n.get("bind") in PINS}
    for name, key in PINS.items():
        node = selected[name]
        expected = {"bind", "k", "eff", "in", "out", "body", "node_id"}
        if name == VALUE:
            expected.add("dec")
        require(set(node) == expected and node["k"] == "fn" and not node["eff"]
                and node["node_id"] == key and view["aliases"][name] == "#" + key, name)
    return selected


def node(tag, number=0, text="", items=(), fields=None):
    edges = "(list I " + " ".join(map(str, items)) + ")" if items else "(list_new I)"
    record = "(map_new S I)"
    for key, value in (fields or {}).items():
        record = f"(map_put {record} {json.dumps(key)} {value})"
    return f"(tup {tag} {number} {json.dumps(text)} {edges} {record})"


def arena(nodes):
    return "(list Node " + " ".join(nodes) + ")" if nodes else "(list_new Node)"


def fixtures():
    cases = {}
    def case(name, text, answer, pos=0, initial=()):
        raw = text.encode() if isinstance(text, str) else text
        if isinstance(answer, str):
            expected = f'(err Output {json.dumps("E_WIRE: " + answer)})'
        else:
            cursor, *added = answer
            nodes = [*initial, *added]
            expected = f"(ok Output (tup {len(nodes)-1} {cursor} {arena(nodes)}))"
        cases[name] = f'(assert (== (@{VALUE} b"{raw.hex()}" {pos} {arena(initial)}) {expected}))'

    eof = "unexpected EOF in JSON"
    case("empty", "", eof)
    case("negative", "0", eof, -(1 << 63))
    case("outside", "1", eof, (1 << 63)-1)
    case("offset", "x \t-42,", (6, node(2,-42)), 1, [node(0)])
    case("oversize", "9223372036854775808", "integer literal overflows i64")
    case("minimum", "-9223372036854775808", (20,node(2,-(1 << 63))))
    case("string", '"a\\nb"', (6,node(3,text="a\nb")))
    case("badString", b'"\xff"', "invalid UTF-8 in JSON string")
    # Preserve the observed acceptance as a boundary witness. The shared
    # reader is permissive and this suite cannot claim grammar compliance.
    case("rawNewline", b'"\n"', (3,node(3,text="\n")))
    case("trueValue", " true!", (5,node(1,1)))
    case("falseValue", "false", (5,node(1)))
    case("nullValue", "null", (4,node(0)))
    for literal in ("true","false","null"):
        case("bad"+literal, literal[:-1], f"invalid literal '{literal}'")
    case("emptyArray", "[ ]", (3,node(4)))
    case("array", "[null, true]", (12,node(0),node(1,1),node(4,items=(0,1))))
    case("arrayStart", "[", "EOF inside '['")
    case("arrayEnd", "[1", "EOF expecting ',' or ']'")
    case("arraySep", "[1 2]", "expected ',' or ']' in array")
    case("arrayError", "[1,-]", "invalid JSON integer")
    case("emptyObject", "{\n}", (3,node(5)))
    case("object", '{"x": 1}', (8,node(2,1),node(5,fields={"x":0})))
    case("duplicate", '{"a":1,"a":2}', (13,node(2,1),node(2,2),node(5,fields={"a":1})))
    case("objectStart", "{", "EOF inside '{'")
    case("noColon", '{"x"', "EOF expecting ':'")
    case("wrongColon", '{"x",1}', "expected ':' in object")
    case("keyError", "{0:3}", """expected '"'""")
    case("valueError", '{"x":-', "missing digit after '-'")
    case("objectEnd", '{"x":1', "EOF expecting ',' or '}'")
    case("objectSep", '{"x":1 "y":2}', "expected ',' or '}' in object")
    nested = '[{"x":[-1,true]},[]]'
    case("nested", nested, (len(nested),node(2,-1),node(1,1),node(4,items=(0,1)),node(5,fields={"x":2}),
                             node(4),node(4,items=(3,4))))
    return cases


def check_examples(run, image, program, cases, fail=False):
    report = run("run", image, "--no-cache", fail=fail)
    rows = report["tests"]
    require(report["program_id"] == program and report["success"] is not fail
            and {r["name"] for r in rows} == set(cases) and len(rows) == len(cases), "missing value tests")
    for row in rows:
        require(row["status"] == "failed" and row["diagnostic"]["code"] == "E_TEST_ASSERT"
                if fail else row["status"] == "passed", row)


# Change exactly one SSA operand or instruction per clone. Keep the same
# readers, arguments, expected full arena, cursor and error text.
MUTANTS = {
    "offset": (1, 4, 0),
    "minimum": (197, 3, "%194"),
    "string": (16, 4, 2),
    "trueValue": (156, 5, 0),
    "nullValue": (182, 4, 1),
    "badtrue": (162, 2, "wrong error"),
    "array": (57, 3, 42),
    "arrayEnd": (51, 3, "%46"),
    "nested": (205, 3, "%203"),
    "object": (129, 3, "%6"),
    "valueError": (121, 3, "%116"),
    "duplicate": (209, 3, "%207"),
}


def changed(fn, tag):
    result = deepcopy(fn)
    result["bind"] = "wrong." + tag
    reg, field, value = MUTANTS[tag]
    inst, = [i for b in result["body"]["b"] for i in b["i"] if i[0] == reg]
    require(inst[field] != value, ("unchanged value mutation", tag))
    inst[field] = value
    return result


def controls(run, guest, folder, raw, nodes):
    wire = run("inspect", raw, "--source")
    rows = [n for n in wire["declarations"] if n["k"] != "test"]
    original, = [n for n in rows if n.get("bind") == VALUE]
    for test in wire["declarations"]:
        tag = test.get("bind")
        if test["k"] == "test" and tag in MUTANTS:
            call, = [i for b in test["body"]["b"] for i in b["i"] if i[1] == "call"]
            require(call[2] == "@" + VALUE, tag)
            call[2] = "@wrong." + tag
            rows.extend([changed(original, tag), test])
    wire["declarations"] = rows
    src, bad = folder / "wrong.json", folder / "wrong.bf"
    src.write_text(json.dumps(wire, sort_keys=True, separators=(",", ":")) + "\n")
    built = run("self-build", src, bad, "--compiler", guest, "--cross-check")
    view = run("inspect", bad)
    require(built["success"] and built["cross_checked"] and built["compiler_sha256"] == digest(guest)
            and built["wire_sha256"] == digest(src) and built["sha256"] == digest(bad)
            and built["program_id"] == view["program_id"] and select(view) == nodes,
            "incomplete bad value build")
    for tag in MUTANTS:
        actual, = [f for f in view["declarations"] if f.get("bind") == "wrong." + tag]
        require(actual["node_id"] != PINS[VALUE]
                and actual == dict(changed(nodes[VALUE], tag), node_id=actual["node_id"]), tag)
    check_examples(run, bad, view["program_id"], MUTANTS, fail=True)
    return dict(program_id=view["program_id"], wrong_sha256=digest(bad), rejected=sorted(MUTANTS))


def check_json_values(cli, guest, root, module, lean, guarded):
    folder = root / "json-values"
    folder.mkdir(exist_ok=True)
    image = root / "guarded" / "progress.bf"
    require(guarded["strict"] == "proven" and guarded["program_id"] == PROGRAM
            and guarded["candidate_sha256"] == digest(image) == IMAGE
            and module["aliases"][VALUE] != "#" + PINS[VALUE]
            and all(guarded["proved_functions"][n] == pin for n, pin in PINS.items()), "stale guarded parser")

    def run(*args, fail=False):
        proc = subprocess.run([cli, *args, "--json", "--full"], text=True, stdout=subprocess.PIPE,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest), LEAN_NUM_THREADS="1"), timeout=90)
        reply = json.loads(proc.stdout)
        require(proc.returncode == int(fail) and not reply.get("omitted"),
                (args, str(reply.get("diagnostics") or [t for t in reply.get("tests", [])
                                                       if t["status"] == "failed"])[:1100]))
        return reply

    view = run("inspect", image)
    require(view["program_id"] == PROGRAM, "changed guarded image")
    nodes = select(view)
    tests = fixtures()
    code = ["!bf2 values", '!use "progress.bf" (' + " ".join("@" + n for n in PINS) + ")",
            "type Node = (* I I S [I] {S I})", "type Output = (+ S (* I I [Node]))"]
    code.extend(f"test {tag}: {assertion}" for tag, assertion in tests.items())
    src, raw = folder / "sample.bfc", folder / "sample.bf"
    src.write_text("\n".join(code)+"\n")
    build = run("assemble", src, raw, "--link", image)
    checked = run("inspect", raw)
    require(build["success"] and not build["diagnostics"] and build["guest"]["cross_checked"]
            and build["guest"]["compiler_sha256"] == digest(guest)
            and build["guest"]["sha256"] == digest(raw) and select(checked) == nodes
            and build["guest"]["program_id"] == checked["program_id"] == build["program_id"],
            "changed linked value parser")
    check_examples(run, raw, checked["program_id"], tests)
    refused = controls(run, guest, folder, raw, nodes)
    kernel = kernel_test(folder, nodes) if lean else None
    return dict(covered={VALUE: PINS[VALUE]} if kernel else {}, kernel=kernel, program_id=PROGRAM,
                candidate_sha256=IMAGE, harness_sha256=digest(Path(__file__)), fixture_sha256=digest(src),
                examples=len(tests), tested_program_id=checked["program_id"], controls=refused)
