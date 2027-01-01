"""Prove strict safety of the exact compiler successor without making it a trust root.

Only six declarations change from the type-arena proposal. Check the full
delta, including signatures, semantics of the rank checks, actual call operands,
ordinary returns and loop argument transfers. No summary from a prior image
counts as a new verdict.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from guarantees import digest, require, scope
from self_proof_lean import VERSION
import self_proof_signed as decimal
from self_proof_successor import edition as arena, PARSER, BASE

PATCH = BASE.parent / "successors/guarded.bf2.json"
SOURCE = "dc177a303c13317dcf7b2777a3f433aacd659b621e124fdc1e92e9bd9e5bafb5"
IMAGE = "2c6891f4e08dde0219fa41fe6382aae36cfc63efde109b87a1724236e451b53d"
PROGRAM = "09a7e0171f8f41f0d7300ca2ff0a939b6a7c1c4d96eed39cba23231abbcbbaf2"
NAMES = {"vm.val_cmp", "json.parse_value", "vm.eval_region", "vm.invoke_fn", "bin.read_u16_le"}


def normalized(fn):
    """Compare the entire delta modulo a bijection on SSA destinations only."""
    blocks = fn["body"]["b"]
    ids = [i[0] for b in blocks for i in b["i"]]
    require(len(set(ids)) == len(ids), "duplicate SSA destination")
    mapping = {"%" + str(reg): "%" + str(k) for k, reg in enumerate(ids)}

    def refs(x):
        if isinstance(x, list):
            return [refs(y) for y in x]
        return mapping.get(x, x) if isinstance(x, str) else x

    for b in blocks:
        for inst in b["i"]:
            inst[0] = int(mapping["%" + str(inst[0])][1:])
            if inst[1] != "const_str":
                inst[2:] = refs(inst[2:])
        b["t"] = refs(b["t"])
        for field in ("dec", "inv"):
            if field in b:
                b[field] = refs(b[field])
    return fn


def edition():
    base, patch = json.loads(arena()), json.loads(PATCH.read_bytes())
    require(patch["type_pool"] == base["type_pool"] and patch["ir_version"] == 2
            and not patch["aliases"] and len(patch["declarations"]) == len(NAMES)
            and {n["bind"] for n in patch["declarations"]} == NAMES, "changed progress declarations")
    rows = base["declarations"]
    for new in patch["declarations"]:
        i, = [i for i, fn in enumerate(rows) if fn["bind"] == new["bind"]]
        expected = deepcopy(rows[i])
        rerank(expected)
        normalized(expected)
        require(json.dumps(expected, sort_keys=True) == json.dumps(new, sort_keys=True),
                ("unexpected compiler delta", new["bind"]))
        rows[i] = new
    signed = json.loads(decimal.SLICE.read_bytes())
    byte, parser = signed["declarations"]
    require(digest(decimal.SLICE) == decimal.SOURCE and signed["type_pool"] == base["type_pool"]
            and byte in rows and parser["bind"] == decimal.NAME, "different signed parser requirements")
    index, = [i for i, fn in enumerate(rows) if fn["bind"] == decimal.NAME]
    rows[index] = parser
    return json.dumps(base, sort_keys=True, separators=(",", ":")) + "\n"


def rerank(fn):
    name=fn["bind"]
    bs=fn["body"]["b"]
    if name=="bin.read_u16_le":
        # Test the remaining capacity before accepting any wrapping successor.
        bs[0]["i"][3:4]=[[14,"wsub","%0",2],[3,"gt","$1","%14"]]
        return
    pair=name=="vm.val_cmp"
    parser=name=="json.parse_value"
    if pair:
        fn["dec"]["b"][0]={"p":[],"i":[[0,"lt","$1","$2"],[1,"sel","%0","$2","$1"],[2,"lt","%1",0],[3,"sel","%2",0,"%1"]],"t":["ret","%3"]}
    counter=max(i[0] for b in bs for i in b["i"])
    def emit(block,op,*args):
        nonlocal counter
        counter+=1
        block["i"].append([counter,op,*args])
        return "%"+str(counter)
    def rank(block,args):
        a=args[0]
        if pair:
            a=emit(block,"sel",emit(block,"lt",args[1],args[2]),args[2],args[1])
        if parser:
            a=emit(block,"wsub",emit(block,"bytes_len",a),args[1])
        return emit(block,"sel",emit(block,"lt",a,0),0,a)
    fail=len(bs)
    if pair:
        bs.append(dict(p=[],i=[],t=["ret",0]))
    else:
        error=dict(p=[],i=[])
        message=emit(error,"const_str","E_WIRE: invalid JSON cursor progress" if parser else "E_RESOURCE: step fuel exhausted")
        error["t"]=["ret",emit(error,"inj",0,fn["out"],message)]
        bs.append(error)
    for b in bs[:fail]:
        for k,i in enumerate(b["i"]):
            if i[1]=="call_self" or (i[1]=="call" and i[2] in ("@vm.invoke_fn","@vm.eval_region")):
                then=dict(p=[],i=b["i"][k:],t=b["t"])
                b["i"]=b["i"][:k]
                if "^0" in i:
                    i[i.index("^0")]=emit(b,"copy","^0")
                assert "^" not in str(then)
                child=rank(b,i[2 if i[1]=="call_self" else 3:])
                parent=rank(b,["$0","$1","$2"])
                b["t"]=["br",emit(b,"lt",child,parent),[len(bs)],[fail]]
                bs.append(then)
                break
    for header,sources in {"json.parse_value":{13:[20],28:[41]},"vm.eval_region":{4:[216,218,223]}}.get(name,{}).items():
        h=bs[header]
        latch=dict(p=h['p'],i=[])
        for j in sources:
            t=bs[j]["t"]
            assert t[0]=='jmp' and t[1][0]==header
            t[1][0]=len(bs)
        next_rank=emit(latch,"copy","^"+str(len(h["p"])-1))
        valid=emit(latch,"and",emit(latch,"ge",next_rank,0),emit(latch,"lt",next_rank,h['dec']))
        latch["t"]=["br",valid,[header]+["^"+str(j) for j in range(len(h["p"])-1)]+[next_rank],[fail]]
        bs.append(latch)


def rank_controls(run, root, guest):
    """Use unrelated names and bodies. One wrong edge must invalidate each descent."""
    ref = {f["bind"]: f for f in json.loads(PATCH.read_bytes())["declarations"]}
    def fn(name, inputs, blocks, dec=None):
        entry = dict(bind=name, k="fn", eff=[], out="i64", body=dict(b=blocks))
        entry["in"] = inputs
        if dec:
            entry["dec"] = deepcopy(ref[dec]["dec"])
        return entry

    loop = fn("drain", ["i64"], [
        dict(p=[], i=[], t=["jmp", [1, "$0"]]),
        dict(p=["i64"], loop=True, dec="%0", i=[[0, "copy", "^0"], [1, "wsub", "%0", 1]], t=["jmp", [2, "%1"]]),
        dict(p=["i64"], i=[[2, "copy", "^0"], [3, "ge", "%2", 0], [4, "lt", "%2", "%0"],
                           [5, "and", "%3", "%4"]], t=["br", "%5", [1, "%2"], [3]]),
        dict(p=[], i=[], t=["ret", 0])])

    def mutual(name, other):
        return fn(name, ["i64"], [
            dict(p=[], i=[[0, "wsub", "$0", 1], [1, "lt", "%0", 0], [2, "sel", "%1", 0, "%0"],
                          [3, "lt", "$0", 0], [4, "sel", "%3", 0, "$0"], [5, "lt", "%2", "%4"]],
                 t=["br", "%5", [1], [2]]),
            dict(p=[], i=[[6, "call", "@" + other, "%0"]], t=["ret", "%6"]),
            dict(p=[], i=[], t=["ret", 0])], "vm.invoke_fn")

    pair = [mutual("left", "right"), mutual("right", "left")]
    cursor = fn("skip", ["bytes", "i64"], [
        dict(p=[], i=[[0, "wadd", "$1", 1], [1, "bytes_len", "$0"], [2, "wsub", "%1", "%0"],
                      [3, "lt", "%2", 0], [4, "sel", "%3", 0, "%2"], [5, "wsub", "%1", "$1"],
                      [6, "lt", "%5", 0], [7, "sel", "%6", 0, "%5"], [8, "lt", "%4", "%7"]],
             t=["br", "%8", [1], [2]]),
        dict(p=[], i=[[9, "call_self", "$0", "%0"]], t=["ret", "%9"]),
        dict(p=[], i=[], t=["ret", 0])], "json.parse_value")
    maximum = fn("lower", ["i64"] * 3, [
        dict(p=[], i=[[0, "wsub", "$1", 1], [1, "wsub", "$2", 1], [2, "lt", "%0", "%1"],
                      [3, "sel", "%2", "%1", "%0"], [4, "lt", "%3", 0], [5, "sel", "%4", 0, "%3"],
                      [6, "lt", "$1", "$2"], [7, "sel", "%6", "$2", "$1"], [8, "lt", "%7", 0],
                      [9, "sel", "%8", 0, "%7"], [10, "lt", "%5", "%9"]], t=["br", "%10", [1], [2]]),
        dict(p=[], i=[[11, "call_self", "$0", "%0", "%1"]], t=["ret", "%11"]),
        dict(p=[], i=[], t=["ret", 0])], "vm.val_cmp")

    controls = {}
    def trial(label, nodes, bad=None):
        wire, image = (root / (label + ext) for ext in (".json", ".bf"))
        wire.write_text(json.dumps(dict(ir_version=2, name="progress", declarations=nodes)))
        r = run("build-total", wire, image, refuse=bad is not None)
        if not bad:
            require(r["success"] and r["total_proven"] and r["proof_scope"] == scope(image, guest)
                    and r["guest"]["cross_checked"] and len(r["verification"]) == len(nodes)
                    and {v["alias"] for v in r["verification"]} == {n["bind"] for n in nodes}
                    and all(v["certificate"]["status"] == "proven" and
                            v["certificate"]["solver"] == "native-total-ssa-composition"
                            for v in r["verification"]), str(r)[:600])
            return
        errors = r["diagnostics"]
        require(not r["success"] and not r.get("total_proven") and not image.exists() and "proof_scope" not in r
                and errors and all(e.get("alias") in bad and e["code"] in {"E_TOTAL_UNPROVEN", "E_COUNTEREXAMPLE"}
                                   and "overruled_proof" not in e["details"] for e in errors),
                (label, str(errors)[:600]))
        controls[label] = {e["alias"]: e["code"] for e in errors}

    trial("good", [loop, *pair, cursor, maximum])
    for label, n, block, field, slot, index, value in [
            ("wrongTransfer", loop, 2, "t", 2, 1, "%0"),
            ("wrongLowerBound", loop, 2, "i", 1, -1, -1),
            ("weakDecrease", loop, 2, "i", 2, 1, "le"),
            ("wrongCursor", cursor, 1, "i", 0, -1, "$1"),
            ("wrongMaximum", maximum, 1, "i", 0, -1, "$2")]:
        m = deepcopy(n)
        m["body"]["b"][block][field][slot][index] = value
        trial(label, [m], {n["bind"]})
    for k in range(2):
        m = deepcopy(pair)
        m[k]["body"]["b"][1]["i"][0][-1] = "$0"
        trial("wrongFuel" + str(k), m, {"left", "right"})
    return controls


def check_guarded(cli, guest, folder, original, lean):
    root = folder / "guarded"
    root.mkdir()
    def run(*args, refuse=False):
        p = subprocess.run([cli, *args, "--json", "--full"], env=dict(os.environ, BAIFAI_COMPILER=str(guest)),
                           timeout=300, text=True, stdout=subprocess.PIPE)
        d = json.loads(p.stdout)
        require(p.returncode == int(refuse) and not d.get("omitted") and (refuse or not d.get("diagnostics")),
                (args, p.stdout[:700]))
        return d

    inputs = [cli, guest, BASE, PARSER, PATCH, decimal.SLICE, Path(__file__)]
    hashes = list(map(digest, inputs))
    src, raw, again, out = [root / n for n in ("progress.json", "progress.bf", "again.bf", "certified.bf")]
    src.write_text(edition())
    require(digest(src) == SOURCE, "unknown guarded proposal")
    for seed, target in ((guest, raw), (raw, again)):
        built = run("self-build", src, target, "--compiler", seed, "--cross-check")
        require(built["success"] and built["cross_checked"] and built["compiler_sha256"] == digest(seed)
                and not built["partial"] and built["wire_sha256"] == SOURCE and built["program_id"] == PROGRAM
                and built["sha256"] == digest(target) == IMAGE, "guarded rebuild changed")
    view = run("inspect", raw)
    require(view["aliases"][decimal.NAME] == "#" + decimal.NEW, "missing decimal repair")
    proof = run("build-total", src, out)
    checked = run("inspect", out)
    require(proof["total_proven"] and proof["success"] and proof["proof_scope"] == scope(out, guest)
            and proof["guest"]["cross_checked"] and proof["guest"]["compiler_sha256"] == digest(guest)
            and proof["guest"]["sha256"] == IMAGE and not checked["partial"] and not view["partial"]
            and proof["program_id"] == checked["program_id"] == view["program_id"] == PROGRAM,
            "guarded proof is not bound to the guest output")
    rows = {r["alias"]: r for r in proof["verification"]}
    names = {f["bind"] for f in original["declarations"] if f["k"] == "fn"} | {"wire.parse_type_walk"}
    require(len(rows) == len(proof["verification"]) == len(names) == 182 and rows.keys() == names,
            "missing, duplicated or unrelated compiler proof")
    contracts, headers = [], {}
    for fn in checked["declarations"]:
        if fn["k"] != "fn":
            continue
        name = fn["bind"]
        r = rows[name]
        c = r["certificate"]
        require(r["node_id"] == fn["node_id"] and view["aliases"][name] == "#" + fn["node_id"]
                and c["solver"] and c["status"] == "proven"
                and fn.pop("cert") == dict(c, status="claimed", verdict="proven"), ("lost certificate", name))
        if "post" in fn:
            contracts.append(name)
        headers[name] = [k for k, b in enumerate(fn["body"]["b"]) if b.get("loop")]
    expected = {f["bind"]: [k for k, b in enumerate(f["body"]["b"]) if b.get("loop")]
                for f in original["declarations"] if f["k"] == "fn"}
    # The arena traversal prepends five checked blocks to the former parser body.
    expected["wire.parse_type_walk"] = [k + 5 for k in expected["wire.parse_type"]]
    expected["wire.parse_type"] = []
    require(checked == view and headers == expected and sorted(contracts) == ["wire.parse_type", "wire.parse_type_walk"]
            and sum(map(len, headers.values())) == 176 and sum(map(bool, headers.values())) == 74, "altered compiler, test, postcondition or loop set")
    tests = run("run", raw, "--no-cache", "--max-steps", "50000000")
    require(tests["program_id"] == PROGRAM and tests["success"] and tests["status"] == "complete"
            and len(tests["tests"]) == 4 and all(t["status"] == "passed" for t in tests["tests"]),
            "guarded self-tests")
    controls = rank_controls(run, root, guest)
    read = read_checks(run, root, guest, raw, view)
    kernel = guard_kernel(root) if lean else None
    require(list(map(digest, inputs)) == hashes and digest(src) == SOURCE and digest(raw) == IMAGE,
            "compiler or evidence changed during verification")
    return dict(source_sha256=SOURCE, candidate_sha256=IMAGE, program_id=PROGRAM, proof_scope=proof["proof_scope"],
                harness_sha256=hashes[-1], strict="proven", self_rebuilt=True, compiler_tests=4,
                proved_functions={n: r["node_id"] for n, r in rows.items()}, headers=headers,
                declared_results=sorted(contracts), rank_refusals=controls, read=read, kernel=kernel,
                scope="candidate_only_strict_safety_and_declared_contracts", released=False)


def read_checks(run, root, guest, image, view):
    src, linked = root / "read.bfc", root / "read.bf"
    src.write_text("""!bf2 pair
