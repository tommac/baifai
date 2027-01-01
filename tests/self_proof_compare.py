"""Guarded comparator and test runner equations, separately from safety.

The result of each recursive pair comparison is fixed by descending rank.
The runner uses shared ordered map keys, primary names and evaluator results.
No sorting law, execution refinement or assumption of valid heaps is needed.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from guarantees import digest, require
from self_proof_dispatch import PRELUDE, TYPES, MOCK, projection, replay, shape
from self_proof_guarded import IMAGE, PROGRAM
from self_proof_modules import INDEXED, Indexed
from self_proof_results import ident
from self_proof_traversals import WALK
from self_proof_widths import check_report

CMP, RUN = "vm.val_cmp", "vm.run_tests"
PINS = {
    CMP: "6539cd49d8c69e569b7642622197cc908009874ce64608efbab49a6c7b809dab",
    RUN: "f605863d874f2da5267efdeae8ec683539d36cee0644473017e3348ff9617f36",
}
DIRECT = {
    "vm.val_u": "7ded226881ee8374e08ab2affecb7d57ee78991383f348ff08e79df756abb668",
    "sha256.word_u": "5d51102daefce08b7a2dd76314065f543a373d9cc78a5a41b50dcadf749f00c8",
    "ir.op_u": "c5398f4c1370eab66a18f1c60682f36f2dd7366b013736b75ee7fa439f48cc24",
    "ir.bytes_u": "25ec2a621a38d0d9f8115658bf009b57ecbcfc297e47b8398332374803fab9a9",
    "vm.arena_init": "5641dfdce3fe8c9e5fd75f0a965e680def7b474847fe0b31fc7caa2cbdadeba6",
}
SHARED = {
    "bin.bytes_lt": "b3e68f6e3465746cba5731117a05d60044009dfb916b06dff1bb17dea9eb1f27",
    "vm.primary_alias": "cac38a1a9505638dcf38f05ab825506fa02086ef3ec62d753184df280115b79b",
    "vm.eval_region": "2ad7d48745ec107f3bdee4ad60cf112aacce8f8d0ab9b63b7e93fa33cb82891f",
}
ALL = {**PINS, **DIRECT, **SHARED}


def selected(view):
    require(not view["partial"] and view["ir_version"] == 2, "partial comparison evidence")
    rows = {f["bind"]: f for f in view["declarations"] if f.get("bind") in ALL}
    for name, pin in ALL.items():
        fn = rows[name]
        fields = {"bind", "k", "eff", "in", "out", "body", "node_id"}
        if name in (CMP, "vm.eval_region"):
            fields.add("dec")
        require(fn["k"] == "fn" and set(fn) == fields and fn["eff"] == []
                and fn["node_id"] == pin and view["aliases"][name] == "#" + pin, name)
    return rows


class TestIndex(Indexed):
    def key_op(self, ty):
        if ty["map"][0] == "bytes":
            return super().key_op(ty)
        require(ty["map"][0] == {"tuple": ["str", "bytes"]}, ty)
        sig = shape(ty) + " → List (String × Octets)"
        require(self.keys.setdefault("testKeys", sig) == sig, ty)
        return "testKeys"


class CompareIndex(Indexed):
    """A unit-state traversal whose stop is a computed common prefix length."""

    def enter(self, head, env, params, actual, emit):
        block = self.blocks[head]
        (a, *_), (b, *_), (c, _, _, stop) = block["i"]
        idx = f"%{a}"
        (_, _, (done,), (more,)) = block["t"]
        require(block == dict(p=["i64", "i64"], loop=True, dec=f"%{b}",
                              i=[[a, "copy", "^0"], [b, "copy", "^1"], [c, "ge", idx, stop]],
                              t=["br", f"%{c}", [done], [more]]), head)
        first, rank = params
        if self.stack:
            require(self.stack == [head] and self.defs[first] == ["wadd", idx, 1]
                    and self.defs[rank] == ["wsub", stop, first], params)
            return "(Sum.inr ())"
        require(type(first) is int and first == 0 and rank == stop and env[stop][1] == "i64", params)
        local = dict(env)
        local[idx] = ("pos", "i64")
        finish = emit(done, local, [])
        self.stack.append(head)
        advance = emit(more, local, [])
        self.stack.pop()
        return (f"(indexed (S := Unit) {env[stop][0]} (fun pos _ => {advance}) "
                f"(fun pos _ => {finish}) {actual[0]} () {actual[1]})")


COMPARE = """
abbrev Heap := List (W × W × String × Octets × List W × List (W × W))
abbrev Cmp := Heap → W → W → W
abbrev BytesLt := Octets → Octets → Bool
abbrev Children := W → W → Option W

