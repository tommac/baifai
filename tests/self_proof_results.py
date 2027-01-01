"""Independent result tests of the v3 compiler's sequence, arena and state helpers.

Fast path: guest strict safety proofs for the exact linked nodes, plus one public
I/O example and a wrong-body control per node. Optional kernel path: compare the
inspected computations with independent result equations, for every input. The
inspector, the total SSA subset projection and the shared primitives are trusted.
This does not prove the VM, its allocation limits or the guest proof procedure.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import subprocess

from guarantees import digest, require, scope
from self_proof_lean import VERSION


FIXTURE = Path(__file__).resolve().parents[1] / "verification/structural.bfc"


def seq(t):
    return {"list": t}


def tup(*types):
    return {"tuple": list(types)}


def opt(t):
    return {"sum": ["unit", t]}


def result(t):
    return {"sum": ["str", t]}


# Independent v2 signatures and data layouts. Never take defaults, tags, slots,
# argument order or permitted inputs from the function under test.
I, B, S, Y = "i64", "bool", "str", "bytes"
PAIR = tup(I, I)
BR = tup(I, seq(PAIR))
TERM = tup(I, PAIR, seq(BR), S)
INST = tup(I, I, I, I, I, S, Y, I, S, Y, seq(PAIR))
BLOCK = tup(seq(I), B, opt(PAIR), opt(PAIR), seq(INST), TERM)
REGION = opt(seq(BLOCK))
MOCKS = tup(opt(seq(I)), opt(seq(I)), {"map": [S, Y]}, {"map": [S, Y]})
NODE = tup(Y, opt(S), I, seq(I), I, I, seq(Y), REGION, REGION, REGION, REGION, MOCKS)
JSON = tup(I, I, S, seq(I), {"map": [S, I]})
VAL = tup(I, I, S, Y, seq(I), seq(PAIR))
ARENA = seq(VAL)
STATE = tup(ARENA, I, I, I, I, S, B, MOCKS, I, I, I)
READS = {
    "check.boollist_u": (seq(B), "[]"),
    "ir.bool_u": (B, "false"),
    "ir.brt_u": (BR, "(0, [])"),
    "ir.bytes_u": (Y, "[]"),
    "ir.i64list_u": (seq(I), "[]"),
    "ir.inst_u": (INST, '(0, 3, 0, 0, 0, "", [], 0, "", [], [])'),
    "ir.op_u": (PAIR, "(0, 0)"),
    "ir.str_u": (S, '""'),
    "ir.type_entry_u": (tup(I, seq(I)), "(0, [])"),
    "ir.block_u": (BLOCK, '([], false, none, none, [], (0, (0, 0), [], ""))'),
    "ir.node_u": (NODE, "([], none, 1, [], 0, 0, [], none, none, none, none, (none, none, [], []))"),
    "json.node_u": (JSON, '(0, 0, "", [], [])'),
    "vm.opt_i64_u": (opt(I), "none"),
    "vm.val_u": (VAL, '(0, 0, "", [], [], [])'),
}
WRITES = {
    "check.set_boollist_u": seq(B), "check.set_i64list_u": seq(I), "ir.set_bool_u": B,
    "ir.set_bytes_u": Y, "ir.set_i64_u": I, "ir.set_node_u": NODE, "vm.set_opt_i64_u": opt(I),
}
ALLOC = {
    "vm.alloc_val": ([VAL], "x1"),
    "vm.alloc_bytes": ([Y], '(3, 0, "", x1, [], [])'),
    "vm.alloc_i64": ([I], '(2, x1, "", [], [], [])'),
    "vm.alloc_list": ([seq(I)], '(7, 0, "", [], x1, [])'),
    "vm.alloc_map": ([seq(PAIR)], '(8, 0, "", [], [], x1)'),
    "vm.alloc_str": ([S], '(4, 0, x1, [], [], [])'),
    "vm.alloc_sum": ([I, I], '(6, x1, "", [], [x2], [])'),
}
OPTIONS = {
    "bin.slice_u": ([Y, I, I], Y, "(slice? x0 x1 x2).getD []"),
    "bin.read_slice": ([Y, I, I], result(tup(Y, I)),
                       'match slice? x0 x1 (x1 + x2) with | none => .inl "E_MODULE_DECODE: slice EOF" '
                       '| some bs => .inr (bs, x1 + x2)'),
    "bin.read_u8": ([Y, I], result(PAIR),
                    'match byte? x0 x1 with | none => .inl "E_MODULE_DECODE: unexpected EOF" '
                    '| some b => .inr (b, x1 + 1)'),
    "bin.hex_nibble": ([I], opt(I),
                       'if (48 : W).sle x0 && x0.sle 57 then some (x0 - 48) else '
                       'if (97 : W).sle x0 && x0.sle 102 then some (x0 - 87) else '
                       'if (65 : W).sle x0 && x0.sle 70 then some (x0 - 55) else none'),
    "vm.checked_neg": ([I], result(I),
                       '''if x0 == 9223372036854775808 then .inl "E_OVERFLOW: signed 64-bit overflow in 'neg'" else .inr (0 - x0)'''),
    "wire.parse_u32_json": ([seq(JSON), I], result(I),
                            'let n := (read? x0 x1).getD (0, 0, "", [], []); '
                            'if (n.1 == 2) && ((0 : W).sle n.2.1 && n.2.1.sle 4294967295) '
                            'then .inr n.2.1 else .inl "E_WIRE: expected u32 integer"'),
    "check.term_targets": ([TERM], seq(BR),
                           'if (1 : W).sle x0.1 && x0.1.sle 3 then x0.2.2.1 else []'),
}
SPEC = {
    **{name: ([seq(t), I], t, f"(read? x0 x1).getD {default}") for name, (t, default) in READS.items()},
    **{name: ([seq(t), I, t], seq(t), "if x1.toInt < 0 then x0 else x0.set x1.toNat x2")
       for name, t in WRITES.items()},
    **{name: ([ARENA, *ts], tup(I, ARENA), f"(position x0, x0 ++ [{v}])")
       for name, (ts, v) in ALLOC.items()},
    "json.push_node": ([seq(JSON), *JSON["tuple"]], tup(I, seq(JSON)), "(position x0, x0 ++ [(x1, x2, x3, x4, x5)])"),
    **{name: ([STATE, t], STATE, "let (a, b, c, d, e, f, g, h, i, j, k) := x0; " + equation)
       for name, t, equation in [
           ("vm.add_depth", I, "(a, b, c, d, e, f, g, h, i, j, k + x1)"),
           ("vm.add_contract_depth", I, "(a, b, c, d + x1, e, f, g, h, i, j, k)"),
           ("vm.set_arena", ARENA, "(x1, b, c, d, e, f, g, h, i, j, k)"),
       ]},
    **OPTIONS,
}


def break_result(name, blocks):
    # All changes are type preserving. No changed contract, test or input.
    ins = blocks[0]["i"]
    if name in READS or name in WRITES:
        ins[0][3] = 9
    elif name in ("vm.alloc_val", "json.push_node"):
        ins[-1][2] = 0
    elif name in ALLOC:
        ins[-2][2] = 0
    elif name in ("vm.add_depth", "vm.add_contract_depth"):
        next(i for i in ins if i[1] == "wadd")[1] = "wsub"
    elif name == "vm.set_arena":
        ins.insert(0, [11, "proj", 0, "$0"])
        ins[-1][2] = "%11"
    elif name == "check.term_targets":
        ins[1][3] = 2
    elif name == "wire.parse_u32_json":
        ins[5][3] = 4294967294
    elif name == "bin.hex_nibble":
        blocks[3]["i"][0][3] = 86
    elif name == "vm.checked_neg":
        blocks[2]["i"][0][1] = "wadd"
    elif name == "bin.read_u8":
        blocks[2]["i"][1][3] = 2
    elif name == "bin.read_slice":
        ins[0][1] = "wsub"
    elif name == "bin.slice_u":
        ins[0][3] = 0
    else:
        raise AssertionError(name)


def check_results(cli, guest, root, module, lean):
    def run(*args, fail=False):
        p = subprocess.run([cli, *args, "--json", "--full"], text=True, stdout=subprocess.PIPE,
                           env=dict(os.environ, BAIFAI_COMPILER=str(guest)), timeout=90)
        data = json.loads(p.stdout)
        require(p.returncode == int(fail) and not data.get("omitted"), (args, p.stdout[:700]))
        return data

    harness = Path(__file__).resolve()
    inputs = [cli, guest, FIXTURE, harness]
    before = list(map(digest, inputs))
    validate = {name: module["aliases"][name][1:] for name in SPEC}
    nodes = {n["bind"]: n for n in module["declarations"] if n.get("bind") in SPEC}
    require(len(validate) == len(nodes) == len(set(validate.values())) == 39, "missing result targets")
    for name, fn in nodes.items():
        args, out, _ = SPEC[name]
        require(set(fn) == {"in", "out", "bind", "eff", "k", "node_id", "body"}
                and fn["node_id"] == validate[name] and fn["k"] == "fn" and fn["in"] == args
                and fn["out"] == out and not fn["eff"], ("changed domain or result", name))

    image = root / "structural.bf"
    proved = run("build-total", FIXTURE, image)
    require(proved["success"] and proved["total_proven"] and not proved["diagnostics"]
            and proved["proof_scope"] == scope(image, guest) and proved["guest"]["cross_checked"]
            and proved["guest"]["compiler_sha256"] == digest(guest), "missing linked proof scope")
    reports = {r["alias"]: r for r in proved["verification"]}
    checked = run("inspect", image)
    require(not checked["partial"] and checked["program_id"] == proved["program_id"] == proved["guest"]["program_id"],
            "changed linked program")
    linked = {n["bind"]: n for n in checked["declarations"] if n.get("bind") in SPEC}
    for name, node_id in validate.items():
        report = reports[name]
        require(report["node_id"] == node_id and checked["aliases"][name] == "#" + node_id
                and report["certificate"]["status"] == "proven", ("unproven linked function", name))
        claim = dict(report["certificate"], status="claimed", verdict="proven")
        expected = dict(nodes[name], cert=claim)
        require(json.dumps(linked[name], sort_keys=True) == json.dumps(expected, sort_keys=True),
                ("changes to the linked node besides the certificate", name))

    def exercise(path, program, broken):
        report = run("run", path, "--no-cache", fail=broken)
        tests = report["tests"]
        require(report["program_id"] == program and report["success"] is (not broken)
                and len(tests) == len(SPEC) and {t["name"] for t in tests} == {"r." + n for n in SPEC},
                ("incomplete result cases", report))
        for t in tests:
            if broken:
                require(t["status"] == "failed" and t["diagnostic"]["code"] == "E_TEST_ASSERT", t)
            else:
                require(t["status"] == "passed", t)

    exercise(image, proved["program_id"], False)
    wire = run("inspect", image, "--source")
    # Mutants share no corrupted dependency: preserve unaltered versions of the
    # two callees in this test set. Only the test's own direct target changes.
    bad = {d["bind"]: d for d in wire["declarations"] if d.get("bind") in SPEC}
    for dep in ("vm.alloc_val", "json.node_u"):
        wire["declarations"].append(dict(bad[dep], bind="correct." + dep, body=deepcopy(bad[dep]["body"])))
    for name, d in bad.items():
        for block in d["body"]["b"]:
            for inst in block["i"]:
                if inst[1] == "call":
                    require(inst[2] in ("@vm.alloc_val", "@json.node_u"), inst)
                    inst[2] = "@correct." + inst[2][1:]
        break_result(name, d["body"]["b"])
    source, broken = root / "structural-mutants.bf2.json", root / "structural-mutants.bf"
    source.write_text(json.dumps(wire))
    compiled = run("self-build", source, broken, "--compiler", guest, "--cross-check")
    require(compiled["success"] and compiled["cross_checked"] and compiled["compiler_sha256"] == digest(guest)
            and compiled["sha256"] == digest(broken) and compiled["wire_sha256"] == digest(source), compiled)
    mutants = run("inspect", broken)
    require(mutants["program_id"] == compiled["program_id"] and not mutants["partial"], "incomplete mutation")
    altered = {n["bind"]: n for n in mutants["declarations"] if n.get("bind") in SPEC}
    for name, original in nodes.items():
        changed = altered[name]
        require(changed["node_id"] != validate[name] and changed["body"] != original["body"]
                and changed == dict(original, node_id=changed["node_id"], body=changed["body"]),
                ("lost mutant or changed domain", name))
    exercise(broken, compiled["program_id"], True)
    examples = {t["bind"][2:]: t for t in checked["declarations"] if t["k"] == "test"}
    kernel = kernel_test(root, nodes, altered, examples) if lean else None
    require(before == list(map(digest, inputs)), "changed result inputs")
    return dict(linked_safety=validate, strict_scope=proved["proof_scope"], vm_examples=len(validate),
                rejected_mutants=len(altered), mutant_image_sha256=compiled["sha256"],
                example_sha256=before[2], harness_sha256=before[3], kernel=kernel)


# Lean primitives for finite mathematical lists with signed 64-bit indices.
# Widening an octet zero-extends it. Lengths are represented modulo 2^64.
# A map is a sequence of entries. Only its empty constructor is projected.
PRELUDE = """
set_option autoImplicit false
set_option linter.unusedVariables false
abbrev W := BitVec 64
abbrev Octets := List (BitVec 8)
def position {α : Type} (xs : List α) : W := BitVec.ofNat 64 xs.length
def read? {α : Type} (xs : List α) (i : W) : Option α :=
  if i.toInt < 0 then none else xs[i.toNat]?
