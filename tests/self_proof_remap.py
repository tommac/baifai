"""Check ir.remap_ops and its three dependencies in the guest, and project them to Lean.

Trust the guest inspector, the exact CFG-to-Lean correspondence below, and shared
meanings of primitive operations. Abstract maps by their lookup functions. Lists
have a signed-i64 length. No claim about the concrete VM, allocation or native code.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import subprocess

from guarantees import digest, require
from self_proof_lean import VERSION

SOURCE = Path(__file__).resolve().parents[1] / "compiler/compiler.bf2.json"
LOOP, ONE, READ, GET = NAMES = ("ir.remap_ops", "ir.remap_op", "ir.op_u", "ir.map_i64_i64_get")
PAIR = {"tuple": ["i64", "i64"]}
OPS, TABLE = {"list": PAIR}, {"map": ["i64", "i64"]}
# Only these SSA operands vary between the compiler and the three controls.
EDGES = {"selected": ("%10", "%15", "%13"), "wrongOutput": ("%8", "%15", "%13"),
         "wrongRank": ("%10", "%5", "%13"), "lostFailure": ("%10", "%15", "%4")}


def equal(x, y):
    return json.dumps(x, sort_keys=True) == json.dumps(y, sort_keys=True)


def closure(module):
    fns = [n for n in module["declarations"] if n["bind"] in NAMES]
    require(len(fns) == len(NAMES) and module["partial"] is False, "missing remap definitions")
    functions = {fn["bind"]: fn for fn in fns}
    require(functions.keys() == set(NAMES) and all(module["aliases"][name] == "#" + fn["node_id"]
            for name, fn in functions.items()), "wrong remap identities")
    return functions


def project(fns):
    """Match every block, value, helper identity, type and edge. Reject extra contracts."""
    def check(name, args, out, blocks):
        fn = fns[name]
        expected = {"bind": name, "k": "fn", "node_id": fn["node_id"], "eff": [], "in": args,
                    "out": out, "body": {"b": blocks}}
        require(equal(fn, expected), (name, "outside the reviewed remap projection"))
        return "#" + fn["node_id"]

    def b(params, ins, term, **kwargs):
        return dict(p=params, i=ins, t=term, **kwargs)

    get = check(GET, [TABLE, "i64"], "i64", [
        b([], [[0, "map_get", "$0", "$1"]], ["match", "%0", [[1], [2]]]),
        b(["unit"], [], ["ret", -1]), b(["i64"], [], ["ret", "^0"])])
    read = check(READ, [OPS, "i64"], PAIR, [
        b([], [[0, "list_get", "$0", "$1"]], ["match", "%0", [[1], [2]]]),
        b(["unit"], [[1, "tup", 0, 0]], ["ret", "%1"]), b([PAIR], [], ["ret", "^0"])])
    one = check(ONE, [PAIR, TABLE], {"tuple": [PAIR, "bool"]}, [
        b([], [[0, "proj", 0, "$0"], [1, "proj", 1, "$0"], [2, "eq", "%0", 6]],
          ["br", "%2", [1], [2]]),
        b([], [[3, "call", get, "$1", "%1"], [4, "ge", "%3", 0], [5, "sel", "%4", "%3", "%1"],
               [6, "tup", 6, "%5"], [7, "tup", "%6", "%4"]], ["ret", "%7"]),
        b([], [[8, "tup", "$0", True]], ["ret", "%8"])])
    step = fns[LOOP]["body"]["b"][3]
    pushed, rank, flag = step["i"][3][3], step["t"][1][4], step["t"][1][3]
    check(LOOP, [OPS, TABLE], {"tuple": [OPS, "bool"]}, [
        b([], [[0, "list_len", "$0"], [1, "list_new", PAIR]], ["jmp", [1, 0, "%1", True, "%0"]]),
        b(["i64", OPS, "bool", "i64"], [[2, "copy", "^0"], [3, "copy", "^1"], [4, "copy", "^2"],
          [5, "copy", "^3"], [6, "ge", "%2", "%0"]], ["br", "%6", [2], [3]], loop=True, dec="%5"),
        b([], [[7, "tup", "%3", "%4"]], ["ret", "%7"]),
        b([], [[8, "call", read, "$0", "%2"], [9, "call", one, "%8", "$1"], [10, "proj", 0, "%9"],
               [11, "list_push", "%3", pushed], [12, "proj", 1, "%9"], [13, "and", "%4", "%12"],
               [14, "wadd", "%2", 1], [15, "wsub", "%0", "%14"]], ["jmp", [1, "%14", "%11", flag, rank]])])
    return pushed, rank, flag


def cases():
    """The simple cases also appear as Lean counterexamples. Expected values are external."""
    lo, hi = -(1 << 63), (1 << 63) - 1
    examples = [
        ("empty", [], [], [], True),
        ("mapped", [(6, 1)], [(1, 9)], [(6, 9)], True),
        ("missing", [(6, 1)], [], [(6, 1)], False),
        ("order", [(6, lo), (2, 1), (6, hi), (6, lo)], [(lo, 0), (hi, hi), (1, 2)],
         [(6, 0), (2, 1), (6, hi), (6, 0)], True),
        ("negative", [(6, 1), (6, 2), (6, 3)], [(1, 2), (2, lo), (3, 4)],
         [(6, 2), (6, 2), (6, 4)], False)]
    for name, ops, pairs, expected, ok in examples:
        ins = []

        def emit(op, *args):
            reg = len(ins)
            ins.append([reg, op, *args])
            return "%" + str(reg)

        def operands(xs):
            value = emit("list_new", PAIR)
            for x in xs:
                value = emit("list_push", value, emit("tup", *x))
            return value

        table = emit("map_new", "i64", "i64")
        for pair in pairs:
            table = emit("map_put", table, *pair)
        got = emit("call", "@" + LOOP, operands(ops), table)
        want = emit("tup", operands(expected), ok)
        result = emit("assert", emit("eq", got, want))
        yield {"bind": "test." + name, "k": "test", "eff": [], "in": [], "out": "unit",
               "body": {"b": [dict(i=ins, p=[], t=["ret", result])]}}


def check_remap(cli, guest, root, module, lean):
    def run(*args, reject=False):
        done = subprocess.run([cli, *args, "--json", "--full"], text=True, stdout=subprocess.PIPE,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest)), timeout=60)
        reply = json.loads(done.stdout)
        require(done.returncode == int(reject) and not reply.get("omitted")
                and not reply.get("diagnostics"), (args, str(reply)[:600]))
        return reply

    original = closure(module)
    require(project(original) == EDGES["selected"], "wrong remap edge")
    for mutation in ("restrict", "index", "sentinel"):
        bad = deepcopy(original)
        if mutation == "restrict":
            bad[LOOP]["pre"] = {"b": [dict(p=[], i=[], t=["ret", False])]}
        elif mutation == "index":
            bad[LOOP]["body"]["b"][3]["i"][6][-1] = 0
        else:
            bad[GET]["body"]["b"][1]["t"][1] = 0
        try:
            project(bad)
        except AssertionError:
            continue
        raise AssertionError(("accepted a changed remap definition", mutation))

    source = json.loads(SOURCE.read_bytes())
    tests = list(cases())
    edges, evidence = {}, {}
    for variant, edge in EDGES.items():
        fns = [deepcopy(d) for d in source["declarations"] if d["bind"] in NAMES]
        step = next(d for d in fns if d["bind"] == LOOP)["body"]["b"][3]
        if variant != "selected":
            step["i"][3][3], step["t"][1][4], step["t"][1][3] = edge
        wire, image = (root / ("remap-" + variant + ext) for ext in (".wire.json", ".bf"))
        wire.write_text(json.dumps(dict(name="remap", ir_version=2, type_pool=source["type_pool"],
                                        declarations=fns + tests)))
        built = run("self-build", wire, image, "--compiler", guest, "--cross-check")
        require(built["success"] and built["cross_checked"] and not built["partial"]
                and built["wire_sha256"] == digest(wire) and built["compiler_sha256"] == digest(guest)
                and built["sha256"] == digest(image), (variant, built))
        inspected = run("inspect", image)
        selected = closure(inspected)
        edges[variant] = project(selected)
        require(edges[variant] == edge and all(equal(selected[n], original[n]) for n in NAMES[1:])
                and equal(selected[LOOP], original[LOOP]) == (variant == "selected"), variant)
        result = run("run", image, "--no-cache", reject=variant != "selected")
        rows = {row["name"]: row for row in result["tests"]}
        require(inspected["program_id"] == result["program_id"] == built["program_id"]
                and result["success"] == (variant == "selected") and result["status"] == "complete"
                and len(result["tests"]) == len(tests) and rows.keys() == {test["bind"] for test in tests}
                and rows["test.empty"]["status"] == "passed", (variant, rows))
        item = dict(sha256=digest(image), node_id=selected[LOOP]["node_id"])
        if variant == "selected":
            require(all(r["status"] == "passed" for r in rows.values()), rows)
            item["passed"] = len(rows)
        else:
            name = "test.missing" if variant == "lostFailure" else "test.mapped"
            d = rows[name]["diagnostic"]
            require(rows[name]["status"] == "failed", d)
            if variant == "wrongRank":
                require(d["code"] == "E_DEC_NOT_DECREASING" and d["node_id"] == item["node_id"]
                        and d["details"]["curr_dec"] == d["details"]["prev_dec"] == 1, d)
            else:
                expected = (9, True) if variant == "wrongOutput" else (1, False)
                values = [{"tuple": [[{"tuple": [6, x]}], flag]} for x, flag in [(1, True), expected]]
                require(d["code"] == "E_TEST_ASSERT" and d["alias"] == name
                        and equal([v["value"] for v in d["witness"]["operands"]], values), d)
            item.update(refuted_by=d["code"], test=name)
        evidence[variant] = item
    require(len({v["node_id"] for v in evidence.values()}) == len(evidence), "reused remap controls")
    return dict(function=LOOP, compiler_sha256=digest(guest), harness_sha256=digest(Path(__file__)),
                closure={n: fn["node_id"] for n, fn in original.items()}, tests=evidence,
                kernel=kernel_test(root, edges) if lean else None, vm_refinement="unproven",
                native_refinement="unproven")


def kernel_test(root, edges):
    definitions = []
    for name, (pushed, rank, flag) in edges.items():
        fields = [{"%10": "true", "%8": "false"}[pushed], {"%15": "true", "%5": "false"}[rank],
                  {"%13": "true", "%4": "false"}[flag]]
        definitions.append(f"def {name} : Edge := ⟨{','.join(fields)}⟩")
    script = root / "RemapTest.lean"
    script.write_text(TEST.replace("EXTRACTED", "\n".join(definitions)))
    result = subprocess.run(["lean", "+" + VERSION, script.name], cwd=root,
                            env=dict(os.environ, LEAN_PATH=str(root)), text=True, timeout=60,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    require(result.returncode == 0 and "sorry" not in result.stdout, result.stdout[:1400])
    claims = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                        result.stdout, re.M)
    names = {"helper", "suffix", "exactResult", "empty", "selectedResult", "outputControl",
             "measureControl", "flagControl"}
    require(len(claims) == len(names) and set(dict(claims)) == names, result.stdout)
    for name, axioms in claims:
        require(set(axioms.split(", ")) <= {"", "propext", "Classical.choice", "Quot.sound"}, (name, axioms))
    return dict(version=VERSION, test_sha256=digest(script), axioms=dict(claims),
                property="exact_operand_list_and_success_flag_with_decreasing_rank",
                semantics="projected_ssa_with_i64_list_length_and_shared_operations")


TEST = """
abbrev Operand := Int × Int
abbrev Table := Int → Option Int
abbrev Answer := List Operand × Bool
def maxLen : Int := 9223372036854775807

