"""Guarded type parser results on cyclic, malformed and ordinary input arenas.

Preserve both native postconditions. Independently compare each guest body and
the signed recursive measure against a fuel-indexed specification. The proof
covers child calls, initial state and ordered type interning assuming common
arena readers, field counts and interning function.
"""
from pathlib import Path
import json
import os
import re
import subprocess

from guarantees import digest, require
from self_proof_dispatch import PRELUDE, TYPES, mutant, projection, replay
from self_proof_lean import VERSION
from self_proof_modules import INDEXED, Indexed
from self_proof_traversals import WALK
from self_proof_wire_results import arena, json_cell

ENTRY = "wire.parse_type"
RECUR = "wire.parse_type_walk"
PINS = {
    ENTRY: "f03235e3e0038c0ea002ec566933b63745cbf940be426ab09a51a8ac1176a236",
    RECUR: "7b14b1ceba66b4d99ad052f9d3307a663d2f4e84c011c7fed9a5ab2952f55677",
}

# tuple(Bool, list(Bool)). Both siblings refer to the same primitive, so
# cycle detection must only apply to the active ancestors of a child.
GRAPH = arena(json_cell(5, keys={"tuple": 1}), json_cell(4, members=(2, 3)),
              json_cell(3, text="Bool"), json_cell(5, keys={"list": 2}))
BOOL = "(tup 1 (list_new I))"
LIST = "(tup 18 (list I 0))"
TUPLE = "(tup 16 (list I 0 1))"
CATALOG = f"(list Index {BOOL} {LIST} {TUPLE})"
TABLE = f"(map_put (map_put (map_put (map_new Index I) {BOOL} 0) {LIST} 1) {TUPLE} 2)"
EXPECTED = f"(ok (+ S (* I [Index] {{Index I}})) (tup 2 {CATALOG} {TABLE}))"
BASE = f"{GRAPH} 0 (list_new Index) (map_new Index I)"
TESTS = {
    ENTRY: (BASE, EXPECTED, (2, 7, 0)),
    RECUR: (BASE + " 3 (map_new I I)", EXPECTED, (77, 5, 17)),
}


