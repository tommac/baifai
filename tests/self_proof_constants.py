"""Guest strict-build tests for exact values of the compiler's four nullary leaves.

The postconditions belong only to temporary proof modules. Compare the inspected
bodies in both directions and also call the original exports. A stored certificate
is a claim. The proof is the current guest verifier's exhaustive single case.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess

from guarantees import calls, digest, require, scope


# Fixed v2 test oracle, independent of compiler source, inspection and execution.
# Rows are consecutive binary opcodes. Each suffix is a wire operand format.
# Formats 1..4 take exactly 0..3 operands. Group 96 has three source names.
OPS = {
    1: "const_str:6 const_bytes:7 copy:2",
    16: "add:3 sub:3 mul:3 div:3 mod:3 neg:2 wadd:3 wsub:3 wmul:3 "
        "bit_and:3 bit_or:3 bit_xor:3 shl:3 shr:3 ushr:3",
    32: "eq:3 ne:3 lt:3 le:3 gt:3 ge:3 not:2 and:3 or:3 sel:4",
    48: "tup:5 proj:8 inj:9",
    64: "str_len:2 bytes_len:2 str_concat:3 bytes_concat:3 str_slice:4 "
        "bytes_slice:4 byte_at:3 str_to_bytes:2 bytes_to_str:2",
    80: "list_new:10 list_of:11 list_len:2 list_push:3 list_get:3 list_set:4 "
        "map_new:12 map_len:2 map_get:3 map_put:4 map_del:3 map_keys:2",
    96: "call:13",
    112: "emit:2 clock_now:1 rand_i64:1 fs_read:2 net_call:3 fs_write:4 fs_rename:3 fs_remove:2 assert:2",
    127: "hole:15",
}


PAIR = {"tuple": ["i64", "i64"]}
TYPE_ENTRY = {"tuple": ["i64", {"list": "i64"}]}
RESULT_TYPES = {
    "wire.opcode_table": {"map": ["str", PAIR]},
    "bf.opcode_arity_map": {"map": ["i64", "i64"]},
    "type_pool.init": {"tuple": [{"list": TYPE_ENTRY}, {"map": [TYPE_ENTRY, "i64"]}]},
    "vm.arena_init": {"list": {"tuple": ["i64", "i64", "str", "bytes", {"list": "i64"}, {"list": PAIR}]}},
}


def expected_values():
    wire = {"call_self": {"tuple": [96, 5]}, "call_scc": {"tuple": [96, 14]}}
    arity = {}
    for start, row in OPS.items():
        for opcode, field in enumerate(row.split(), start):
            name, fmt = field.split(":")
            wire[name] = {"tuple": [opcode, int(fmt)]}
            if 1 <= int(fmt) <= 4:
                arity[opcode] = int(fmt) - 1
    require(len(wire) == 65 and len(arity) == 53, "incomplete opcode oracle")
    # Primitive pool in tag order with the exact inverse. Initial VM values
    # are unit, false and true, each with all unused payloads empty.
    types = [{"tuple": [tag, []]} for tag in range(5)]
    return {
        "wire.opcode_table": {"map": [list(item) for item in sorted(wire.items())]},
        "bf.opcode_arity_map": {"map": [list(item) for item in sorted(arity.items())]},
        "type_pool.init": {"tuple": [types, {"map": [[t, i] for i, t in enumerate(types)]}]},
        "vm.arena_init": [{"tuple": [tag, val, "", {"bytes": ""}, [], []]}
                          for tag, val in [(0, 0), (1, 0), (1, 1)]],
    }


def postcondition(ty, expected):
    """Express equality to a closed test value in the guest's v2 wire form."""
    instructions = []

    def emit(op, *args):
        reg = len(instructions)
        instructions.append([reg, op, *args])
        return f"%{reg}"

    def literal(t, v):
        if t == "i64":
            require(type(v) is int, "expected integer")
            return v
        if t == "str":
            return emit("const_str", v)
        if t == "bytes":
            return emit("const_bytes", v["bytes"])
        if "list" in t:
            return emit("list_of", t["list"], *(literal(t["list"], item) for item in v))
        if "tuple" in t:
            require(len(t["tuple"]) == len(v["tuple"]), "changed tuple type")
            return emit("tup", *(literal(a, b) for a, b in zip(t["tuple"], v["tuple"])))
        key, value = t["map"]
        result = emit("map_new", key, value)
        for k, x in reversed(v["map"]):
            result = emit("map_put", result, literal(key, k), literal(value, x))
        return result

    ok = emit("eq", "$ret", literal(ty, expected))
    return {"b": [{"p": [], "i": instructions, "t": ["ret", ok]}]}