def signOf (lt : Bool) : W := if lt then -1 else 1
def orderW (a b : W) := if a == b then 0 else signOf (a.slt b)
def pairRank (i j : W) : W :=
  let n := if i.slt j then j else i
  if n.slt 0 then 0 else n

def gate (again : Cmp) (xs : Heap) (a b : W) : Children :=
  fun c d => if (pairRank c d).slt (pairRank a b) then some (again xs c d) else none

def attempt {α : Type} (g : Children) (c d : W) (yes : W → α) (no : α) :=
  match g c d with | none => no | some v => yes v

theorem guarded {α : Type} (again : Cmp) (xs : Heap) (a b c d : W) (yes : W → α) (no : α) :
    attempt (gate again xs a b) c d yes no =
    if (pairRank c d).slt (pairRank a b) then yes (again xs c d) else no := by
  cases h : (pairRank c d).slt (pairRank a b) <;> simp [gate, attempt, h]

def firstDifference (a b : W) (inspect : W → Sum W Unit) :=
  required (if a.slt b then a else b) (fun i _ => inspect i)
    (fun _ _ => orderW a b) 0 ()

def nonzero (r : W) : Sum W Unit := if r != 0 then .inl r else .inr ()

def compareRule (less : BytesLt) (xs : Heap) (a b : W) (g : Children) : W :=
  if a == b then 0 else
  let x := vm_val_u xs a
  let y := vm_val_u xs b
  let tag := x.1
  let u := x.2.1
  let v := y.2.1
  let left := x.2.2.2.2.1
  let right := y.2.2.2.2.1
  if tag != y.1 then signOf (tag.slt y.1) else
  if tag == 0 then 0 else
  if tag.sle 2 then orderW u v else
  if tag.sle 4 then
    let s := if tag == 3 then x.2.2.2.1 else encodeUtf8 x.2.2.1
    let t := if tag == 3 then y.2.2.2.1 else encodeUtf8 y.2.2.1
    if s == t then 0 else signOf (less s t)
  else if tag == 6 then
    if u != v then signOf (u.slt v) else
      let c := sha256_word_u left 0
      let d := sha256_word_u right 0
      if c.slt a && d.slt b then attempt g c d id 0 else 0
  else if tag == 5 || tag == 7 then
    firstDifference (sizeW left) (sizeW right) fun i =>
      let c := sha256_word_u left i
      let d := sha256_word_u right i
      if c.slt a && d.slt b then attempt g c d nonzero (.inl 0) else .inr ()
  else
    let l := x.2.2.2.2.2
    let r := y.2.2.2.2.2
    firstDifference (sizeW l) (sizeW r) fun i =>
      let p := ir_op_u l i
      let q := ir_op_u r i
      if (p.1.slt a && p.2.slt a) && (q.1.slt b && q.2.slt b) then
        attempt g p.1 q.1 (fun k => if k != 0 then .inl k else
          attempt g p.2 q.2 nonzero (.inl 0)) (.inl 0)
      else .inr ()