def check_type_parser(cli, guest, root, module, lean, guarded):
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
            if not fail:
                require(t["status"] == "passed", t)
                continue
            require(t["status"] == "failed", t)
            fault = t["diagnostic"]
            if t["name"] == "answer." + ENTRY:
                require(fault["code"] == "E_POSTCONDITION" and fault["alias"] == "wrong." + ENTRY
                        and fault["coord"]["region"] == "post" and fault["details"]["result"] ==
                        {"tag": 0, "val": "E_WIRE: invalid type specification"}, t)
            else:
                require(fault["code"] == "E_TEST_ASSERT" and fault["alias"] == t["name"]
                        and fault["details"]["predicate"] == "eq", t)

    linked = root / "guarded/progress.bf"
    inputs = [cli, guest, linked, Path(__file__), Path(__file__).with_name("self_proof_dispatch.py"),
              Path(__file__).with_name("self_proof_modules.py")]
    before = list(map(digest, inputs))
    require(before[2] == guarded["candidate_sha256"] and TESTS.keys() == PINS.keys()
            and set(PINS) <= set(guarded["declared_results"])
            and all(guarded["proved_functions"].get(name) == pin for name, pin in PINS.items()),
            "missing strict guarded parser evidence")
    view = run("inspect", linked)
    require(view["program_id"] == guarded["program_id"] and not view["partial"], "wrong guarded compiler")
    nodes = {f["bind"]: f for f in view["declarations"] if f["k"] == "fn"}
    source, image = (root / ("type-parser" + ext) for ext in (".bfc", ".bf"))
    imports = " ".join("@" + k for k in PINS)
    examples = [f"test answer.{k}: (assert (== (@{k} {args}) {want}))"
                for k, (args, want, _) in TESTS.items()]
    source.write_text(f'!bf2 typereader\n!use "{linked.name}" ({imports})\n' + TYPES + "\n".join(examples) + "\n")
    built = run("assemble", source, image, "--link", linked)
    clean = run("inspect", image)
    require(built["success"] and not built["diagnostics"] and built["guest"]["cross_checked"]
            and built["guest"]["compiler_sha256"] == digest(guest) and built["guest"]["sha256"] == digest(image)
            and built["program_id"] == built["guest"]["program_id"] == clean["program_id"] and not clean["partial"],
            "unverified parser inputs")
    for name, pin in PINS.items():
        original = nodes[name]
        loaded, = [f for f in clean["declarations"] if f.get("bind") == name]
        fields = {"k", "bind", "in", "out", "eff", "body", "node_id", "post"}
        if name == RECUR:
            fields.add("dec")
        require(set(original) == fields and not original["eff"]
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
    changed, binary = (root / ("type-parser-wrong" + ext) for ext in (".bf2.json", ".bf"))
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


LAYOUT = """
abbrev Cell := W × W × String × List W × (String → Option W)
abbrev Arena := List Cell
abbrev Pool := List (W × List W)
abbrev Table := (W × List W) → Option W
abbrev PathSet := W → Option W
abbrev Value := W × Pool × Table
abbrev ParseResult := Sum String Value
abbrev Parser := Arena → W → Pool → Table → W → PathSet → ParseResult
abbrev Start := Arena → W → Pool → Table → ParseResult

structure Readers where
  node : Arena → W → Cell
  word : List W → W → W
  intern : Pool → Table → W → List W → Value
  fieldCount : (String → Option W) → W
"""

REQUIRED = """
def wanted (env : Readers) (again : Parser) : Parser := fun xs root pool ids fuel path =>
  if fuel.sle 0 then .inl "E_WIRE: invalid type specification"
  else
    match path root with
    | none =>
      let child := fun (node : W) (ts : Pool) (names : Table) =>
        again xs node ts names (fuel-1) (putMap path root 1)
      let series := fun (kind : W) (items : List W) =>
        required (R := ParseResult) (S := List W × Pool × Table) (sizeW items)
          (fun i state =>
            match child (env.word items i) state.2.1 state.2.2 with
            | .inl e => .inl (.inl e)
            | .inr v => .inr (state.1 ++ [v.1],v.2.1,v.2.2))
          (fun _ state => .inr (env.intern state.2.1 state.2.2 kind state.1)) 0 ([],pool,ids)
      let cell := env.node xs root
      if cell.1 == 3 then
        let text := cell.2.2.1
        let tag : W :=
          if text == "unit" || text == "Unit" then 0
          else if text == "bool" || text == "Bool" then 1
          else if text == "i64" || text == "Int" then 2
          else if text == "bytes" || text == "Bytes" then 3
          else if text == "str" || text == "String" then 4
          else -1
        if tag.slt 0 then .inl "E_WIRE: unknown primitive type"
        else .inr (env.intern pool ids tag [])
      else if cell.1 == 5 then
        let fields := cell.2.2.2.2
        if env.fieldCount fields == 1 then
          match fields "tuple" with
          | none =>
            match fields "sum" with
            | none =>
              match fields "list" with
              | none =>
                match fields "map" with
                | none => .inl "E_WIRE: unrecognized compound type key"
                | some j =>
                  let pair := env.node xs j
                  let items := pair.2.2.2.1
                  if pair.1 == 4 && sizeW items == 2 then
                    match child (env.word items 0) pool ids with
                    | .inl e => .inl e
                    | .inr key =>
                      match child (env.word items 1) key.2.1 key.2.2 with
                      | .inl e => .inl e
                      | .inr value => .inr (env.intern value.2.1 value.2.2 19 [key.1,value.1])
                  else .inl "E_WIRE: map type expects [K, V]"
              | some j =>
                match child j pool ids with
                | .inl e => .inl e
                | .inr v => .inr (env.intern v.2.1 v.2.2 18 [v.1])
            | some j =>
              let variants := env.node xs j
              let items := variants.2.2.2.1
              let n := sizeW items
              if variants.1 == 4 && ((2 : W).sle n && n.sle 255) then series 17 items
              else .inl "E_WIRE: sum type requires 2..=255 variants"
          | some j =>
            let fields := env.node xs j
            let items := fields.2.2.2.1
            if fields.1 == 4 && (sizeW items).sle 255 then series 16 items
            else .inl "E_WIRE: invalid tuple type array"
        else .inl "E_WIRE: compound type object must have 1 key"
      else if cell.1 == 2 then
        match ids (-1,[cell.2.1]) with
        | none => .inl "E_WIRE: unknown type_pool index"
        | some number => .inr (number,pool,ids)
      else .inl "E_WIRE: invalid type specification"
    | some prior => .inl "E_WIRE: cyclic type specification"

def start (parser : Parser) : Start := fun xs root pool ids =>
  parser xs root pool ids (sizeW xs) emptyMap
"""

# All child calls consume exactly one unit of signed fuel. A child sees the
# parent in the path map. Siblings share that map and pass on pool updates.
RECURSION = """
def depth (fuel : W) : Nat := fuel.toInt.toNat

theorem rankMatches (xs : Arena) (root : W) (pool : Pool) (ids : Table) (fuel : W) (path : PathSet) :
    (callRank xs root pool ids fuel path).toInt.toNat = depth fuel := by
  unfold callRank depth
  dsimp only
  rw [BitVec.slt_eq_decide, show (0 : W).toInt = 0 by decide]
  simp only [decide_eq_true_eq]
  split
  · rw [show (0 : W).toInt = 0 by decide]
    omega
  · rfl

theorem smaller (fuel : W) (h : 0 < fuel.toInt) : depth (fuel - 1) + 1 = depth fuel := by
  unfold depth
  rw [BitVec.toInt_sub, show (1 : W).toInt = 1 by decide]
  have := BitVec.toInt_lt (x := fuel)
  rw [Int.bmod_eq_of_le (by omega) (by omega)]
  omega

def atChild (fuel : W) (p : Parser) : Parser :=
  fun xs j ts names _ seen => p xs j ts names (fuel - 1) seen

theorem childCalls (env : Readers) (p q : Parser) (xs : Arena) (j : W) (ts : Pool)
    (names : Table) (f : W) (seen : PathSet)
    (agree : 0 < f.toInt → ∀ ys k ts' ids path,
      p ys k ts' ids (f - 1) path = q ys k ts' ids (f - 1) path) :
    wanted env p xs j ts names f seen = wanted env q xs j ts names f seen := by
  by_cases pos : 0 < f.toInt
  · have same : atChild f p = atChild f q := by
      funext ys k ts' ids _ path
      exact agree pos ys k ts' ids path
    calc
      _ = wanted env (atChild f p) xs j ts names f seen := by rfl
      _ = wanted env (atChild f q) xs j ts names f seen := by rw [same]
      _ = _ := by rfl
  · have h : f.sle 0 = true := by
      rw [BitVec.sle_eq_decide, show (0 : W).toInt = 0 by decide]
      exact decide_eq_true (by omega)
    simp only [wanted, h, ↓reduceIte]

def executeParser (env : Readers) (fallback : ParseResult) : Nat → Parser
  | 0 => fun _ _ _ _ _ _ => fallback
  | n + 1 => observed env (executeParser env fallback n)

def solution (env : Readers) (fallback : ParseResult) : Parser := fun xs j ts ids f seen =>
  executeParser env fallback ((callRank xs j ts ids f seen).toInt.toNat + 1) xs j ts ids f seen

theorem recursiveResult (env : Readers) (fallback : ParseResult) (xs : Arena) (j : W)
    (ts : Pool) (ids : Table) (f : W) (seen : PathSet) :
    solution env fallback xs j ts ids f seen =
      wanted env (solution env fallback) xs j ts ids f seen := by
  conv =>
    lhs
    unfold solution
    rw [rankMatches, executeParser, projectedWalk]
  apply childCalls
  intro pos ys k ts' names path
  unfold solution
  rw [rankMatches, smaller f pos]

theorem uniqueResult (env : Readers) (fallback : ParseResult) (other : Parser)
    (eqn : ∀ xs j ts ids f seen, other xs j ts ids f seen = wanted env other xs j ts ids f seen)
    (xs : Arena) (j : W) (ts : Pool) (ids : Table) (f : W) (seen : PathSet) :
    solution env fallback xs j ts ids f seen = other xs j ts ids f seen := by
  generalize h : depth f = n
  induction n using Nat.strongRecOn generalizing xs j ts ids f seen with
  | ind n ih =>
    rw [recursiveResult, eqn]
    apply childCalls
    intro pos ys k ts' names path
    exact ih (depth (f-1)) (by have := smaller f pos; omega) ys k ts' names (f-1) path rfl

theorem fallbackIrrelevant (env : Readers) (a b : ParseResult) :
    solution env a = solution env b := by
  funext xs j ts ids f seen
  exact uniqueResult env a (solution env b) (recursiveResult env b) xs j ts ids f seen

theorem parserResult (env : Readers) (fallback : ParseResult) (other : Parser)
    (eqn : ∀ xs j ts ids f seen, other xs j ts ids f seen = wanted env other xs j ts ids f seen)
    (xs : Arena) (j : W) (ts : Pool) (ids : Table) :
    observedStart (solution env fallback) xs j ts ids = other xs j ts ids (sizeW xs) emptyMap := by
  rw [projectedEntry]
  exact uniqueResult env fallback other eqn xs j ts ids (sizeW xs) emptyMap
"""


def walk_equation(fn, refs):
    body, deps = projection(fn, refs, indexed=Indexed(fn))
    require({d["bind"] for d in deps} == {"sha256.word_u", "json.node_u", "type_pool.intern"}, "parser readers")
    return f"""
def observed (env : Readers) (again : Parser) : Parser := fun x0 x1 x2 x3 x4 x5 =>
  let sha256_word_u := env.word
  let json_node_u := env.node
  let type_pool_intern := env.intern
  let countKeys := env.fieldCount
  {body}

theorem projectedWalk (env : Readers) : observed env = wanted env := by
  funext again xs j ts ids f seen
  unfold observed wanted
  simp only [indexedEquation]
  all_goals rfl
"""


def equations(nodes, refs):
    header, deps = projection(nodes[ENTRY], refs)
    require([d["node_id"] for d in deps] == [PINS[RECUR]], "parser dispatch")
    return walk_equation(nodes[RECUR], refs) + f"""
def observedStart (wire_parse_type_walk : Parser) : Start := fun x0 x1 x2 x3 =>
  {header}

theorem projectedEntry : observedStart = start := by
  unfold observedStart start
  all_goals rfl
"""


def kernel_test(root, nodes, cases):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    fn = nodes[RECUR]
    rank, deps = projection(dict(fn, body=fn["dec"], out="i64"), refs)
    require(not deps, "changed parser rank")
    common = [PRELUDE, WALK, INDEXED, LAYOUT, REQUIRED]
    measure = f"def callRank (x0 : Arena) (x1 : W) (x2 : Pool) (x3 : Table) (x4 : W) (x5 : PathSet) : W := {rank}"
    lines = [*common, equations(nodes, refs), measure, RECURSION]
    claims = {"advancement", "answer", "indexedEquation", "projectedWalk", "projectedEntry",
              "rankMatches", "smaller", "childCalls", "recursiveResult", "uniqueResult", "fallbackIrrelevant", "parserResult"}
    lines.extend("#print axioms " + name for name in sorted(claims))
    evidence = replay(root, "TypeParser", lines, claims, "guarded_type_parser_unique_result_under_typed_readers")
    altered = {name: mutant(nodes[name], cases) for name in PINS}
    script = root / "WrongTypeParser.lean"
    wrong = [*common, equations(altered, refs)]
    # Check each variant in isolation so that one rejected equality cannot
    # mask an accidental acceptance of another altered child invocation.
    controls = {
        "ReuseFuel": (125, 6, "$4"),
        "MissAncestor": (80, 7, "$5"),
        "StaleMapPool": (153, 4, "$2"),
        "AllowSingletonSum": (97, 3, 1),
    }
    for label, edit in controls.items():
        candidate = mutant(fn, {RECUR: (None, None, None, edit)})
        wrong.extend([f"namespace {label}", walk_equation(candidate, refs), f"end {label}"])
    text = "\n".join(wrong) + "\n"
    script.write_text(text)
    attempted = {i for i, line in enumerate(text.splitlines(), 1) if line.strip() == "all_goals rfl"}
    proc = subprocess.run(["lean", "+" + VERSION, script.name], cwd=root, env=dict(os.environ, LEAN_PATH=str(root)),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90, text=True)
    errors = re.findall(r"^WrongTypeParser\.lean:(\d+):\d+: error: Tactic `rfl` failed:", proc.stdout, re.M)
    require(proc.returncode == 1 and len(errors) == proc.stdout.count("error:") == len(PINS) + len(controls)
            and {int(n) for n in errors} == attempted and "sorry" not in proc.stdout, proc.stdout[:600])
    return dict(evidence, failed_comparisons=sorted(PINS), rejected_child_edits=sorted(controls),
                wrong_test_sha256=digest(script))