!use "progress.bf" (@bin.read_u16_le)
type Result = (+ S (* I I))
test wrapped: (assert (== (@bin.read_u16_le b"" 9223372036854775807) (err Result "E_MODULE_DECODE: u16 EOF")))
test negative: (assert (== (@bin.read_u16_le b"ffff" -1) (err Result "E_MODULE_DECODE: u16 EOF")))
test short: (assert (== (@bin.read_u16_le b"0001" 1) (err Result "E_MODULE_DECODE: u16 EOF")))
test exact: (assert (== (@bin.read_u16_le b"01ff" 0) (ok Result (tup 65281 2))))
test offset: (assert (== (@bin.read_u16_le b"aa3412" 1) (ok Result (tup 4660 3))))
""")
    built = run("assemble", src, linked, "--link", image)
    checked = run("inspect", linked)
    tests = run("run", linked, "--no-cache")
    name = "bin.read_u16_le"
    require(built["guest"]["compiler_sha256"] == digest(guest) and built["guest"]["cross_checked"]
            and built["guest"]["sha256"] == digest(linked) and checked["aliases"][name] == view["aliases"][name]
            and built["program_id"] == checked["program_id"] == tests["program_id"] and not checked["partial"]
            and tests["success"] and tests["status"] == "complete" and len(tests["tests"]) == 5
            and {t["name"] for t in tests["tests"] if t["status"] == "passed"}
            == {"wrapped", "negative", "short", "exact", "offset"}, "guarded u16 read")
    return dict(program_id=tests["program_id"], node_id=view["aliases"][name], tests=5)


GUARDS = """
import Std