-- Required result, independent of the implementation's use of a sentinel.
def spec (m : Table) (p : Operand) : Operand × Bool :=
  match m p.2 with
  | some r => if p.1 = 6 ∧ r ≥ 0 then ((6,r),true) else (p,decide (p.1 ≠ 6))
  | none => (p,decide (p.1 ≠ 6))

def answer (m : Table) (xs : List Operand) : Answer :=
  (xs.map (fun x => (spec m x).1), xs.all (fun x => (spec m x).2))

-- Actual three helpers.
def readOp (xs : List Operand) (i : Int) : Operand :=
  if i < 0 then (0,0) else xs[i.toNat]?.getD (0,0)

def remap (m : Table) (p : Operand) : Operand × Bool :=
  if p.1 = 6 then
    let r := (m p.2).getD (-1)
    let ok := decide (r ≥ 0)
    ((6,if ok then r else p.2),ok)
  else (p,true)

theorem helper (m : Table) (p : Operand) : remap m p = spec m p := by
  obtain ⟨tag, val⟩ := p
  simp only [remap, spec]
  cases h : m val <;> simp <;> grind

def wrap (z : Int) : Int :=
  (z+9223372036854775808) % 18446744073709551616 - 9223372036854775808

theorem bounded {z : Int} (lo : 0 ≤ z) (hi : z ≤ maxLen) : wrap z = z := by
  unfold wrap
  unfold maxLen at hi
  rw [Int.emod_eq_of_lt (by omega) (by omega)]
  omega