theorem result_vm_val_cmp (less : BytesLt) (again : Cmp) (xs : Heap) (a b : W) :
    observedCmp less again xs a b = compareRule less xs a b (gate again xs a b) := by
  unfold observedCmp compareRule
  simp only [indexedEquation, firstDifference, guarded]
  rfl

def depth (a b : W) := (pairRank a b).toInt.toNat

theorem lower (a b c d : W) (h : (pairRank c d).slt (pairRank a b)) :
    depth c d < depth a b := by
  have pos : 0 ≤ (pairRank c d).toInt := by
    unfold pairRank
    simp only [BitVec.slt_eq_decide, decide_eq_true_eq]
    split <;> split <;> simp_all
  simp only [BitVec.slt_eq_decide, decide_eq_true_eq] at h
  unfold depth
  omega

def compareAnswer (less : BytesLt) (xs : Heap) (a b : W) : W :=
  compareRule less xs a b (fun c d =>
    if h : (pairRank c d).slt (pairRank a b)
    then some (compareAnswer less xs c d) else none)
termination_by depth a b
decreasing_by apply lower; assumption

theorem comparisonExists (less : BytesLt) (xs : Heap) (a b : W) :
    compareAnswer less xs a b = observedCmp less (compareAnswer less) xs a b := by
  rw [compareAnswer, result_vm_val_cmp]
  apply congrArg (compareRule less xs a b)
  funext c d
  unfold gate
  split <;> rfl

theorem comparisonUnique (less : BytesLt) (real : Cmp)
    (body : ∀ h i j, real h i j = observedCmp less real h i j)
    (xs : Heap) (a b : W) : real xs a b = compareAnswer less xs a b := by
  rw [body, result_vm_val_cmp, compareAnswer]
  apply congrArg (compareRule less xs a b)
  funext c d
  unfold gate
  split
  next h =>
    exact congrArg some (comparisonUnique less real body xs c d)
  next _ => rfl
termination_by depth a b
decreasing_by apply lower; assumption
"""

RUNNER = """
  let entries := x0.2.2.1
  let aliases := x0.2.2.2.1
  let ids := nodeKeys entries
  required (S := (String × Octets) → Option RunnerNode)
    (sizeW ids) (fun i acc =>
      let key := ir_bytes_u ids i
      match entries key with
      | none => .inr acc
      | some node => .inr (if node.2.2.1 == 1 then
          putMap acc (vm_primary_alias aliases key, key) node else acc))
    (fun _ selected =>
  let names := testKeys selected
  let limit := if x2.slt 1 then 1 else x2
  required (S := List (String × Bool × W × W × String)) (sizeW names) (fun i out =>
    match readAt names i with
    | none => .inl out
    | some key =>
      match selected key with
      | none => .inl out
      | some node =>
        match node.2.2.2.2.2.2.2.2.2.2.1 with
        | none => .inl out
        | some code =>
          let mocks := node.2.2.2.2.2.2.2.2.2.2.2
          let s := (vm_arena_init,0,0,0,limit,"",x1,mocks,0,0,1)
          match vm_eval_region (limit * 10 + 1024) x0 node code [] 0 none s with
          | .inl e => .inr (out ++ [(key.1, false, 0, 0, e)])
          | .inr r =>
            let state := r.2.2
            .inr (out ++ [(key.1, true, state.2.1, state.2.2.1, state.2.2.2.2.2.1)]))
    (fun _ answers => answers) 0 []) 0 emptyMap
