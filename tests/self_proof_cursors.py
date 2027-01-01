"""Guest strict checks for signed byte cursors and their actual callees.

The original closed compiler subset is checked separately. These tests also
rename the functions, change the read's present arm, and corrupt one necessary
premise at a time. A refusal grants no proof of an alternative parser.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from guarantees import digest, require, scope

DIGIT, INT, WS, STRING = "bin.parse_u32_bytes", "json.parse_int", "json.skip_ws", "json.parse_string"
READ, HEX = "bin.byte_u", "bin.hex_nibble"
CURSORS = {DIGIT, INT, WS, STRING}
SOURCES = "a73e11a97c1df2a503abc8051a2468ba3061b35f7921df59127979a57d6a4141"


def cursor_trials(module):
    names = CURSORS | {READ, HEX, "bin.slice_u", "bin.u8", "json.utf8_encode_bmp"}
    nodes = {n["bind"]: deepcopy(n) for n in module["declarations"] if n.get("bind") in names}
    refs = {module["aliases"][name]: name for name in names}
    require(nodes.keys() == names and len(refs) == len(names), "incomplete byte cursor closure")
    for name, node in nodes.items():
        require(set(node) == {"k", "bind", "in", "out", "body", "eff", "node_id"} and node["k"] == "fn"
                and not node["eff"] and refs["#" + node.pop("node_id")] == name, name)
        node["bind"] = "copy." + name
        for block in node["body"]["b"]:
            for inst in block["i"]:
                if inst[1] == "call":
                    inst[2] = "@copy." + refs[inst[2]]

    # The present value is irrelevant for progress. This equivalent read
    # changes every caller's node id and catches a verifier bound to hashes.
    present = nodes[READ]["body"]["b"][2]
    require(present["t"] == ["ret", "^0"] and not present["i"], "changed byte reader")
    present.update(i=[[1, "wadd", "^0", 0]], t=["ret", "%1"])
    extra, faults = [], []

    def change(fn, name, helper=False):
        node = deepcopy(nodes[fn])
        node["bind"] = name
        (extra if helper else faults).append(node)
        return node["body"]["b"]

    change(READ, "foundSpace", True)[1]["t"][1] = 32
    change(READ, "foundDigit", True)[1]["t"][1] = 48
    change(HEX, "allowsZero", True)[0]["i"][0][-1] = 0
    change(HEX, "zeroTag", True)[6]["i"][0][2:] = [1, {"sum": ["unit", "i64"]}, 0]
    change(WS, "fallbackSpace")[3]["i"][0][2] = "@foundSpace"
    change(DIGIT, "fallbackDigit")[5]["i"][0][2] = "@foundDigit"
    change(WS, "spaceAtStart")[3]["i"][0][-1] = "$1"
    change(WS, "acceptZero")[3]["i"][4][-1] = 0
    change(WS, "changedClamp")[0]["i"][3][-1] = "$1"
    change(WS, "extraLatch")[5]["t"] = ["jmp", [1, "%4", "%5"]]
    change(WS, "exitReentry")[2]["t"] = ["jmp", [3]]
    change(DIGIT, "allowMissing")[5]["i"][1][-1] = 0
    change(DIGIT, "inverted")[5]["t"][2:] = [[7], [6]]
    change(INT, "staleInitial")[2]["i"][-1][-1] = "$1"
    change(STRING, "wrongStart")[3]["i"][0][-1] = 2
    change(STRING, "shortRead")[12]["i"][0][-1] = 0
    change(STRING, "shortStep")[19]["i"][2][-1] = 3
    change(STRING, "shortRank")[19]["i"][3][-1] = "%14"
    change(STRING, "longRead")[27]["i"][1][-1] = 4
    change(STRING, "longStep")[16]["i"][0][-1] = 7
    change(STRING, "longRank")[29]["i"][-1][-1] = "%14"
    change(STRING, "acceptAbsent")[27]["i"][-1][2] = "@allowsZero"
    change(STRING, "acceptedTag")[27]["i"][-1][2] = "@zeroTag"
    change(STRING, "shortMissing")[14]["t"] = ["jmp", [15, 65]]
    change(STRING, "longMissing")[28]["t"] = ["jmp", [29, 0]]
    change(STRING, "rankSlot")[5]["dec"] = "%15"
    # A new predecessor reaches the six-byte latch without executing
    # the last match. Keep the SSA well scoped on the alternative path.
    bypass = change(STRING, "bypassLast")
    bypass[26]["t"] = ["jmp", [30]]
    bypass.append({"i": [], "p": [], "t": ["jmp", [29, 0]]})
    bypass[29]["i"][4][2] = "%81"
    return list(nodes.values()), extra, faults


def check_cursors(cli, guest, root, module, lean=False):
    verifier = cli.parent / "2/verifier.bf"
    inputs = [cli, guest, verifier, Path(__file__)]
    identities = list(map(digest, inputs))

    def run(*args, refuse=False):
        done = subprocess.run([cli, *args, "--json", "--full"], text=True, stdout=subprocess.PIPE,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest)), timeout=90)
        row = json.loads(done.stdout)
        require(done.returncode == int(refuse) and not row.get("omitted"), (args, str(row)[:800]))
        return row

    def trial(name, declarations, refuse=False):
        src, out = (root / (name + ext) for ext in (".bf2.json", ".bf"))
        src.write_text(json.dumps(dict(ir_version=2, name=name, declarations=declarations)))
        row = run("build-total", src, out, refuse=refuse)
        if refuse:
            require(not row["success"] and not row.get("total_proven") and not out.exists()
                    and "proof_scope" not in row, "bad cursor received proof")
            return row["diagnostics"]
        require(row["success"] and row["total_proven"] and row["proof_scope"] == scope(out, guest)
                and not row["diagnostics"] and row["guest"]["cross_checked"], row)
        proofs = {r["alias"]: r for r in row["verification"]}
        require(len(proofs) == len(declarations) and all(
            proofs["copy." + name]["certificate"]["solver"] == "native-total-ssa-composition"
            and proofs["copy." + name]["certificate"]["status"] == "proven"
            and "#" + proofs["copy." + name]["node_id"] != module["aliases"][name]
            for name in CURSORS), "missing cursor proof")
        return row["proof_scope"]

    nodes, extra, faults = cursor_trials(module)
    positive = trial("cursors", nodes)
    dependencies = [n for n in nodes if n["bind"] not in {"copy." + name for name in CURSORS}]
    errors = trial("broken", dependencies + extra + faults, True)
    refuted = {"extraLatch", "fallbackDigit", "allowMissing", "fallbackSpace", "acceptZero", "inverted"}
    require(len(errors) == len(faults) and {e["alias"] for e in errors} == {n["bind"] for n in faults}
            and all("overruled_proof" not in e["details"] for e in errors), errors)
    for e in errors:
        details = e["details"]
        if e["alias"] in refuted:
            require(e["code"] == "E_COUNTEREXAMPLE" and details["verification"] == "refuted"
                    and details["underlying_code"] in {"E_DEC_NEGATIVE", "E_DEC_NOT_DECREASING"}, e)
        else:
            require(e["code"] == "E_TOTAL_UNPROVEN" and details["obligation"] == "loop", e)
    src, raw, out = (root / ("cursor-sources" + ext) for ext in (".bfc", ".bf", ".strict.bf"))
    src.write_text('!bf2 cursors\n!use "verifier.bf" (@cursor_sources)\n')
    build = run("assemble", src, raw, "--link", verifier)
    checked = run("inspect", raw)
    helper, = [f for f in checked["declarations"] if f.get("bind") == "cursor_sources"]
    require(build["success"] and build["guest"]["cross_checked"] and build["guest"]["sha256"] == digest(raw)
            and build["guest"]["compiler_sha256"] == identities[1] and not checked["partial"]
            and helper["node_id"] == SOURCES and "post" in helper and "pre" not in helper
            and not helper["eff"], "review cursor helper guarantee")
    result = run("build-total", src, out, "--link", verifier)
    report, = [r for r in result["verification"] if r.get("alias") == "cursor_sources"]
    require(result["success"] and result["total_proven"] and not result["diagnostics"]
            and result["proof_scope"] == scope(out, guest) and result["guest"] == build["guest"]
            and result["program_id"] == checked["program_id"] and report["node_id"] == SOURCES
            and report["certificate"] == dict(status="proven", tier=1, solver="native-return-paths"),
            "lost cursor helper result")
    kernel = cursor_kernel(root, checked, helper) if lean else None
    require(identities == list(map(digest, inputs)), "changed cursor proof inputs")
    return dict(scope=positive, refusals=sorted(e["alias"] for e in errors),
                proved_helper=dict(cursor_sources=SOURCES), helper_scope=result["proof_scope"], kernel=kernel)


def cursor_expression(node, region):
    """Project the acyclic helper. Only the edge list of the term is read."""
    blocks = node[region]["b"]
    seen = set()

    def at(j, regs, args=()):
        seen.add(j)
        block = blocks[j]
        require(len(block["p"]) == len(args), j)
        env = {**regs, **{f"^{i}": v for i, v in enumerate(args)}}

        def val(v):
            return f"({v} : Int)" if type(v) is int else env[v]

        for reg, op, *xs in block["i"]:
            if op == "proj":
                # Blk.5 is its term, Term.2 the edges, Edge.0 its target.
                slot, arg = xs
                term = {5: "es", 2: "es", 0: f"({val(arg)}).1"}[slot]
            elif op == "call":
                term = "(scan es 0 [])"
            elif op == "copy":
                term = val(xs[0])
            elif op == "list_of":
                term = "([] : List (Int × Int))"
            elif op == "list_len":
                term = f"(Int.ofNat {val(xs[0])}.length)"
            elif op == "list_get":
                term = f"({val(xs[0])}[{xs[1]}]?)"
            else:
                u, v = map(val, xs)
                term = {"gt": f"({u} > {v})", "tup": f"({u}, {v})", "list_push": f"({u} ++ [{v}])",
                        "eq": f"({u} = {v})", "or": f"({u} ∨ {v})"}[op]
            env[f"%{reg}"] = term

        tag, subject, *dest = block["t"]
        if tag == "jmp":
            return at(subject[0], env, tuple(map(val, subject[1:])))
        x = val(subject)
        if tag == "ret":
            return x
        if tag == "br":
            (yes,), (no,) = dest
            return f"(if {x} then {at(yes, env)} else {at(no, env)})"
        require(tag == "match", tag)
        ((absent,), (present,)), = dest
        return (f"(match {x} with | none => {at(absent, env, ('()',))} "
                f"| some v{j} => {at(present, env, (f'v{j}',))})")

    result = at(0, {"$0": "acc", "$1": "src", "$2": "es", "$3": "dst", "$ret": "ret"})
    require(len(seen) == len(blocks), "unprojected cursor helper block")
    return result


SCAN = """
set_option autoImplicit false
abbrev Edge := Int × List (Int × Int)

