"""Run tests/vm_collections.py CLI GUEST. The five lookup nodes retain their IDs.

The proof starts with resolved collection slots and sufficient resources.
It assumes the primitive list and byte reads, sorted keys and faithful comparison.
Only the replay samples exercise the complete loader or interpreter.
"""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from guarantees import digest, require, scope
import guest_division_results as guest
from self_proof import LOOKUPS, RULE, RULE_ID, control, lookup_args, same
from vm_arithmetic import NODE, SOURCE, VM, VM_232, reviewed
import vm_collections_lean

PROBES = "1f9a91c988a34b5aadea05fe70669cc72eb26ac68e6db68bc04c2e561e424dfb"
MUTANT = "aa90cf7eaead75f7b993e40ce82200cbf39017082592a3951eb5124f9e1cf029"
GRAPH = "a17f1d55447ac8ae7d837e919532f972c6017fc276b4ea37660599ef26add740"
MUTANTS = {VM: MUTANT, VM_232: "470010785e8165e53c39a7b507e842bb0a73f1492740db65b361d58b1670b47e"}
GRAPHS = {VM: GRAPH, VM_232: "2ea0005369aceb6de6c151fb638b99f32b8bfce035f23f100d0706f0ee479a27"}
MUTANTS[NODE] = "62ca6fcd6ab60a53dbb3e8d46a64f7537e59c385fc246bf4f24d35459eed89f3"
GRAPHS[NODE] = "dd80fd34680c6c79af1bd4fa8504d905d5c49a1199047fa62476141925a5d5eb"
SCOPE = ("arena_init", "arena_init_u8_loop", "vm_try_fast_inst", "vm_exec_inst",
         "vm_eval_one_block", "vm_eval_insts_cfg", "vm_mk_sum", "vm_push_slot",
         "vm_map_bsearch", "vm_map_bsearch_loop", "get_pair", "get_val_slot",
         "val_i64", "inline_i64_h", "val_bytes")
EXPECTED = {"bin.byte_u": [70, 70, 0, 0, 1, 0], "sha256.word_u": [84, 84, 0, 0, 1, 0],
            **{f"ir.map_{key}_i64_get": [88, 88, -1, -1, 1, 0] for key in ("str", "bytes", "i64")}}


def project(module, vm=VM):
    """Pull the cached byte, sum tag and bisection direction from the interpreter."""
    fs = {f["bind"]: f for f in module["declarations"]}
    require(len(fs) == len(module["declarations"]) and fs.keys().isdisjoint(module["aliases"])
            and module["ir_version"] == 2, "ambiguous interpreter")
    graph = deepcopy({k: fs[k] for k in SCOPE})
    extracted = []
    for name, pc, reg, pos, options in (
        ("arena_init_u8_loop", 3, 0, 3, ("%1", 0)),
        ("vm_mk_sum", 0, 4, 3, ("$1", 0)),
        ("vm_map_bsearch_loop", 5, 8, 1, ("lt", "gt")),
    ):
        row = graph[name]["body"]["b"][pc]["i"][reg]
        require(any(same(row[pos], x) for x in options), (name, row))
        extracted.append(row[pos])
        row[pos] = "EXTRACTED"

    # Pin the rest of the reviewed instructions including both byte_at routes
    # (fast 94–97 and slow 134–137), list_get 154–157, map_get 171–174,
    # match 59–64, slot allocation, both midpoint calculations and the back edge.
    data = json.dumps([graph, module["type_pool"]], sort_keys=True, separators=(",", ":")).encode()
    require(vm in GRAPHS and hashlib.sha256(data).hexdigest() == GRAPHS[vm], "unreviewed lookup path")
    return extracted


def controls(module, vm=VM):
    control(lambda: project(module, VM_232 if vm == VM else VM), "mixed interpreter profile")
    fs = {f["bind"]: f["body"]["b"] for f in module["declarations"] if f["k"] == "fn"}
    for name, pc, reg, pos, bad in (
        ("arena_init_u8_loop", 3, 0, 3, False), ("vm_try_fast_inst", 97, 1, 2, 3),
        ("vm_exec_inst", 137, 1, 2, 3), ("vm_exec_inst", 157, 1, 4, 0),
        ("vm_exec_inst", 173, 3, 2, 0), ("vm_eval_one_block", 59, 7, 2, 1),
        ("vm_map_bsearch_loop", 5, 10, 3, "%2"), ("vm_mk_sum", 0, 4, 4, "$2"),
    ):
        row = fs[name][pc]["i"][reg]
        saved = row[pos]
        try:
            row[pos] = bad
            control(lambda: project(module, vm), (name, pc, reg, pos))
        finally:
            row[pos] = saved
    edge = fs["vm_map_bsearch_loop"][5]["i"][8]
    require(edge[1] == "lt", "unreviewed search")
    try:
        edge[1] = "gt"
        return project(module, vm)
    finally:
        edge[1] = "lt"