structure Edge where
  mapped : Bool
  useRemainder : Bool
  checked : Bool

def loop (e : Edge) (m : Table) (xs : List Operand) :
    Nat → Int → List Operand → Bool → Int → Option Answer
  | 0, _, _, _, _ => none
  | fuel+1, i, acc, ok, rank =>
    if i ≥ (xs.length : Int) then some (acc,ok)
    else
      let x := readOp xs i
      let v := remap m x
      let output := acc ++ [if e.mapped then v.1 else x]
      let valid := if e.checked then (ok && v.2) else ok
      let j := wrap (i+1)
      let next := if e.useRemainder then wrap (xs.length - j) else rank
      if 0 ≤ next ∧ next < rank then loop e m xs fuel j output valid next
      else none

def original : Edge := ⟨true,true,true⟩

def run (e : Edge) (m : Table) (xs : List Operand) : Option Answer :=
  loop e m xs (xs.length + 1) 0 [] true xs.length

theorem suffix (m : Table) (xs pre rest acc : List Operand) (ok : Bool)
    (splitAt : xs = pre ++ rest) (fits : (xs.length : Int) ≤ maxLen) :
    loop original m xs (rest.length+1) pre.length acc ok rest.length =
      some (acc ++ (answer m rest).1,ok && (answer m rest).2) := by
  induction rest generalizing pre acc ok with
  | nil =>
    subst xs
    simp [loop, answer]
  | cons x rest ih =>
    have size : (xs.length : Int) = (pre.length : Int) + rest.length + 1 := by
      rw [splitAt, List.length_append, List.length_cons]
      omega
    have get : readOp xs pre.length = x := by
      rw [splitAt]
      simp [readOp, show ¬ ((pre.length : Int) < 0) by omega]
    have step : wrap (pre.length + 1) = (pre.length : Int) + 1 := bounded (by omega) (by omega)
    have dec : wrap ((xs.length : Int) - (pre.length + 1)) = (rest.length : Int) := by
      rw [bounded (by omega) (by omega)]
      omega
    have after := ih (pre ++ [x]) (acc ++ [(spec m x).1]) (ok && (spec m x).2) (by simp [splitAt])
    rw [List.length_cons, loop, ite_eq_right (show ¬((pre.length : Int) ≥ xs.length) by omega)]
    simp only [original, get, helper, step, ite_true, dec]
    simp [original, answer, Bool.and_assoc] at after ⊢
    exact ⟨by omega,after⟩