def write? {α : Type} (xs : List α) (i : W) (a : α) : Option (List α) :=
  if i.toInt < 0 then none else
  if i.toNat < xs.length then some (xs.set i.toNat a) else none
def slice? (xs : Octets) (i j : W) : Option Octets :=
  if 0 ≤ i.toInt ∧ i.toInt ≤ j.toInt ∧ j.toNat ≤ xs.length
  then some ((xs.drop i.toNat).take (j.toNat - i.toNat)) else none
def byte? (xs : Octets) (i : W) : Option W := (read? xs i).map (BitVec.setWidth 64)
theorem byField {α β : Type} {x y : α} (f : α → β) (h : f x ≠ f y) : x ≠ y :=
  fun eq => h (congrArg f eq)
theorem wholeWrite {α : Type} (xs : List α) (i : W) (v : α) :
    (match write? xs i v with | none => xs | some ys => ys) =
    (if i.toInt < 0 then xs else xs.set i.toNat v) := by
  by_cases neg : i.toInt < 0
  · simp [write?, neg]
  by_cases valid : i.toNat < xs.length
  · simp [write?, neg, valid]
  simp [write?, neg, valid, List.set_eq_of_length_le (Nat.le_of_not_gt valid)]
#print axioms wholeWrite
"""


def lean_type(t):
    if isinstance(t, str):
        return {I: "W", B: "Bool", S: "String", Y: "Octets", "unit": "Unit"}[t]
    (tag, data), = t.items()
    if tag == "tuple":
        return "(" + " × ".join(map(lean_type, data)) + ")"
    if tag == "sum":
        l, r = data
        if l == "unit":
            return f"(Option {lean_type(r)})"
        require(l == S, t)
        return f"(Sum String {lean_type(r)})"
    if tag == "map":
        return f"(List {lean_type(tup(*data))})"
    require(tag == "list", t)
    return f"(List {lean_type(data)})"


def ident(name):
    return name.replace(".", "_")


def projection(fn, dependencies, witness=None):
    """Render only total tree-shaped SSA. One optional match, no hidden calls.
    In witness mode retain the actual inputs of the linked example's only call.
    """
    blocks = fn["body"]["b"]
    require(set(fn["body"]) == {"b"}, "extra region data")
    visited = set()

    def block(number, params, inherited):
        require(type(number) is int and 0 <= number < len(blocks) and number not in visited, number)
        visited.add(number)
        row = blocks[number]
        require(set(row) == {"i", "p", "t"} and len(row["p"]) == len(params), row)
        env = {**inherited, **{f"^{k}": value for k, value in enumerate(params)}}

        def value(x):
            if x is None:
                return "()"
            if type(x) is bool:
                return "true" if x else "false"
            if type(x) is int:
                return f"({x} : W)"
            return env[x]

        lets = []
        for reg, op, *args in row["i"]:
            require(type(reg) is int and reg >= 0 and f"%{reg}" not in env, reg)
            if op == "const_str":
                s, = args
                require(type(s) is str and s.isascii() and s.isprintable(), s)
                expr = json.dumps(s)
            elif op == "const_bytes":
                s, = args
                expr = "([" + ", ".join(map(str, bytes.fromhex(s))) + "] : Octets)"
            elif op == "copy":
                x, = args
                expr = value(x)
            elif op in ("list_new", "list_of"):
                ty, *items = args
                require(op == "list_of" or not items, args)
                expr = "([" + ", ".join(map(value, items)) + f"] : List {lean_type(ty)})"
            elif op == "map_new":
                key, val = args
                expr = f"([] : List {lean_type(tup(key, val))})"
            elif op == "tup":
                expr = "(" + ", ".join(map(value, args)) + ")"
            elif op == "proj":
                slot, arg = args
                target = fn["in"][0] if arg == "$0" else JSON
                require(arg == "$0" or (fn["bind"] == "wire.parse_u32_json" and arg == "%0"), args)
                size = len(target["tuple"])
                require(type(slot) is int and 0 <= slot < size, args)
                expr = value(arg) + ".2" * slot + (".1" if slot + 1 < size else "")
            elif op == "inj":
                tag, ty, payload = args
                require(type(tag) is int and tag in (0, 1), args)
                if ty["sum"][0] == "unit":
                    require(tag == 1 or payload is None, args)
                    v = "some " + value(payload) if tag else "none"
                else:
                    v = ("Sum.inr " if tag else "Sum.inl ") + value(payload)
                expr = f"({v} : {lean_type(ty)})"
            elif op == "call":
                ref, *actual = args
                inputs = " ".join(map(value, actual))
                if witness:
                    require(ref == dependencies[witness] and len(blocks) == 1, (witness, args))
                    name = ident(witness)
                    return "".join(lets) + f"wrong_{name} {inputs} ≠ body_{name} {inputs}"
                dep, = [name for name in ("json.node_u", "vm.alloc_val") if dependencies[name] == ref]
                expr = f"body_{ident(dep)} {inputs}"
            elif op == "sel":
                c, x, y = map(value, args)
                expr = f"(if {c} then {x} else {y})"
            elif op == "shl":
                v, distance = args
                require(type(distance) is int, args)
                expr = f"({value(v)} <<< {distance % 64})"
            elif op == "list_push":
                x, v = map(value, args)
                expr = f"({x} ++ [{v}])"
            elif op in ("ge", "le"):
                x, y = map(value, args)
                expr = f"BitVec.sle {x} {y}" if op == "le" else f"BitVec.sle {y} {x}"
            elif op in ("wadd", "wsub", "and", "eq"):
                x, y = map(value, args)
                symbol = {"wadd": "+", "wsub": "-", "and": "&&", "eq": "=="}[op]
                expr = f"({x} {symbol} {y})"
            else:
                primitive = {"list_get": "read?", "list_set": "write?", "list_len": "position",
                             "bytes_slice": "slice?", "byte_at": "byte?"}[op]
                expr = primitive + " " + " ".join(map(value, args))
            lets.append(f"let v{reg} := {expr}; ")
            env[f"%{reg}"] = f"v{reg}"
        require(not witness, "missing example call")
        tag, subject, *arms = row["t"]
        x = value(subject)
        if tag == "ret":
            require(not arms, row)
            end = x
        elif tag == "br":
            (yes,), (no,) = arms
            end = f"(if {x} then {block(yes, [], env)} else {block(no, [], env)})"
        else:
            require(tag == "match", row)
            ((absent,), (present,)), = arms
            require(row["p"] == [] and blocks[absent]["p"] == ["unit"], row)
            end = (f"(match {x} with | none => {block(absent, ['()'], env)} "
                   f"| some payload => {block(present, ['payload'], env)})")
        return "".join(lets) + end

    text = block(0, [], {f"${i}": f"x{i}" for i in range(len(fn["in"]))})
    require(len(visited) == len(blocks), "unmodeled SSA block")
    return text


def kernel_test(root, nodes, altered, examples):
    script = root / "ResultsTest.lean"
    lines = [PRELUDE]
    wanted = {"wholeWrite"}
    refs = {name: "#" + n["node_id"] for name, n in nodes.items()}
    for name, (args, out, equation) in SPEC.items():
        suffix = ident(name)
        binders = " ".join(f"(x{i} : {lean_type(t)})" for i, t in enumerate(args))
        actual = " ".join(f"x{i}" for i in range(len(args)))
        for prefix, node in (("body", nodes[name]), ("wrong", altered[name])):
            expr = projection(node, refs)
            lines.append(f"def {prefix}_{suffix} {binders} : {lean_type(out)} := {expr}")
        tactic = "rfl"
        if name in READS:
            tactic = f"unfold body_{suffix}; cases read? x0 x1 <;> rfl"
        elif name in WRITES:
            tactic = f"rw [← wholeWrite x0 x1 x2]; unfold body_{suffix}; cases write? x0 x1 x2 <;> rfl"
        elif name == "bin.slice_u":
            tactic = f"unfold body_{suffix}; cases slice? x0 x1 x2 <;> rfl"
        elif name == "wire.parse_u32_json":
            tactic = f"unfold body_{suffix}; rw [result_json_node_u]"
        elif name.startswith("vm.add") or name == "vm.set_arena":
            tactic = "rcases x0 with ⟨_, _, _, _, _, _, _, _, _, _, _⟩; rfl"
        lines.append(f"theorem result_{suffix} {binders} : body_{suffix} {actual} = ({equation}) := by {tactic}")
        witness = projection(examples[name], refs, name)
        # A difference in one field witnesses inequality of the complete
        # values. This avoids synthesizing equality on giant nested products.
        field = {
            "ir.inst_u": "x.1", "ir.block_u": "x.1", "ir.node_u": "x.1", "vm.val_u": "x.1",
            "ir.set_node_u": "x.map Prod.fst", "vm.alloc_val": "x.1", "json.push_node": "x.1",
            "vm.add_contract_depth": "x.2.2.2.1", "vm.add_depth": "x" + ".2" * 10,
            "vm.set_arena": "x.1.length",
        }.get(name, "x.2.map Prod.fst" if name in ALLOC else None)
        proof = f"apply byField (fun x : {lean_type(out)} => {field}); " if field else ""
        lines.append(f"theorem reject_{suffix} : ({witness}) := by {proof}decide +kernel")
        for prefix in ("result", "reject"):
            claim = f"{prefix}_{suffix}"
            wanted.add(claim)
            lines.append(f"#print axioms {claim}")
    script.write_text("\n".join(lines) + "\n")
    proc = subprocess.run(["lean", "+" + VERSION, script.name], cwd=root,
                          env=dict(os.environ, LEAN_PATH=str(root)), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, timeout=90)
    require(proc.returncode == 0 and "sorry" not in proc.stdout, proc.stdout[-2300:])
    claims = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                        proc.stdout, re.M)
    require(len(claims) == len(wanted) and {name for name, _ in claims} == wanted, proc.stdout)
    axioms = {a for _, listed in claims for a in listed.split(", ") if a}
    require(axioms <= {"propext", "Classical.choice", "Quot.sound"}, sorted(axioms))
    return dict(version=VERSION, test_sha256=digest(script), axioms=sorted(axioms),
                result_theorems=len(SPEC), distinct_output_witnesses=len(SPEC),
                scope="inspected_total_SSA_shared_primitive_semantics")