"""


def signature(fn):
    return " → ".join(map(shape, [*fn["in"], fn["out"]]))


def kernel_test(root, nodes):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    lines = [PRELUDE, WALK, INDEXED]
    for name in DIRECT:
        fn = nodes[name]
        body, deps = projection(fn, refs)
        require(not deps, name)
        params = " ".join(f"(x{i} : {shape(t)})" for i, t in enumerate(fn["in"]))
        lines.append(f"def {ident(name)} {params} : {shape(fn['out'])} := {body}")
    fn = nodes[CMP]
    body, deps = projection(fn, refs, indexed=CompareIndex(fn))
    require({d["bind"] for d in deps} == {"ir.op_u", "vm.val_u", "sha256.word_u", "bin.bytes_lt"},
            "different comparator")
    heap = shape(fn["in"][0])
    lines.extend([f"""def observedCmp (bin_bytes_lt : Octets → Octets → Bool)
    (again : {heap} → W → W → W) (x0 : {heap}) (x1 x2 : W) : W := {body}""", COMPARE])
    rank, calls = projection(dict(fn, body=fn["dec"]), refs)
    require(not calls, "different comparison rank")
    lines.append(f"""theorem rankEquation (x0 : Heap) (x1 x2 : W) :
    ({rank} : W) = pairRank x1 x2 := by rfl""")
    runner = nodes[RUN]
    idx = TestIndex(runner)
    body, deps = projection(runner, refs, indexed=idx)
    require({d["bind"] for d in deps} == {"ir.bytes_u", "vm.arena_init", "vm.eval_region", "vm.primary_alias"},
            "different test runner")
    args = [(ident(f["bind"]), signature(f)) for f in deps if f["bind"] in SHARED]
    args.extend(idx.keys.items())
    args.extend((f"x{i}", shape(t)) for i, t in enumerate(runner["in"]))
    params = " ".join(f"({n} : {t})" for n, t in args)
    values = " ".join(n for n, _ in args)
    result = shape(runner["out"])
    lines.append(f"abbrev RunnerNode := {shape(runner['in'][0]['tuple'][2]['map'][1])}")
    lines.append(f"def observedRun {params} : {result} := {body}")
    lines.append(f"def expectedRun {params} : {result} := {RUNNER}")
    lines.append(f"""theorem result_vm_run_tests {params} :
    observedRun {values} = expectedRun {values} := by
  unfold observedRun expectedRun
  simp only [indexedEquation]
  rfl""")
    claims = {"advancement", "answer", "indexedEquation", "guarded", "lower", "result_vm_val_cmp",
              "comparisonExists", "comparisonUnique", "rankEquation", "result_vm_run_tests"}
    negative_equations(nodes, refs, lines, claims, params, values, result)
    lines.extend("#print axioms " + n for n in sorted(claims))
    return replay(root, "Compare", lines, claims, "guarded_comparison_and_runner_under_shared_bytes_order_keys_names_and_evaluator")


def value(tag, n=0, text="", data="", ids=(), pairs=()):
    args = "".join(" " + str(i) for i in ids)
    items = "".join(f" (tup {k} {v})" for k, v in pairs)
    return f'(tup {tag} {n} "{text}" b"{data}" (list I{args}) (list Pair{items}))'


def cmp_case(a, b, want):
    # Distinct child IDs in the same heap make operand substitutions visible.
    prefix = (value(2, -4), value(2, 8))
    return CMP, f'(list V {" ".join((*prefix, a, b))}) 2 3', str(want)


def run_case(entries, limit, expected):
    nodes, names = "(map_new Bytes Node)", "(map_new S Bytes)"
    for i, (alias, kind, code) in enumerate(entries, 1):
        key = f'b"{i:02x}"'
        body = "(none Region)"
        if code is not None:
            inst = '(tup 0 3 0 0 0 "" b"" 0 "" b"" (list Pair (tup 0 0)))' if code else ""
            block = (f'(tup (list_new I) false (none O<Pair>) (none O<Pair>) (list Inst {inst}) '
                     '(tup 0 (tup 0 0) (list_new Br) ""))')
            body = f"(some Region (list Block {block}))"
        node = (f"(tup {key} (none O<S>) {kind} (list_new I) 0 0 (list_new Bytes) "
                f"(none Region) (none Region) (none Region) {body} {MOCK})")
        nodes = f"(map_put {nodes} {key} {node})"
        names = f'(map_put {names} "{alias}" {key})'
    module = f'(tup "" (list_new Index) {nodes} {names} (list_new (* Bytes Bytes)))'
    return RUN, f"{module} false {limit}", f"(list (* S B I I S) {expected})"


OK = ("alpha", 1, False)
OVER = ("zulu", 1, True)
SKIP = ("unused", 0, False)
MISSING = ("missing", 1, None)
PASS = '(tup "alpha" true 1 0 "")'
FAIL = '(tup "zulu" false 0 0 "E_RESOURCE: step budget exceeded")'
CASES = {
    "same": (CMP, "(list_new V) -1 -1", "0"),
    "scalar": (CMP, f'(list V {value(2, -4)} {value(2, 8)}) 0 1', "-1"),
    "tag": cmp_case(value(2, 7), value(1, 1), 1),
    "bytes": cmp_case(value(3, data="03"), value(3, data="04"), -1),
    "text": cmp_case(value(4, text="été"), value(4, text="abc"), 1),
    "variant": cmp_case(value(6, 3, ids=[1]), value(6, 3, ids=[0]), 1),
    "invalid": cmp_case(value(6, 0, ids=[2]), value(6, 0, ids=[0]), 0),
    "list": cmp_case(value(7, ids=[0, 0]), value(7, ids=[0, 1]), -1),
    "tuple": cmp_case(value(5, ids=[1, 1]), value(5, ids=[1]), 1),
    "map_key": cmp_case(value(8, pairs=[(0, 1)]), value(8, pairs=[(1, 0)]), -1),
    "map_value": cmp_case(value(8, pairs=[(0, 1)]), value(8, pairs=[(0, 0)]), 1),
    "empty": run_case([], 0, ""),
    "selected": run_case([SKIP, OK], 10, PASS),
    "steps": run_case([OK], -1, PASS),
    "failure": run_case([OVER], 1, FAIL),
    "ordered": run_case([OVER, OK], 0, PASS + " " + FAIL),
    "missing": run_case([OVER, MISSING, OK], 1, PASS),
    # The inner fuel calculation is wrapping arithmetic. Check the
    # observable exhaustion without changing the outer VM step budget.
    "fuel_wrap": run_case([OK], 1 << 60, '(tup "alpha" false 0 0 "E_RESOURCE: step fuel exhausted")'),
}

# Only change a comparison, returned field or exact recursive child.
FAULTS = {
    "scalar": (13, 1, "gt"),
    "bytes": (29, 3, 1),
    "variant": (131, 4, "%41"),
    "list": (132, 4, "%75"),
    "tuple": (73, 4, 0),
    "map_key": (134, 4, "%100"),
    "map_value": (136, 4, "%101"),
    "selected": (24, 3, 0),
    "steps": (48, 2, 2),
    "failure": (46, 3, True),
    "ordered": (13, 3, 4),
}


def fixture():
    imports = " ".join("@" + n for n in ALL)
    lines = ["!bf2 compare", f'!use "progress.bf" ({imports})', TYPES]
    for label, (name, args, expected) in CASES.items():
        lines.append(f"test {label}: (assert (== (@{name} {args}) {expected}))")
    return "\n".join(lines) + "\n"


def change(fn, label):
    changed = deepcopy(fn)
    changed["bind"] = "wrong." + label
    reg, pos, value = FAULTS[label]
    inst, = [i for b in changed["body"]["b"] for i in b["i"] if i[0] == reg]
    require(inst[pos] != value, label)
    inst[pos] = value
    return changed


def controls(run, guest, root, image, nodes):
    wire = run("inspect", image, "--source")
    defs = [f for f in wire["declarations"] if f["k"] != "test"]
    tests = {f["bind"]: f for f in wire["declarations"] if f["k"] == "test"}
    for label in FAULTS:
        name = CASES[label][0]
        fn, = [f for f in defs if f.get("bind") == name]
        wrong = change(fn, label)
        test = tests[label]
        call, = [i for b in test["body"]["b"] for i in b["i"] if i[1] == "call"]
        require(call[2] == "@" + name, label)
        call[2] = "@" + wrong["bind"]
        defs.extend([wrong, test])
    wire["declarations"] = defs
    src, raw = root / "wrong.json", root / "wrong.bf"
    src.write_text(json.dumps(wire, sort_keys=True, separators=(",", ":")) + "\n")
    built = run("self-build", src, raw, "--compiler", guest, "--cross-check")
    view = run("inspect", raw)
    require(built["success"] and built["cross_checked"] and built["compiler_sha256"] == digest(guest)
            and built["wire_sha256"] == digest(src) and built["sha256"] == digest(raw)
            and built["program_id"] == view["program_id"] and selected(view) == nodes,
            "changed comparator or runner controls")
    for label in FAULTS:
        name = CASES[label][0]
        fn, = [f for f in view["declarations"] if f.get("bind") == "wrong." + label]
        expected = dict(change(nodes[name], label), node_id=fn["node_id"])
        require(fn["node_id"] != PINS[name] and json.dumps(fn, sort_keys=True) == json.dumps(expected, sort_keys=True),
                ("different comparison fault", label))
    return check_report(run, raw, view["program_id"], dict.fromkeys(FAULTS, False))


def check_compare(cli, guest, root, lean, guarded):
    require(PINS.keys() == {case[0] for case in CASES.values()} == {CASES[k][0] for k in FAULTS}
            and len(CASES) == 18 and len(FAULTS) == 11, "lost comparison control")
    folder = root / "compare"
    folder.mkdir(exist_ok=True)
    candidate = root / "guarded/progress.bf"
    files = [cli, guest, candidate, Path(__file__),
             *(Path(__file__).with_name(f"self_proof_{p}.py") for p in ("dispatch", "traversals", "modules", "widths"))]
    hashes = list(map(digest, files))
    require(guarded["strict"] == "proven" and guarded["candidate_sha256"] == hashes[2] == IMAGE
            and guarded["program_id"] == PROGRAM and guarded["proof_scope"]["compiler_sha256"] == hashes[1]
            and all(guarded["proved_functions"].get(n) == pin for n, pin in ALL.items()),
            "missing guarded safety proof or changed dependencies")

    def run(*args, fail=False):
        p = subprocess.run([cli, *args, "--json", "--full"], text=True, capture_output=True, timeout=90,
                           env=dict(os.environ, BAIFAI_COMPILER=str(guest), LEAN_NUM_THREADS="1"))
        require(p.returncode == int(fail), (args, p.stdout[:1000], p.stderr[:400]))
        doc = json.loads(p.stdout)
        require(not doc.get("omitted"), "incomplete comparison reply")
        if args[0] == "run":
            require(doc["status"] == "complete" and not doc["diagnostics"], "incomplete comparison tests")
        return doc

    view = run("inspect", candidate)
    require(view["program_id"] == PROGRAM, "wrong guarded program")
    nodes = selected(view)
    src, raw = folder / "compare.bfc", folder / "compare.bf"
    src.write_text(fixture())
    built = run("assemble", src, raw, "--link", candidate)
    linked = run("inspect", raw)
    require(built["success"] and not built["diagnostics"] and built["guest"]["cross_checked"]
            and built["guest"]["compiler_sha256"] == digest(guest) and built["guest"]["sha256"] == digest(raw)
            and built["program_id"] == linked["program_id"] == built["guest"]["program_id"]
            and selected(linked) == nodes, "changed comparison implementation or dependencies")
    examples = check_report(run, raw, linked["program_id"], dict.fromkeys(CASES, True))
    wrong = controls(run, guest, folder, raw, nodes)
    kernel = kernel_test(folder, nodes) if lean else None
    require(hashes == list(map(digest, files)), "comparison inputs changed during replay")
    return dict(covered=PINS if kernel else {}, program_id=PROGRAM, candidate_sha256=IMAGE, kernel=kernel,
                projected_dependencies=DIRECT, shared_calls=SHARED, shared_keys=["nodeKeys", "testKeys"],
                examples=examples["cases"], rejected_mutants=wrong["cases"], execution=examples,
                failed_controls=wrong, fixture_sha256=digest(src), harness_sha256=hashes[3],
                support_sha256={path.name: h for path, h in zip(files[4:], hashes[4:])},
                scope="guarded_comparison_and_test_runner_result_equations_under_shared_calls_and_keys")


# Counterexamples here isolate a single invocation by instantiating shared
# operations. The separate guest checks execute the recursive clones and the
# linked evaluator with no substitute implementations.
BAD_PAIRS = {
    "scalar": ('(2,7,"",[],[],[])', '(2,8,"",[],[],[])'),
    "bytes": ('(3,0,"",[3],[],[])', '(3,0,"",[4],[],[])'),
    "variant": ('(6,3,"",[],[1],[])', '(6,3,"",[],[0],[])'),
    "list": ('(7,0,"",[],[0,0],[])', '(7,0,"",[],[0,1],[])'),
    "tuple": ('(5,0,"",[],[1,1],[])', '(5,0,"",[],[1],[])'),
    "map_key": ('(8,0,"",[],[],[(0,1)])', '(8,0,"",[],[],[(1,0)])'),
    "map_value": ('(8,0,"",[],[],[(0,1)])', '(8,0,"",[],[],[(0,0)])'),
}


def negative_equations(nodes, refs, lines, claims, params, values, result):
    for label in FAULTS:
        name = CASES[label][0]
        fn = change(nodes[name], label)
        if name == CMP:
            body, _ = projection(fn, refs, indexed=CompareIndex(fn))
            x, y = BAD_PAIRS[label]
            lines.append(f"""theorem wrong_{label} :
    let x0 : Heap := [(2,-4,"",[],[],[]), (2,8,"",[],[],[]), {x}, {y}]
    let x1 : W := 2
    let x2 : W := 3
    let again : Cmp := fun _ => orderW
    let bin_bytes_lt : BytesLt := fun _ _ => true
    ({body} : W) ≠ compareRule bin_bytes_lt x0 x1 x2 (gate again x0 x1 x2) := by decide
