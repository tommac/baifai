"""Result equations for three map operations in the guarded compiler.

Interpret each inspected branch and loop, including the actual pair reader.
The comparator is a shared arbitrary pure function, with its heap and ordered
arguments intact. Neither sorted inputs, unique keys nor ordering laws are
premises. These are external equations, separate from the guest safety proof.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from guarantees import digest, require
from self_proof_dispatch import PRELUDE, TYPES, projection, replay, shape
from self_proof_guarded import IMAGE, PROGRAM
from self_proof_results import ident
from self_proof_traversals import WALK
from self_proof_widths import check_report

GET, PUT, DEL = "vm.map_get_vid", "vm.map_put_vid", "vm.map_del_vid"
PINS = {
    GET: "0da13e9c3416e5a42967a2585c08a3a64ebb56e9c71171300ac0ef0a6123d200",
    PUT: "7db6fb592d6976fb10ed0d9e7c5c0e674f5d4c430ad4c7fe02c479a08390e624",
    DEL: "3d6a9db4188b3955d899218bea5c208fe3477e2007e159bbe4832b7d7177ac24",
}
DEPS = {
    "ir.op_u": "c5398f4c1370eab66a18f1c60682f36f2dd7366b013736b75ee7fa439f48cc24",
    "vm.val_cmp": "6539cd49d8c69e569b7642622197cc908009874ce64608efbab49a6c7b809dab",
}


def selected(view):
    require(not view["partial"] and view["ir_version"] == 2, "incomplete map inspection")
    targets = {**PINS, **DEPS}
    rows = {f["bind"]: f for f in view["declarations"] if f.get("bind") in targets}
    for name, pin in targets.items():
        fn = rows[name]
        fields = {"bind", "k", "eff", "in", "out", "body", "node_id"}
        if name == "vm.val_cmp":
            fields.add("dec")
        require(fn["k"] == "fn" and not fn["eff"] and set(fn) == fields
                and fn["node_id"] == pin and view["aliases"][name] == "#" + pin, name)
    return rows


# The map is a list of (key VID, value VID) pairs. This specification acts
# directly on that list. It does not use the SSA index, rank, or put's flag.
MODEL = """
abbrev KV := W × W
abbrev Entries := List KV
abbrev Compare := W → W → W

def lookup (cmp : Compare) (k : W) (xs : Entries) :=
  (xs.find? (fun p => cmp p.1 k == 0)).map Prod.snd

def erase (cmp : Compare) (k : W) (xs : Entries) :=
  xs.filter (fun p => !(cmp p.1 k == 0))

def put (cmp : Compare) (kv : KV) : Entries → Entries
  | [] => [kv]
  | x :: xs =>
    if (cmp kv.1 x.1).slt 0 then kv :: x :: xs
    else if cmp kv.1 x.1 == 0 then kv :: xs
    else x :: put cmp kv xs

theorem signedIndex (n : Nat) (fits : n < 2^63) :
    (BitVec.ofNat 64 n).toInt = n := by
  rw [BitVec.toInt_eq_toNat_cond, BitVec.toNat_ofNat, Nat.mod_eq_of_lt (by omega)]
  split <;> omega

-- Every read is in range, in order and from the actual source list.
theorem enumeratePairs (xs : Entries) (fits : xs.length < 2^63)
    (ys : Entries) (i : Nat) (suffix : xs.drop i = ys) :
    (positions ys.length (BitVec.ofNat 64 i)).map (ir_op_u xs) = ys := by
  induction ys generalizing i with
  | nil => rfl
  | cons x ys ih =>
    have size := congrArg List.length suffix
    rw [List.length_drop, List.length_cons] at size
    have found : xs[i]? = some x := by rw [← List.head?_drop, suffix]; rfl
    have rest : xs.drop (i+1) = ys := by rw [← List.tail_drop, suffix]; rfl
    have read : ir_op_u xs (BitVec.ofNat 64 i) = x := by
      simp [ir_op_u, readAt, signedIndex i (by omega), BitVec.toNat_ofNat,
        Nat.mod_eq_of_lt (show i < 2^64 by omega), found, show ¬ (i : Int) < 0 by omega]
    rw [List.length_cons, positions, List.map_cons, read]
    have tailEq := ih (i+1) rest
    rw [BitVec.ofNat_add] at tailEq
    exact congrArg (List.cons x) tailEq

def scan (advance : KV → S → Sum R S) (finish : S → R) : Entries → S → R
  | [], s => finish s
  | x :: xs, s => match advance x s with
    | .inl r => r
    | .inr t => scan advance finish xs t