def interpreter(command, root, image, mutated):
    src, out = root / "vm_host.bfc", root / ("bad.bf" if mutated else "vm.bf")
    src.write_bytes(SOURCE.read_bytes())
    vm = reviewed(digest(src))
    if mutated:
        for name, old, new in (("arena_init_u8_loop", "@inline_i64_h %100", "@inline_i64_h 0"),
                               ("vm_mk_sum", "tup 6 $1 $3", "tup 6 0 $3")):
            part = command("part", src, name, text=True).split("\n;;", 1)[0] + "\n"
            require(part.startswith(";; part ") and part.count(old) == 1, name)
            command("put", src, data=part.replace(old, new), text=True)
    info = command("self-build", src, out, "--compiler", image, "--cross-check")
    require(info["success"] is info["cross_checked"] is True and info["partial"] is False
            and info["source_sha256"] == digest(src) and info["compiler_sha256"] == guest.IMAGE
            and info["sha256"] == digest(out) == (MUTANTS[vm] if mutated else vm), "interpreter bytes")
    module = command("inspect", out, "--source")
    observed = project(module, vm)
    require(same(observed, [0, 0, "lt"] if mutated else ["%1", "$1", "lt"]), observed)
    return out, info["program_id"], observed, None if mutated else controls(module, vm)


def checker(command, root, image):
    path = root / "lookup.bf"
    built = command("build-total", RULE, path)
    require(built["success"] is built["total_proven"] is built["guest"]["cross_checked"] is True
            and built["proof_scope"] == scope(path, image) and not built["diagnostics"]
            and built["guest"]["compiler_sha256"] == guest.IMAGE, "missing fresh lookup proof")
    rule = command("inspect", path)
    fn, = [row for row in rule["declarations"] if row["k"] == "fn"]
    report, = built["verification"]
    require(rule["partial"] is False and rule["program_id"] == built["program_id"]
            and rule["aliases"]["check_lookup"] == "#" + RULE_ID and fn["node_id"] == RULE_ID
            and fn["bind"] == report["alias"] == "check_lookup" and "pre" not in fn and "post" in fn
            and report["certificate"]["status"] == "proven", "wrong checker")
    return fn


def extract(command, root, image):
    module = command("inspect", image)
    require(module["partial"] is False and module["program_id"] == guest.PROGRAM, "compiler image")

    def selected(info):
        rows = [r for r in info["declarations"] if r.get("bind") in LOOKUPS]
        require(len(rows) == 5 and same({r["bind"]: lookup_args(r) for r in rows}, EXPECTED)
                and all(info["aliases"][r["bind"]] == "#" + r["node_id"] for r in rows),
                "lookup requirements changed")
        return rows

    original = selected(module)
    copies = deepcopy(original)
    for row in copies:
        del row["node_id"]
    wire, out = root / "calls.bf2.json", root / "calls.bf"
    wire.write_text(json.dumps(dict(name="vm_collections", ir_version=2, declarations=copies), sort_keys=True))
    info = command("assemble", wire, out)
    require(info["success"] is info["guest"]["cross_checked"] is True and info["guest"]["sha256"] ==
            digest(out) == PROBES and info["guest"]["compiler_sha256"] == guest.IMAGE, "probe image")
    reduced = command("inspect", out)
    require(reduced["partial"] is False and reduced["program_id"] == info["program_id"] and
            same(selected(reduced), original), "changed lookup body or node ID")
    return out, {r["bind"]: r["node_id"] for r in original}, {r["bind"]: lookup_args(r) for r in original}