-- At entry the previous rank can be any signed value. Each actual
-- returning edge tests the exact transferred value and the old rank.
theorem backEdge (old next : Int) (lower : 0 ≤ next) (drop : next < old) :
    next.toNat < old.toNat := by omega

-- Both members use the same function. This rules out an infinite
-- alternating chain as well as an infinite sequence of self calls.
theorem callEdge (old next : Int) (drop : max 0 next < max 0 old) :
    next.toNat < old.toNat := by omega

-- Recursive comparisons visit earlier children, without adding parents.
theorem childPair (a b c d : Int) (ha : c < a) (hb : d < b)
    (positive : 0 < max a b) :
    max 0 (max c d) < max 0 (max a b) := by omega

theorem readPair (n pos : Int) (size : 0 ≤ n) (fits : n ≤ 9223372036854775807) :
    -9223372036854775808 ≤ n - 2 ∧ n - 2 ≤ 9223372036854775807 ∧
    ((0 ≤ pos ∧ pos ≤ n - 2) ↔ (0 ≤ pos ∧ pos + 1 < n ∧ pos + 2 ≤ 9223372036854775807)) := by
  omega

#print axioms backEdge
#print axioms callEdge
#print axioms childPair
#print axioms readPair
"""


def guard_kernel(root):
    path = root / "Descent.lean"
    path.write_text(GUARDS)
    p = subprocess.run(["lean", "+" + VERSION, path.name], cwd=root, env=dict(os.environ, LEAN_PATH=str(root)),
                       text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)
    claims = ["backEdge", "callEdge", "childPair", "readPair"]
    require(p.returncode == 0 and p.stdout.splitlines() == [
        f"'{name}' depends on axioms: [propext, Classical.choice, Quot.sound]" for name in claims], p.stdout[:900])
    return dict(version=VERSION, claims=claims, test_sha256=digest(path),
                scope="integer_arithmetic_assuming_exact_typed_SSA_and_guard_projection")