-- edge_targets_loop, from index zero. Nonnegative indices are naturals.
def scan (es : List Edge) (i : Nat) (acc : List Int) : List Int :=
  if es.length ≤ i then acc
  else scan es (i + 1) (acc ++ [(es[i]?.getD (0, [])).1])
termination_by es.length - i

theorem scanExact (es : List Edge) (i : Nat) (acc : List Int) :
    scan es i acc = acc ++ (es.drop i).map Prod.fst := by
  rw [scan]
  split
  · next h => simp [List.drop_eq_nil_of_le h]
  · next h =>
    have lt : i < es.length := by omega
    rw [scanExact es (i+1), List.drop_eq_getElem_cons lt, List.getElem?_eq_getElem lt]
    rw [List.map_cons, List.append_assoc]
    rfl
termination_by es.length - i

theorem scanStep (i len : Nat) (lt : i < len) (bounded : len ≤ 9223372036854775807) :
    i + 1 ≤ 9223372036854775807 ∧ len - (i + 1) < len - i := by omega
"""

CLAIMS = """
theorem cursorExact (es : List Edge) (src dst : Int) (acc ret : List Int) :
    result es src dst acc ret ↔ ret = sources es src dst acc := by
  unfold result sources
  rw [scanExact]
  match es with
  | [] => simp <;> split <;> simp_all
  | [_] => simp <;> split <;> simp_all
  | [_, _] => simp <;> split <;> simp_all
  | _ :: _ :: _ :: _ => simp <;> split <;> simp_all <;> omega

