"""Order laws tied to the guarded comparator and its byte-order dependency."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from guarantees import digest, require
import self_proof_compare as cmp
import self_proof_maps as maps

PROOF = Path(__file__).with_suffix(".lean")
BYTE = "83668b6d78185615964da88eeb9da0808c949fa3dfe71e1fe18ecf97355a8787"
BASE = "cec04711128ccc0fb7fb3f537539aa57cc7f4fd74562de5ae0c6e358ca6df40c"
ALLOC = {
    "vm.alloc_val":"93f4c45668926f3701a9427915b917b0f8340fff309d5aded1d8ef59a0643c05",
    "vm.alloc_i64":"0b2161c86dfdbff5fedb9cb8d7b2172e89237318fdeaf4ef0cebe98bd21171eb",
    "vm.alloc_bytes":"4f538cd069d3f5bf324a84d983dbdd90b2e08c7468fbedcf3fc4d30ca4aba307",
    "vm.alloc_str":"b9c12c6fc9a7068b8d0fc2e1cb6c52da43d53689739edc36f7bf888a2cbe180c",
    "vm.alloc_sum":"cdceb3bb9002ea9d6132dfab04ed45798a38ff9f53c44b6566528d418f4a5b72",
    "vm.alloc_list":"eda24db8e84ddf411f229e2f6b79078f6a6e6b224da148a64609c264312ad955",
    "vm.alloc_map":"325efdcbb4a64e449b07d7f86e89920120fa4c649f0bc805f6a70e79425b7b95",
}
MAP_BASE = "e3b1137c4a5715e3d07c00c2e49de16697430349aa2838eedec2798a72d10290"
CLAIMS = """
signZero signNeg signCmp wordCmp sizeExact indexOfNat indexRead positionsCount
stepAsSign lexWalk firstLex pairCmp keyCmp natOfLive childDepth strictRank
sltChild elementsExact pairStep associationsExact scalarUnequal variantExact
byteInt byteStep bytesLex bytesExact coreExact observedRule tagUnequal semantics
exactOrder equalityIff strictTransitive antisymmetric trichotomy projectedOrder
stableKeys requireDescending allocationExact initial oldLive oldCell oldGood newHandle
newGood growth stableFields oldKey preserved builtArena builtOrder compareNew noSelfReference
coincides lookupCons eraseCons mapContents lookupAfterPut lookupAfterErase keysPut keysErase
putLength getExact eraseExact putExact readWrite readDelete projectedReadWrite
""".split()
MUTANTS = ("scalar", "bytes", "variant", "list", "tuple", "map_key", "map_value")


def inputs(view):
    require(view["program_id"] == cmp.PROGRAM and not view.get("omitted")
            and not view.get("diagnostics"), "incomplete comparator inspection")
    nodes = cmp.selected(view)
    byte, = [n for n in view["declarations"] if n.get("bind") == "bin.byte_u"]
    require(view["aliases"]["bin.byte_u"] == "#" + BYTE and byte["node_id"] == BYTE
            and byte["in"] == ["bytes", "i64"] and byte["out"] == "i64"
            and byte["k"] == "fn" and byte["eff"] == [], "changed byte reader")
    for name,pin in ALLOC.items():
        fn, = [n for n in view["declarations"] if n.get("bind") == name]
        require(view["aliases"][name] == "#" + pin and fn["node_id"] == pin
                and fn["k"] == "fn" and fn["eff"] == [], "changed allocator")
        nodes[name] = fn
    nodes.update(maps.selected(view))
    return dict(nodes, **{"bin.byte_u": byte})


def allocations(nodes):
    # The sole direct vm.alloc_val in eval_region builds a tuple. Translate
    # the five instructions computing that result under the incoming heap
    # and operand handles. This does not justify the incoming handles.
    rows = nodes["vm.eval_region"]["body"]["b"]
    sites = [(i,j) for i,b in enumerate(rows) for j,t in enumerate(b["i"])
             if t[1:3] == ["call", "#" + ALLOC["vm.alloc_val"]]]
    require(sites == [(86,4)], "different direct value allocator")
    code = deepcopy(rows[86]["i"][:5])
    require(code[3][6] == "%52" and code[4][3:] == ["%53","%357"] and code[4][0] == 358,
            "different tuple operands")
    code[3][6], code[4][3] = "$1", "$0"
    one = dict(nodes["vm.alloc_list"], bind="vm.alloc_tuple",
               body=dict(b=[dict(p=[],i=code,t=["ret","%358"])]))
    helpers = [nodes[k] for k in ALLOC] + [one]
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    result = []
    for fn in helpers:
        name = fn["bind"]
        body, deps = cmp.projection(fn, refs)
        require([d["bind"] for d in deps] == ([] if name == "vm.alloc_val" else ["vm.alloc_val"]), name)
        args = " ".join(f"(x{i} : {cmp.shape(t)})" for i,t in enumerate(fn["in"]))
        result.append(f"def {cmp.ident(name)} {args} : {cmp.shape(fn['out'])} := {body}")
    return "\n".join(result)


def bytes_code(nodes):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    read, deps = cmp.projection(nodes["bin.byte_u"], refs)
    require(not deps, "unknown byte reader dependency")
    fn = nodes["bin.bytes_lt"]
    less, deps = cmp.projection(fn, refs, indexed=cmp.CompareIndex(fn))
    require([n["bind"] for n in deps] == ["bin.byte_u"], "unknown byte ordering dependency")
    return (f"def bin_byte_u (x0 : Octets) (x1 : W) : W := {read}\n"
            f"def bin_bytes_lt (x0 x1 : Octets) : Bool := {less}\n")


def map_definitions(nodes):
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    result = []
    for name in maps.PROOFS:
        fn = nodes[name]
        body, deps = cmp.projection(fn, refs, (1, "%0"))
        require({fn["bind"] for fn in deps} == maps.DEPS.keys(), "changed map dependency")
        args = " ".join(f"(x{i} : {cmp.shape(t)})" for i,t in enumerate(fn["in"]))
        result.append(f"def {cmp.ident(name)} (vm_val_cmp : Cmp) {args} : "
                      f"Option {cmp.shape(fn['out'])} := {body}")
    return "\n".join(result)


def counterexamples(nodes):
    """Check each altered instruction against materialized content, not another comparator."""
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    for label in MUTANTS:
        fn = cmp.change(nodes[cmp.CMP], label)
        body, _ = cmp.projection(fn, refs, indexed=cmp.CompareIndex(fn))
        x, y = cmp.BAD_PAIRS[label]
        yield label, f"""theorem reject_{label} :
    let x0 : Heap := [(2,-4,"",[],[],[]), (2,8,"",[],[],[]), {x}, {y}]
    let x1 : W := 2
    let x2 : W := 3
    let again : Cmp := fun xs a b => sign (compare (content xs a) (content xs b))
    ({body} : W) ≠ sign (compare (content x0 x1) (content x0 x2)) := by decide"""
    for label, block, slot, op, a, b in [
            ("unsigned", 4, 0, "gt", "[127]", "[255]"),
            ("prefix", 2, 0, "gt", "[4]", "[4,0]"),
            ("later", 3, 2, "eq", "[4,0]", "[4,7]")]:
        fn = deepcopy(nodes["bin.bytes_lt"])
        fn["body"]["b"][block]["i"][slot][1] = op
        body, _ = cmp.projection(fn, refs, indexed=cmp.CompareIndex(fn))
        yield label, f"""theorem reject_{label} :
    let x0 : Octets := {a}
    let x1 : Octets := {b}
    ({body} : Bool) ≠ unsigned (compare x0 x1) := by decide"""


def allocation_controls(nodes):
    """Alter the result handle and each constructor tag at its producer."""
    refs = {"#" + n["node_id"]: n for n in nodes.values()}
    for label, arg, req in [
            ("val", "record (.integer 11)", ".integer 11"),
            ("i64", "(31 : W)", ".integer 31"),
            ("bytes", "([0,255] : Octets)", ".bytes [0,255]"),
            ("str", '"value"', '.text "value"'),
            ("sum", "(2 : W)", ".variant 2 0"),
            ("list", "([1,2] : List W)", ".list [1,2]"),
            ("map", "([(1,2)] : List (W × W))", ".map [(1,2)]")]:
        fn = deepcopy(nodes["vm.alloc_" + label])
        target, = [row for row in fn["body"]["b"][0]["i"] if row[1] == "tup"]
        target[2] = 0
        body, _ = cmp.projection(fn, refs)
        yield "alloc_" + label, f"""theorem reject_alloc_{label} :
    let x0 := vm_arena_init
    let x1 := {arg}
    let x2 : W := 0
    let got : W × Heap := {body}
    got.1 ≠ sizeW x0 ∨ (vm_val_u got.2 (sizeW x0)).1 ≠ (record ({req})).1 := by decide"""
    altered = dict(nodes)
    altered["vm.eval_region"] = deepcopy(nodes["vm.eval_region"])
    altered["vm.eval_region"]["body"]["b"][86]["i"][3][2] = 0
    code = allocations(altered)
    body = code[code.index("def vm_alloc_tuple "):].replace("vm_alloc_tuple", "wrong_tuple_alloc")
    yield "alloc_tuple", body + """