def check_constants(cli: Path, guest: Path, root: Path, inspected: dict):
    expected = expected_values()
    # Compare the unmodified, uncertified compiler in the VM to the same oracle.
    require(expected.keys() == RESULT_TYPES.keys(), "changed required exports")
    calls(cli, guest, [(a, (), v) for a, v in expected.items()], inspected["program_id"])
    results = {}
    for alias, value in expected.items():
        key = inspected["aliases"][alias]
        original, = [d for d in inspected["declarations"] if "#" + d["node_id"] == key]
        require(original["bind"] == alias and original["k"] == "fn"
                and original["in"] == original["eff"] == [] and original["out"] == RESULT_TYPES[alias]
                and set(original) == {"bind", "k", "eff", "in", "out", "node_id", "body"},
                (alias, "expected an unconditional pure nullary leaf"))
        decl = dict(original, post=postcondition(RESULT_TYPES[alias], value))
        original_id = decl.pop("node_id")

        def build(test, suffix):
            src, image = (root / (alias + suffix + ext) for ext in (".wire.json", ".bf"))
            src.write_text(json.dumps(dict(ir_version=2, name="constants", declarations=[test])))
            run = subprocess.run([cli, "build-total", src, image, "--json", "--full"],
                                 env={**os.environ, "BAIFAI_COMPILER": str(guest)},
                                 timeout=60, text=True, stdout=subprocess.PIPE)
            reply = json.loads(run.stdout)
            require(not reply.get("omitted") and run.returncode == (0 if reply["success"] else 1)
                    and image.exists() == reply["success"], (alias, reply))
            return src, image, reply

        src, image, reply = build(decl, "")
        # build-total may serialize the wire again. Independently compile the
        # exact test input, then compare uncertified *output* bytes by digest.
        raw = root / (alias + ".raw.bf")
        rebuilt = json.loads(subprocess.check_output(
            [cli, "self-build", src, raw, "--compiler", guest, "--cross-check", "--json"], timeout=60))
        require(rebuilt["success"] and rebuilt["cross_checked"] and rebuilt["wire_sha256"] == digest(src)
                and rebuilt["sha256"] == digest(raw) and rebuilt["compiler_sha256"] == digest(guest),
                (alias, rebuilt))
        require(reply["success"] and reply["total_proven"] and not reply["diagnostics"]
                and reply["proof_scope"] == scope(image, guest) and reply["guest"]["cross_checked"]
                and reply["guest"]["sha256"] == digest(raw) and reply["guest"]["compiler_sha256"] == digest(guest)
                and reply["guest"]["program_id"] == rebuilt["program_id"] == reply["program_id"], (alias, reply))
        report, = reply["verification"]
        require(report["alias"] == alias and report["node_id"] != original_id
                and report["certificate"]["status"] == "proven"
                and report["certificate"]["solver"] == "native-exhaustive(1)", report)
        module = json.loads(subprocess.check_output([cli, "inspect", image, "--json", "--full"], timeout=60))
        actual, = module["declarations"]
        cert = actual.pop("cert")
        require(module["program_id"] == reply["program_id"] and not module["partial"]
                and module["aliases"] == {alias: "#" + report["node_id"]}
                and actual.pop("node_id") == report["node_id"]
                and cert == dict(report["certificate"], status="claimed", verdict="proven")
                and json.dumps(actual, sort_keys=True) == json.dumps(decl, sort_keys=True),
                (alias, "changed body, signature or requirement"))

        # Change one value in the implementation. No change to the postcondition.
        wrong = deepcopy(decl)
        reg, arg = {"wire.opcode_table": (62, 2), "bf.opcode_arity_map": (5, 4),
                    "type_pool.init": (5, 4), "vm.arena_init": (6, 3)}[alias]
        wrong["body"]["b"][0]["i"][reg][arg] += 1
        _, _, refused = build(wrong, "-wrong")
        error, = refused["diagnostics"]
        require(not refused["success"] and not refused.get("total_proven") and "proof_scope" not in refused
                and error["alias"] == alias and error["code"] == "E_COUNTEREXAMPLE"
                and error["details"]["underlying_code"] == "E_POSTCONDITION"
                and error["details"]["counterexample"] == [] and "overruled_proof" not in error["details"],
                (alias, refused))
        results[alias] = dict(compiler_node_id=original_id, proof_node_id=report["node_id"],
                              proof_scope=reply["proof_scope"], proof_module_sha256=digest(src),
                              certificate=report["certificate"], control="E_POSTCONDITION")
    return dict(external_result_proofs=len(results), entries=results,
                harness_sha256=digest(Path(__file__)))