theorem cursorAdmits (es : List Edge) (src dst : Int) (acc : List Int)
    (valid : 0 ≤ dst) (small : es.length ≤ 2) :
    sources es src dst acc = if dst ∈ es.map Prod.fst then acc ++ [src] else acc := by
  unfold sources
  have h : (-1 : Int) ≠ dst := by omega
  match es with
  | [] => simp [h]
  | [_] => simp [h, eq_comm]
  | [_, _] => simp [eq_comm]
  | _ :: _ :: _ :: _ => simp at small

theorem rejectSecond :
    lost [(2, []), (3, [])] 1 3 [] ≠ sources [(2, []), (3, [])] 1 3 [] := by decide +kernel
theorem rejectThird :
    ignored [(2, []), (2, []), (3, [])] 1 3 [] ≠ sources [(2, []), (2, []), (3, [])] 1 3 [] :=
  by decide +kernel
"""


def cursor_kernel(root, module, helper):
    """Pin both calls in the inspected postcondition before using scan."""
    import hashlib
    import re
    from self_proof_lean import VERSION

    deps = {"#" + n["node_id"]: n for n in module["declarations"]}
    targets = deps[helper["post"]["b"][0]["i"][1][2]]
    scan = deps[targets["body"]["b"][0]["i"][2][2]]
    expected = ("546c49e10b9a2e8aae2e99fa71cd37892fef9ae7858bb70f1f19c6457476325e",
                "2cadbc6b2c6bace0c358ef253fce4e344e646764590e8ab4ceb846c881a5ed72",
                "f0218201ce0c40a2dfc71f71d6176d8ddec9a685336fa9db8468f43f5e38f8d7")
    for node, pin in zip((helper, targets, scan), expected):
        raw = json.dumps(node, sort_keys=True, separators=(",", ":")).encode()
        require(hashlib.sha256(raw).hexdigest() == pin, "changed cursor helper projection")

    lost, ignored = deepcopy(helper), deepcopy(helper)
    lost["body"]["b"][4]["i"][-1][-1] = 0
    ignored["body"]["b"][0]["i"][-1][-1] = 3
    script = root / "CursorSources.lean"
    args = "(es : List Edge) (src dst : Int) (acc : List Int)"
    lines = [SCAN]
    for name, node in (("sources", helper), ("lost", lost), ("ignored", ignored)):
        lines.append(f'def {name} {args} : List Int := {cursor_expression(node, "body")}')
    lines.append(f'def result {args} (ret : List Int) : Prop := {cursor_expression(helper, "post")}')
    names = {"scanExact", "scanStep", "cursorExact", "cursorAdmits", "rejectSecond", "rejectThird"}
    lines += [CLAIMS] + [f"#print axioms {name}" for name in sorted(names)]
    script.write_text("\n".join(lines) + "\n")
    proc = subprocess.run(["lean", "+" + VERSION, script.name], cwd=root,
                          env=dict(os.environ, LEAN_PATH=str(root)), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, timeout=60)
    require(proc.returncode == 0 and "sorry" not in proc.stdout, proc.stdout[:1700])
    rows = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                      proc.stdout, re.M)
    require(len(rows) == len(names) and {n for n, _ in rows} == names, proc.stdout)
    axioms = {a for _, used in rows for a in used.split(", ") if a}
    require(axioms <= {"propext", "Quot.sound", "Classical.choice"}, sorted(axioms))
    return dict(version=VERSION, program_id=module["program_id"], node_id=helper["node_id"],
                claims=sorted(names), axioms=sorted(axioms), test_sha256=digest(script),
                scope="inspected_cursor_source_step_under_shared_list_and_projection_semantics")