theorem exactResult (m : Table) (xs : List Operand) (fits : (xs.length : Int) ≤ maxLen) :
    run original m xs = some (answer m xs) := by
  simpa [run] using suffix m xs [] xs [] true rfl fits

theorem empty (m : Table) : run original m [] = some ([],true) := by rfl

#print axioms helper
#print axioms suffix
#print axioms exactResult
#print axioms empty

EXTRACTED

theorem selectedResult (m : Table) (xs : List Operand) (fits : (xs.length : Int) ≤ maxLen) :
    run selected m xs = some (answer m xs) := exactResult m xs fits

theorem outputControl : run wrongOutput (fun _ => some 9) [(6,1)] = some ([(6,1)],true)
    ∧ answer (fun _ => some 9) [(6,1)] = ([(6,9)],true) := by decide +kernel

theorem measureControl : run wrongRank (fun _ => some 9) [(6,1)] = none
    ∧ run selected (fun _ => some 9) [(6,1)] = some ([(6,9)],true) := by decide +kernel

theorem flagControl : run lostFailure (fun _ => none) [(6,1)] = some ([(6,1)],true)
    ∧ answer (fun _ => none) [(6,1)] = ([(6,1)],false) := by decide +kernel

#print axioms selectedResult
#print axioms outputControl
#print axioms measureControl
#print axioms flagControl
"""