def replay(command, vm, pid, probes, mutated):
    hits = [
        ("bin.byte_u", "00ff", 1, 255),
        ("sha256.word_u", [0, guest.MAX], 1, guest.MAX),
        ("ir.map_i64_i64_get", {"map": [[-22, 3], [0, 4], [18, guest.MIN]]}, 18, guest.MIN),
        ("ir.map_str_i64_get", {"map": [["a", 17], ["b", -3], ["c", 4]]}, "a", 17),
        ("ir.map_bytes_i64_get", {"map": [["00", 17], ["02", 11], ["07", 10]]}, "02", 11),
    ]
    rows = list(hits)
    if not mutated:
        for i in (-1, guest.MIN, 2, guest.MAX):
            rows.extend([("bin.byte_u", "00ff", i, 0), ("sha256.word_u", [-7, 3], i, 0)])
        for (name, collection, _, _), key in zip(hits[2:], (1, "d", "01")):
            rows.extend([(name, collection, key, -1), (name, {"map": []}, key, -1)])
    data = probes.read_bytes().hex()
    requests = [dict(id=0, method="load", params=dict(path=str(vm)))]
    for name, collection, key, _ in rows:
        params = dict(alias="eval_export", args=[dict(bytes=data), dict(str=name),
                      dict(str=json.dumps([collection, key])), dict(bool=False), dict(bool=False),
                      dict(i64=2000000), dict(i64=1000)])
        requests.append(dict(id=len(requests), method="call_export", params=params))
    reply = command("serve", data="".join(json.dumps(q) + "\n" for q in requests), text=True)
    replies = [json.loads(line) for line in reply.splitlines()]
    require(same([r["id"] for r in replies], list(range(len(requests)))) and
            all(r["ok"] is True and not r.get("omitted") and not r["result"].get("omitted") for r in replies)
            and replies[0]["result"]["program_id"] == pid, "failed VM replay")
    for row, answer in zip(rows, replies[1:]):
        expected = EXPECTED[row[0]][3] if mutated else row[3]
        require((not mutated or expected != row[3]) and
                same(answer["result"]["value"], dict(tag=1, val=dict(tuple=[str(expected), "", 3, 0]))),
                (row, answer))
    return len(rows)


def test(cli, image):
    paths = [cli, image, SOURCE, RULE, Path(__file__), Path(vm_collections_lean.__file__),
             Path(vm_collections_lean.lookup.__file__), Path(__file__).with_name("self_proof.py")]
    before = [digest(p) for p in paths]
    vm = reviewed(before[2])
    require(before[1] == guest.IMAGE, "compiler bytes")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)

        def command(*args, data="", text=False):
            flags = [] if text else ["--full", "--json"]
            run = subprocess.run([cli, *args, *flags], env=dict(os.environ, BAIFAI_COMPILER=str(image)),
                                 cwd=root, text=True, capture_output=True, timeout=150, input=data)
            require(run.returncode == 0, (args, run.stdout[-900:], run.stderr[-900:]))
            if text:
                return run.stdout
            reply = json.loads(run.stdout)
            require(not reply.get("omitted"), args)
            return reply

        rule = checker(command, root, image)
        probes, nodes, cases = extract(command, root, image)
        good, pid, observed, reversed_search = interpreter(command, root, image, False)
        bad, other, broken, _ = interpreter(command, root, image, True)
        proof = vm_collections_lean.kernel(root, rule, cases, observed, broken, reversed_search)
        calls = replay(command, good, pid, probes, False)
        wrong = replay(command, bad, other, probes, True)
        require([digest(p) for p in (good, bad, probes)] == [vm, MUTANTS[vm], PROBES], "changed replay bytes")
    require(before == [digest(p) for p in paths], "changed lookup inputs")
    return dict(inputs_sha256={p.name: d for p, d in zip(paths, before)}, checker_node=RULE_ID,
                nodes=nodes, proof=proof, vm_sha256=vm, vm_program_id=pid, graph_sha256=GRAPHS[vm],
                probes_sha256=PROBES, mutated_vm_sha256=MUTANTS[vm], vm_calls=calls, changed_results=wrong,
                property="cached byte and allocated list/map option lookup through the compiler fallback",
                assumptions="faithful projection and primitive reads, resolved handles, enough fuel, heap < 2^62, "
                            "map length < 2^63, ordered key comparisons",
                complete_vm_refinement="unproven", native_refinement="unproven", strict_guest_obligations="unchanged")


if __name__ == "__main__":
    print(json.dumps(test(*(Path(p).resolve() for p in sys.argv[1:])), sort_keys=True))