theorem scanPositions (xs : Entries) (advance : KV → S → Sum R S) (finish : S → R)
    (indices : List W) (i : W) (s : S) :
    foldUntil (fun j => advance (ir_op_u xs j)) (fun _ => finish) indices i s =
    scan advance finish (indices.map (ir_op_u xs)) s := by
  induction indices generalizing s i with
  | nil => rfl
  | cons j js ih =>
    rw [foldUntil, List.map_cons, scan]
    cases a : advance (ir_op_u xs j) s with
    | inl r => rfl
    | inr t => exact ih (j+1) t

theorem listResult (xs : Entries) (fits : xs.length < 2^63)
    (advance : KV → S → Sum R S) (finish : S → R)
    (body : W → S → W → Sum R (W × S × W)) (s : S) (rank : W)
    (eq : ∀ j t g, body j t g = step (sizeW xs) (fun i => advance (ir_op_u xs i)) (fun _ => finish) j t g) :
    walk body (steps 0 (sizeW xs) + 1) 0 s rank = some (scan advance finish xs s) := by
  rw [compareWalk _ _ _ _ _ _ _ eq]
  have len : steps 0 (sizeW xs) = xs.length := by simp [steps, sizeW, signedIndex _ fits]
  have cells := enumeratePairs xs fits xs 0 (by simp)
  unfold required
  rw [scanPositions, len]
  exact congrArg (fun l => some (scan advance finish l s)) cells

def getStep (cmp : Compare) (k : W) (p : KV) (_ : Unit) : Sum (Option W) Unit :=
  if cmp p.1 k == 0 then .inl (some p.2) else .inr ()

theorem getResult (cmp : Compare) (k : W) (xs : Entries) :
    scan (getStep cmp k) (fun _ => none) xs () = lookup cmp k xs := by
  induction xs with
  | nil => rfl
  | cons x xs ih =>
    unfold lookup at *
    cases h : cmp x.1 k == 0 <;> simp only [scan, getStep, List.find?_cons, h] <;> simp [ih]

def delStep (cmp : Compare) (k : W) (p : KV) (acc : Entries) : Sum Entries Entries :=
  .inr (if cmp p.1 k == 0 then acc else acc ++ [p])

theorem delResult (cmp : Compare) (k : W) (xs acc : Entries) :
    scan (delStep cmp k) id xs acc = acc ++ erase cmp k xs := by
  induction xs generalizing acc with
  | nil => simp [scan, erase]
  | cons x xs ih =>
    unfold erase at *
    cases h : cmp x.1 k == 0 <;> simp only [scan, delStep, List.filter_cons, h] <;> simp [ih]

def putStep (cmp : Compare) (kv p : KV) (s : Entries × Bool) :
    Sum Entries (Entries × Bool) :=
  let c := cmp kv.1 p.1
  if s.2 then .inr (s.1 ++ [p], true)
  else if c.slt 0 then .inr ((s.1 ++ [kv]) ++ [p], true)
  else .inr (s.1 ++ [if c == 0 then kv else p], c == 0)

def finishPut (kv : KV) (s : Entries × Bool) :=
  if s.2 then s.1 else s.1 ++ [kv]

theorem putResult (cmp : Compare) (kv : KV) (xs acc : Entries) (done : Bool) :
    scan (putStep cmp kv) (finishPut kv) xs (acc, done) =
      acc ++ (if done then xs else put cmp kv xs) := by
  induction xs generalizing acc done with
  | nil => cases done <;> simp [scan, finishPut, put]
  | cons x xs ih =>
    cases done <;> cases a : (cmp kv.1 x.1).slt 0 <;> cases b : cmp kv.1 x.1 == 0 <;>
      simp only [scan, putStep, a, b, put] <;> simp [ih]
