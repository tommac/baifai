"""Exact decoder and compiler-entry composition on supplied callee results.

Only the entries with fresh independent strict certificates earn coverage.
The other two equations are conditional on each requested call returning.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from guarantees import digest, require
from self_proof_dispatch import PRELUDE, TYPES, projection, replay, shape
from self_proof_results import ident

PINS = {
    "selfhost.check_bf": "b4576ca5b386de4301f87667f94f478b30bfe2203a26665df111445ff825aceb",
    "selfhost.roundtrip_bf": "19affe4c508177649c39bb6110c0d799bd36914ce36dd67d33862c278bec8f25",
    "selfhost.compile_wire_to_bf": "27e6d5ff754be6686ca39f541f0079bc27457e229c2c2f367a8a62d6bf5540bf",
    "selfhost.run_bf_tests": "abb9e774f218a7b13d7a715c929698ddb30cc2a93d3dbc57a113d6b192dd5ae6",
    "bf.decode_inst": "666f44258326efbeae5998a63ef95370c5cb884f1e41618b1fc5b0e0b96aae4a",
}
GUARDED = {
    "selfhost.check_bf": "c6da8dd0834b9bdf485e80ff720f400939479b85e9bae93d99f4b61ceaf64c9f",
    "selfhost.roundtrip_bf": "152d595b65d9a30f64ecec33027112cf5127ffc1e405372fee78d99621150065",
    "selfhost.compile_wire_to_bf": "bd52f52f8df2361a8d7b8f3adc13a0fbd3a40ecf96e09ec718198969429eeb06",
    "selfhost.run_bf_tests": "eafec9f7d1daa963bb2d6f118b55a1c3f6bd6aeb9e44200e16e97b1ce35fe17b",
    "bf.decode_inst": PINS["bf.decode_inst"],
}
CONDITIONAL = {"selfhost.compile_wire_to_bf", "selfhost.run_bf_tests"}
COVERED = set(PINS) - CONDITIONAL

# Each bind propagates the exact first error, without evaluating the next reader.
BIND = """
macro "bindAnswer" r:term:max k:term : term =>
  `(match ($r) with | .inl e => .inl e | .inr a => ($k) a)
"""
SPEC = {
    "selfhost.check_bf": "bindAnswer (bf_decode_module x0) check_check_module",
    "selfhost.roundtrip_bf": "bindAnswer (bf_decode_module x0) (fun m => .inr (bf_encode_module m))",
    "selfhost.compile_wire_to_bf": (
        "bindAnswer (wire_parse_document x0) fun doc => bindAnswer (hash_integrate_wire_doc doc) fun m => "
        "bindAnswer (check_check_module m) fun _ => .inr (bf_encode_module m)"),
    "selfhost.run_bf_tests": (
        "bindAnswer (bf_decode_module x0) fun m => bindAnswer (check_check_module m) fun _ => "
        ".inr (vm_run_tests m x1 x2)"),
    "bf.decode_inst": """
  let integer := bin_read_uleb128 x0
  let byte := bin_read_u8 x0
  let typeRef := bf_read_type_ref x2 x0
  let args := bf_decode_operands x0
  let fixedArgs := bf_decode_n_operands x0
  bindAnswer (integer x1) fun reg => bindAnswer (byte reg.2) fun opcode =>
  let op := opcode.1
  let atPos := opcode.2
  let arity := ir_map_i64_i64_get x5 op
  let result := fun (slot a b : W) (text : String) (data : Octets) (kind : W) (target : Octets)
      (operands : List (W × W)) (pos : W) =>
    Sum.inr (α := String) ((reg.1,op,slot,a,b,text,data,kind,"",target,operands),pos)
  let regular := fun (slot a b : W) (parsed : List (W × W) × W) =>
    result slot a b "" [] 0 [] parsed.1 parsed.2
  if (0 : W).sle arity then bindAnswer (fixedArgs atPos arity) (regular 0 0 0)
  else if op == 1 then (bindAnswer (integer atPos) fun index =>
    match readAt x3 index.1 with
    | none => .inl "E_MODULE_DECODE: out-of-bounds StrIdx"
    | some s => result 0 0 0 s [] 0 [] [] index.2)
  else if op == 2 then (bindAnswer (integer atPos) fun index =>
    match readAt x4 index.1 with
    | none => .inl "E_MODULE_DECODE: out-of-bounds BlobIdx"
    | some data => result 0 0 0 "" data 0 [] [] index.2)
  else if op == 48 then bindAnswer (args atPos) (regular 0 0 0)
  else if op == 49 then (bindAnswer (integer atPos) fun slot =>
    bindAnswer (fixedArgs slot.2 1) (regular slot.1 0 0))
  else if op == 50 then (bindAnswer (integer atPos) fun slot =>
    bindAnswer (typeRef slot.2) fun ty =>
    bindAnswer (fixedArgs ty.2 1) (regular slot.1 ty.1 0))
  else if op == 80 then (bindAnswer (typeRef atPos) fun ty => regular 0 ty.1 0 ([],ty.2))
  else if op == 81 then (bindAnswer (typeRef atPos) fun ty =>
    bindAnswer (args ty.2) (regular 0 ty.1 0))
  else if op == 86 then (bindAnswer (typeRef atPos) fun key => bindAnswer (typeRef key.2) fun value =>
    regular 0 key.1 value.1 ([],value.2))
  else if op == 96 then (bindAnswer (byte atPos) fun tag =>
    let call := fun (index : W) (target : Octets) (pos : W) => bindAnswer (args pos) fun r =>
      result index 0 0 "" [] tag.1 target r.1 r.2
    if tag.1 == 0 then bindAnswer (bin_read_slice x0 tag.2 32) (fun id => call 0 id.1 id.2)
    else if tag.1 == 1 then call 0 [] tag.2
    else if tag.1 == 2 then bindAnswer (integer tag.2) (fun i => call i.1 [] i.2)
    else .inl "E_MODULE_DECODE: bad call target tag")
  else if op == 127 then (bindAnswer (integer atPos) fun slot => bindAnswer (typeRef slot.2) fun ty =>
    bindAnswer (args ty.2) (regular slot.1 ty.1 0))
  else .inl "E_MODULE_DECODE: unknown instruction opcode"
""",
}

WIRE = (b'{"declarations":[{"bind":"example","body":{"b":[{"i":[],"p":[],"t":["ret","$0"]}]},'
        b'"eff":[],"in":["i64"],"k":"fn","out":"i64"}],"ir_version":2,"name":"reader"}\n')
BINARY = ("42414946414900020000000070000000be1bab6fe5af5970559db9c7a1e904f8"
          "b5b51916314dab22f516204860b984c902000000067265616465720102010765"
          "78616d706c650001f2843256ea735e88e1ebdff812b4652380074f87e28e08e4"
          "d5c566b413590057120000000001000000000000000101000000000400000100"
          "f2843256ea735e88e1ebdff812b4652380074f87e28e08e4d5c566b413590057")
PROGRAM = "bfded5775cf108f4e8b419e99b93c56c01b9979c2673aa54103adfe03a8c7a7f"
CASES = {
    "selfhost.check_bf": (f'b"{BINARY}"', f'(ok (+ S S) "{PROGRAM}")'),
    "selfhost.roundtrip_bf": (f'b"{BINARY}"', f'(ok (+ S Bytes) b"{BINARY}")'),
    "selfhost.compile_wire_to_bf": (f'b"{WIRE.hex()}"', f'(ok (+ S Bytes) b"{BINARY}")'),
    "selfhost.run_bf_tests": (f'b"{BINARY}" false 100', '(ok (+ S [(* S B I I S)]) (list_new (* S B I I S)))'),
    "bf.decode_inst": ('b"070100" 0 (list_new I) (list S "text") (list_new Bytes) (map_new I I)',
                       '(ok (+ S (* Inst I)) (tup (tup 7 1 0 0 0 "text" b"" 0 "" b"" (list_new Pair)) 3))'),
}


def kernel_test(root, nodes):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    lines = [PRELUDE, BIND]
    claims = set()
    for name, equation in SPEC.items():
        fn = nodes[name]
        body, callees = projection(fn, refs)
        k = ident(name)
        args = [(ident(f["bind"]), " → ".join(map(shape, [*f["in"], f["out"]]))) for f in callees]
        args += [(f"x{i}", shape(t)) for i, t in enumerate(fn["in"])]
        params = " ".join(f"({n} : {t})" for n, t in args)
        values = " ".join(n for n, _ in args)
        lines.append(f"def observed_{k} {params} : {shape(fn['out'])} :=\n  {body}")
        lines.append(f"def required_{k} {params} : {shape(fn['out'])} :=\n  {equation}")
        lines.append(f"theorem result_{k} {params} : observed_{k} {values} = required_{k} {values} := by rfl")
        claims.add("result_" + k)
    lines.extend("#print axioms " + n for n in sorted(claims))
    return replay(root, "Pipeline", lines, claims, "inspected_entry_and_decoder_composition_assuming_returning_callees")


def broken_result(fn):
    bad = deepcopy(fn)
    if bad["bind"] == "bf.decode_inst":
        ins, = [i for b in bad["body"]["b"] for i in b["i"] if i[0] == 34]
        ins[2] = 8
    else:
        blocks = bad["body"]["b"]
        end = blocks[-1]
        n = 1 + max(i[0] for b in blocks for i in b["i"])
        end["i"].extend([[n, "const_str", "wrong result"], [n + 1, "inj", 0, bad["out"], f"%{n}"]])
        end["t"] = ["ret", f"%{n+1}"]
    bad["bind"] = "wrong." + bad["bind"]
    return bad


def check_pipeline(cli, guest, root, module, lean, closure, *, successor=None):
    def run(*args, fail=False):
        proc = subprocess.run([cli, *args, "--json", "--full"], text=True, stdout=subprocess.PIPE,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest)), timeout=120)
        data = json.loads(proc.stdout)
        require(proc.returncode == int(fail) and not data.get("omitted"),
                (args, proc.returncode, str(data.get("diagnostics") or
                 [t for t in data.get("tests", []) if t["status"] != "passed"])[:800]))
        return data

    def execute(path, program, bad):
        report = run("run", path, "--no-cache", fail=bad)
        tests = report["tests"]
        require(report["success"] is not bad and report["program_id"] == program
                and len(tests) == len(CASES) and {t["name"] for t in tests} == {"answer." + n for n in CASES},
                "missing entry examples")
        for row in tests:
            require((row["status"] == "failed" and row["diagnostic"]["code"] == "E_TEST_ASSERT")
                    if bad else row["status"] == "passed", row)

    linked_image = guest
    pins, earned, conditional = PINS, COVERED, CONDITIONAL
    if successor is not None:
        linked_image = successor
        pins, earned, conditional = GUARDED, set(GUARDED), set()
        module = run("inspect", linked_image)
        require(module["program_id"] == closure["program_id"] and not module["partial"]
                and digest(linked_image) == closure["candidate_sha256"]
                and all(closure["proved_functions"].get(k) == v for k, v in pins.items()),
                "entry points do not belong to the strictly proven candidate")
    inputs = [cli, guest, linked_image, Path(__file__)]
    hashes = list(map(digest, inputs))
    require(earned == set(closure["proved_functions"]) & pins.keys(), "review compiler entry safety")
    require(CASES.keys() == SPEC.keys() == pins.keys(), "lost pipeline check")
    nodes = {n["bind"]: n for n in module["declarations"] if n["k"] == "fn"}
    wire, binary = root / "identity.bf2.json", root / "identity.bf"
    wire.write_bytes(WIRE)
    built = run("self-build", wire, binary, "--compiler", guest, "--cross-check")
    require(built["success"] and built["cross_checked"] and built["compiler_sha256"] == digest(guest)
            and built["wire_sha256"] == digest(wire) and built["sha256"] == digest(binary)
            and built["program_id"] == PROGRAM and binary.read_bytes().hex() == BINARY, "wrong identity module")

    # The v3 test image deliberately imports two functions with open callees.
    # Strict evidence is obtained independently in the closed subset check.
    src, image = root / "entries.bfc", root / "entries.bf"
    imports = " ".join("@" + name for name in pins)
    examples = [f"test answer.{name}: (assert (== (@{name} {args}) {want}))"
                for name, (args, want) in CASES.items()]
    src.write_text(f'!bf2 entries\n!use "{linked_image.name}" ({imports})\n' + TYPES + "\n".join(examples) + "\n")
    compiled = run("assemble", src, image, "--link", linked_image)
    view = run("inspect", image)
    require(compiled["success"] and not compiled["diagnostics"] and compiled["guest"]["cross_checked"]
            and compiled["guest"]["compiler_sha256"] == digest(guest) and compiled["guest"]["sha256"] == digest(image)
            and compiled["program_id"] == view["program_id"] == compiled["guest"]["program_id"]
            and not view["partial"], "wrong pipeline example bytes")
    for name, node_id in pins.items():
        original = nodes[name]
        linked, = [f for f in view["declarations"] if f.get("bind") == name]
        require(original["node_id"] == node_id and not original["eff"]
                and set(original) == {"k", "bind", "eff", "in", "out", "body", "node_id"}
                and module["aliases"][name] == "#" + node_id == view["aliases"][name]
                and json.dumps(original, sort_keys=True) == json.dumps(linked, sort_keys=True), name)
    execute(image, view["program_id"], False)

    source = run("inspect", image, "--source")
    defs = []
    for f in source["declarations"]:
        if f.get("bind") in pins:
            defs.append(broken_result(f))
        elif f["k"] == "test":
            name = f["bind"].removeprefix("answer.")
            ins, = [i for b in f["body"]["b"] for i in b["i"] if i[1] == "call"]
            require(ins[2] == "@" + name, f)
            ins[2] = "@wrong." + name
    source["declarations"].extend(defs)
    wrong, path = root / "wrong-entries.bf2.json", root / "wrong-entries.bf"
    wrong.write_text(json.dumps(source))
    changed = run("self-build", wrong, path, "--compiler", guest, "--cross-check")
    wrong_view = run("inspect", path)
    require(changed["success"] and changed["cross_checked"] and changed["compiler_sha256"] == digest(guest)
            and changed["wire_sha256"] == digest(wrong) and changed["sha256"] == digest(path)
            and not wrong_view["partial"] and changed["program_id"] == wrong_view["program_id"], "bad pipeline mutant")
    for name, node_id in pins.items():
        bad, = [n for n in wrong_view["declarations"] if n.get("bind") == "wrong." + name]
        expected = dict(broken_result(nodes[name]), node_id=bad["node_id"])
        require(bad["node_id"] != node_id and json.dumps(expected, sort_keys=True) == json.dumps(bad, sort_keys=True),
                ("substituted wrong pipeline mutation", name))
    execute(path, changed["program_id"], True)
    kernel = kernel_test(root, nodes) if lean else None
    require(hashes == list(map(digest, inputs)), "changed pipeline inputs")
    return dict(covered=sorted(earned), conditional=sorted(conditional), node_ids=pins, kernel=kernel,
                fixture_sha256=digest(src), wire_sha256=digest(wire), identity_sha256=digest(binary),
                examples=len(examples), rejected_mutants=len(defs), harness_sha256=hashes[-1],
                strict_source="guarded" if successor else "verified_compiler_closure",
                open_callees_proven=not conditional)