""")
        else:
            body, _ = projection(fn, refs, indexed=TestIndex(fn))
            # One test with a body. The evaluator can make either the
            # counters or the passed-in budget observable.
            outcome = {
                "failure": '.inl "example"',
                "ordered": 'if fuel == 1034 then .inl "one" else .inl "other"',
                "steps": '.inr (0,0,([],1,0,0,1,"",false,mocks,0,0,1))',
                "selected": '.inl "example"',
            }[label]
            lines.append(f"""def altered_{label} {params} : {result} := {body}
theorem wrong_{label} :
    let mocks := ((none : Option (List W)), (none : Option (List W)),
                  emptyMap (K := String) (V := Octets), emptyMap (K := String) (V := Octets))
    let entry : RunnerNode := ([1],none,1,[],0,0,[],none,none,none,some [],mocks)
    let x0 : {shape(fn['in'][0])} := ("",[],putMap emptyMap [1] entry,emptyMap,[])
    let x1 := false
    let x2 : W := 0
    let vm_primary_alias := fun (_ : String → Option Octets) (_ : Octets) => "test"
    let vm_eval_region : {signature(nodes['vm.eval_region'])} := fun fuel _ _ _ _ _ _ _ => {outcome}
    let nodeKeys := fun (_ : Octets → Option RunnerNode) => [([1] : Octets)]
    let testKeys := fun (_ : (String × Octets) → Option RunnerNode) => [("test", ([1] : Octets))]
    altered_{label} {values} ≠ expectedRun {values} := by decide
""")
        claims.add("wrong_" + label)