"""

# Couple the complete inspected transitions to the independently stated
# list equations, including all three put back edges and the early lookup.
PROOFS = {
    GET: ("lookup cmp x2 x1", "getResult cmp x2 x1"),
    DEL: ("erase cmp x2 x1", "delResult cmp x2 x1 []"),
    PUT: ("put cmp (x2,x3) x1", "putResult cmp (x2,x3) x1 [] false"),
}


def kernel_test(root, nodes):
    refs = {"#" + f["node_id"]: f for f in nodes.values()}
    reader, calls = projection(nodes["ir.op_u"], refs)
    require(not calls, "changed pair reader")
    lines = [PRELUDE, WALK, f"def ir_op_u (x0 : List (W × W)) (x1 : W) : W × W := {reader}", MODEL]
    claims = {"advancement", "answer", "compareWalk", "signedIndex", "enumeratePairs", "scanPositions",
              "listResult", "getResult", "delResult", "putResult"}
    for name, (spec, proof) in PROOFS.items():
        fn = nodes[name]
        body, calls = projection(fn, refs, (1, "%0"))
        require({f["bind"] for f in calls} == DEPS.keys(), "changed map dependencies")
        comparator = " → ".join(map(shape, [*nodes["vm.val_cmp"]["in"], nodes["vm.val_cmp"]["out"]]))
        inputs = " ".join(f"(x{i} : {shape(t)})" for i, t in enumerate(fn["in"]))
        k = ident(name)
        lines.append(f"""theorem result_{k} (vm_val_cmp : {comparator}) {inputs}
    (fits : x1.length < 2^63) :
    let cmp := vm_val_cmp x0
    ({body} : Option {shape(fn['out'])}) = some ({spec}) := by
  let cmp := vm_val_cmp x0
  have result := {proof}
  dsimp only
  try simp at result
  rw [← result]
  apply listResult x1 fits
  intro j t rank
  dsimp only [step, getStep, putStep, delStep, finishPut, id, cmp]
  repeat' first | rfl | split
""")
        claims.add("result_" + k)
    negative_equations(nodes, refs, lines, claims)
    lines.extend("#print axioms " + n for n in sorted(claims))
    return replay(root, "MapResults", lines, claims,
                  "inspected_map_loops_and_pair_lookup_with_signed_lengths_and_arbitrary_pure_comparator")


# The two different IDs 1 and 3 refer to equal values. The fourth pair
# exercises the post-insertion tail, even for the noncanonical input below.
HEAP = (-8, 0, 12, 0)
DATA = [(0, 6), (1, 7), (3, 8), (2, 9)]
GAP = [(0, 6), (2, 9)]
CASES = {
    "get_empty": (GET, [], 1, None),
    "get_miss": (GET, GAP, 3, None),
    "get_first": (GET, DATA, 3, 7),
    "get_last": (GET, DATA, 2, 9),
    "del_empty": (DEL, [], 0, []),
    "del_absent": (DEL, GAP, 1, GAP),
    "del_all": (DEL, DATA, 3, GAP),
    "put_empty": (PUT, [], 1, [(1, 42)]),
    "put_first": (PUT, [(1, 7), (2, 9)], 0, [(0, 42), (1, 7), (2, 9)]),
    "put_mid": (PUT, GAP, 1, [(0, 6), (1, 42), (2, 9)]),
    "put_last": (PUT, [(0, 6)], 2, [(0, 6), (2, 42)]),
    "put_replace": (PUT, DATA, 3, [(0, 6), (3, 42), (3, 8), (2, 9)]),
    "put_unsorted": (PUT, [(2, 9), (1, 7)], 1, [(1, 42), (2, 9), (1, 7)]),
}

# Each test invokes its own clone with exactly one altered instruction.
# A fault must violate the same required result both in Lean and in the VM.
FAULTS = {
    "get_first": (9, 2, 0),              # return the key
    "get_last": (8, 1, "ne"),             # stop on a miss
    "del_all": (9, 1, "ne"),              # keep only matches
    "put_mid": (19, 3, "%1"),             # lose the larger entry
    "put_first": (16, 1, "gt"),           # reverse the order
    "put_last": (9, 4, "%4"),             # omit the final append
    "put_replace": (23, 3, "%10"),        # keep the old value
    "put_unsorted": (12, 3, "%1"),        # overwrite the tail
}


def change(fn, label):
    changed = deepcopy(fn)
    changed["bind"] = "wrong." + label
    reg, pos, value = FAULTS[label]
    inst, = [i for b in changed["body"]["b"] for i in b["i"] if i[0] == reg]
    require(inst[pos] != value, label)
    inst[pos] = value
    return changed


def negative_equations(nodes, refs, lines, claims):
    # A single pure comparator witnesses all projection failures. It orders
    # IDs 0 < 1 = 3 < 2 by rank. Only the sign and zero test are observed.
    for label in FAULTS:
        name, rows, key, _ = CASES[label]
        fn = change(nodes[name], label)
        body, _ = projection(fn, refs, (1, "%0"))
        lines.append(f"""theorem wrong_{label} :
    let x0 : {shape(fn['in'][0])} := []
    let x1 : Entries := {rows}
    let x2 : W := {key}
    let x3 : W := 42
    let rank := fun i : W => if i == 3 then (1 : W) else i
    let vm_val_cmp := fun (_ : {shape(fn['in'][0])}) (a b : W) => rank a - rank b
    let cmp := vm_val_cmp x0
    ({body} : Option {shape(fn['out'])}) ≠ some ({PROOFS[name][0]}) := by decide