theorem reject_alloc_tuple :
    let got := wrong_tuple_alloc vm_arena_init [0,1]
    (vm_val_u got.2 (sizeW vm_arena_init)).1 ≠ (record (.tuple [0,1])).1 := by decide"""


def check_result_compare(cli, guest, root, compare, lean):
    folder = root / "compare"
    image, base = root / "guarded/progress.bf", folder / "Compare.lean"
    paths = [cli, guest, image, Path(__file__), PROOF, Path(cmp.__file__), Path(maps.__file__)]
    hashes = list(map(digest, paths))
    require(hashes[2] == cmp.IMAGE == compare["candidate_sha256"]
            and compare["program_id"] == cmp.PROGRAM
            and compare["harness_sha256"] == hashes[5], "wrong comparator evidence")
    run = subprocess.run([cli, "inspect", image, "--json", "--full"],
                         env=dict(os.environ, BAIFAI_COMPILER=str(guest)),
                         check=True, text=True, stdout=subprocess.PIPE, timeout=90)
    nodes = inputs(json.loads(run.stdout))
    proof = PROOF.read_text().replace("-- INSPECTED_BYTES", bytes_code(nodes))
    proof = proof.replace("-- INSPECTED_ALLOCATORS", allocations(nodes))
    negatives = list(counterexamples(nodes)) + list(allocation_controls(nodes))
    require(len(negatives) == 18, "lost ordering control")
    evidence = None
    if lean:
        require(compare["covered"] == cmp.PINS and
                digest(base) == compare["kernel"]["test_sha256"] == BASE,
                "missing or changed comparison kernel")
        map_base = root / "maps" / "MapResults.lean"
        require(digest(map_base) == MAP_BASE, "different map results")
        source = map_base.read_text()
        actual = source[source.index("abbrev KV := "):source.index("theorem wrong_get_first ")]
        proof = proof.replace("-- MAP_RESULTS", actual)
        proof = proof.replace("-- INSPECTED_MAPS", map_definitions(nodes))
        lines = [base.read_text(), proof, "namespace ValueOrder"]
        claims = {"ValueOrder." + n for n in CLAIMS}
        for label, theorem in negatives:
            lines.append(theorem)
            claims.add("ValueOrder.reject_" + label)
        lines.append("end ValueOrder")
        lines.extend("#print axioms " + n for n in sorted(claims))
        evidence = cmp.replay(folder, "ResultCompare", lines, claims | set(compare["kernel"]["claims"]),
                              "lexicographic_order_on_valid_descending_value_arenas")
        require(digest(base) == BASE and digest(map_base) == MAP_BASE, "comparison kernel changed during replay")
    require(hashes == list(map(digest, paths)), "changed semantic order inputs")
    return dict(kernel=evidence, comparator=cmp.PINS[cmp.CMP], byte=BYTE,
                bytes_lt=cmp.SHARED["bin.bytes_lt"], image_sha256=hashes[2],
                harness_sha256=hashes[3], proof_sha256=hashes[4],
                semantic_claims=CLAIMS if evidence else [],
                rejected_mutations=[name for name, _ in negatives] if evidence else [],
                scope="inspected comparison with valid descending child handles, representable lengths, "
                      "one sum child, maps in stored order and strings as UTF-8 octets",
                allocators=ALLOC, maps=maps.PINS, map_source_sha256=hashes[6],
                construction="from initial heap by inspected allocation steps with live operands",
                operand_provenance="unproven", complete_execution_refinement="unproven")