""")
        claims.add("wrong_" + label)


def fixture():
    lines = ["!bf2 maps", '!use "progress.bf" (' + " ".join("@" + n for n in (*PINS, *DEPS)) + ")", TYPES]
    heap = "(list V " + " ".join(f'(tup 2 {v} "" b"" (list_new I) (list_new Pair))' for v in HEAP) + ")"

    def pairs(xs):
        return "(list Pair" + "".join(f" (tup {k} {v})" for k, v in xs) + ")"

    for label, (name, rows, k, result) in CASES.items():
        args = f"{heap} {pairs(rows)} {k}" + (" 42" if name == PUT else "")
        if name == GET:
            want = "(none O<I>)" if result is None else f"(some O<I> {result})"
        else:
            want = pairs(result)
        lines.append(f"test {label}: (assert (== (@{name} {args}) {want}))")
    return "\n".join(lines) + "\n"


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
            and built["program_id"] == view["program_id"] and selected(view) == nodes, "changed map controls")
    for label in FAULTS:
        name = CASES[label][0]
        fn, = [f for f in view["declarations"] if f.get("bind") == "wrong." + label]
        expected = dict(change(nodes[name], label), node_id=fn["node_id"])
        require(fn["node_id"] != PINS[name] and json.dumps(fn, sort_keys=True) == json.dumps(expected, sort_keys=True),
                ("different map fault", label))
    return check_report(run, raw, view["program_id"], dict.fromkeys(FAULTS, False))


def check_maps(cli, guest, root, lean, guarded):
    require(PROOFS.keys() == PINS.keys() == {case[0] for case in CASES.values()}
            == {CASES[k][0] for k in FAULTS} and len(CASES) == 13 and len(FAULTS) == 8,
            "lost map result or control")
    folder = root / "maps"
    folder.mkdir(exist_ok=True)
    candidate = root / "guarded/progress.bf"
    files = [cli, guest, candidate, Path(__file__),
             *(Path(__file__).with_name(f"self_proof_{p}.py") for p in ("dispatch", "traversals", "widths"))]
    hashes = list(map(digest, files))
    require(guarded["strict"] == "proven" and guarded["candidate_sha256"] == hashes[2] == IMAGE
            and guarded["program_id"] == PROGRAM and guarded["proof_scope"]["compiler_sha256"] == hashes[1]
            and all(guarded["proved_functions"].get(n) == pin for n, pin in {**PINS, **DEPS}.items()),
            "map results require the actual guarded safety proof and dependencies")

    def run(*args, fail=False):
        p = subprocess.run([cli, *args, "--json", "--full"], text=True, capture_output=True, timeout=90,
                           env=dict(os.environ, BAIFAI_COMPILER=str(guest), LEAN_NUM_THREADS="1"))
        require(p.returncode == int(fail), (args, p.stdout[:900], p.stderr[:400]))
        doc = json.loads(p.stdout)
        require(not doc.get("omitted"), "incomplete map reply")
        if args[0] == "run":
            require(doc["status"] == "complete" and not doc["diagnostics"], "incomplete map tests")
        return doc

    view = run("inspect", candidate)
    require(view["program_id"] == PROGRAM, "wrong map candidate")
    nodes = selected(view)
    src, raw = folder / "maps.bfc", folder / "maps.bf"
    src.write_text(fixture())
    built = run("assemble", src, raw, "--link", candidate)
    linked = run("inspect", raw)
    require(built["success"] and not built["diagnostics"] and built["guest"]["cross_checked"]
            and built["guest"]["compiler_sha256"] == digest(guest) and built["guest"]["sha256"] == digest(raw)
            and built["program_id"] == linked["program_id"] == built["guest"]["program_id"]
            and selected(linked) == nodes, "different map implementations or dependencies")
    examples = check_report(run, raw, linked["program_id"], dict.fromkeys(CASES, True))
    wrong = controls(run, guest, folder, raw, nodes)
    kernel = kernel_test(folder, nodes) if lean else None
    require(hashes == list(map(digest, files)), "map inputs changed while checking")
    return dict(covered=PINS if kernel else {}, program_id=PROGRAM, candidate_sha256=IMAGE,
                dependencies=DEPS, kernel=kernel, examples=examples["cases"], rejected_mutants=wrong["cases"],
                execution=examples, failed_controls=wrong, fixture_sha256=digest(src), harness_sha256=hashes[3],
                support_sha256={path.name: h for path, h in zip(files[4:], hashes[4:])},
                scope="projected_map_results_for_every_representable_list_under_a_shared_pure_vm_val_cmp")
