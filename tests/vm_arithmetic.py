"""Run tests/vm_arithmetic.py CLI GUEST PROVER.

Check projected opcode 19 and 20 dispatch on resolved, well-typed handles,
given enough fuel, arena capacity and faithful primitive operations. The
inspector, projection, operand resolution, guest guard evaluation and VM
plumbing outside the slice remain trusted. Samples exercise the loader,
control flow and errors. No strict verdict or complete VM claim follows.
"""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import guest_division_results as guest
from guarantee_loaded import vm_projection
from guarantees import digest, require
from self_proof import control, same
import vm_arithmetic_lean

SOURCE = Path(__file__).resolve().parents[1] / "toolchain/vm_host.bfc"
VM = "1a554d1fbf21597400e73e2459cf5cbab8dc7e05921b3c4d552399651d1b70db"
MUTANT = "4ff7fb80bff314cec57237c2f33160130c3ee33503a023e436c91e6bb48dace7"
PROBES = "94acc837c8c679445febcfcad89cf8d09b58fc366e2f1d85252a8935e4eaea6d"
SCOPE = ("vm_try_fast_inst", "vm_exec_inst", "vm_eval_insts_cfg", "vm_eval_inst_one",
         "fast_inline_res", "val_i64", "vm_mk_i64", "fast_read_opd", "vm_read_opd",
         "is_inline_i64", "inline_i64_h", "vm_push_slot", "get_val_slot")
GRAPH = "1ca5d494950b7c057d73cf0478292ff8f3dbf7875f6df3d5292c04f863b1f1bb"


# Select the profile by source, before inspecting or executing a candidate.
# The existing VM, MUTANT and GRAPH constants always designate 2.3.1.
SOURCE_231 = "63be7d2f91d265fc827b10b2241c752998c31d07fd9e61f5aeb650fab834a532"
SOURCE_232 = "fcac1c54b523c6a5be91dbe98711fb010c15e543c758f2102a3b159e89feaa34"
VM_232 = "8d8e857feb6d0208aca72cbeeda48d5cb07b154b2f94ff0d9b9364f89b56b828"
MUTANTS = {VM: MUTANT, VM_232: "6911eb5ef360aae5735d14ccf80bdec83b3db35943e0ca45b796ef1bd456adb9"}
GRAPHS = {VM: GRAPH, VM_232: "e3ece4bb567a670c5dbdba6c3afeff2e977584f4b567c6ccceeb8f17260304a2"}


def reviewed(source):
    require(source in (SOURCE_231, SOURCE_232), "unreviewed interpreter source")
    return {SOURCE_231: VM, SOURCE_232: VM_232}[source]


def stamp(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def block_projection(module, vm):
    if vm == VM:
        return vm_projection(module)
    require(vm == VM_232, "unknown interpreter")
    rows = list(module["declarations"])
    pos, = [i for i, fn in enumerate(rows) if fn["bind"] == "vm_eval_one_block"]
    fn = rows[pos] = deepcopy(rows[pos])
    # 2.3.2 passes a resume index and guards trace recording on entry. The
    # raw new declaration is pinned first. For the 2.3.1 branch/readback
    # checker only, recover the old register numbering and type indices.
    require(stamp(fn) == "e2f2b63c10ba68dcf438d71810482adfcedf93c38a0db2ed3280cb57d41d9b56",
            "changed resume, trace or branch path")
    blocks = fn["body"]["b"]
    require(fn["in"][-1] == "i64" and blocks[5]["i"][-1][-1] == "$15" and
            same(blocks[2]["i"][4:], [[12, "eq", "$15", 0], [13, "and", "%11", "%12"]])
            and same(blocks[2]["t"], ["br", "%13", [3], [4]]), "unexpected resume wiring")
    fn["in"].pop()
    blocks[5]["i"][-1].pop()
    blocks[2]["i"] = blocks[2]["i"][:4]
    blocks[2]["t"][1] = "%11"

    def renumber(x):
        if isinstance(x, list):
            return [renumber(v) for v in x]
        if isinstance(x, str) and x.startswith("%") and x[1:].isdigit() and int(x[1:]) >= 14:
            return "%" + str(int(x[1:]) - 2)
        return x

    def old_type(t):
        return t - 3 if type(t) is int and 203 <= t <= 207 else t

    fn["out"] = old_type(fn["out"])
    for block in blocks:
        block["t"] = renumber(block["t"])
        block["p"] = [old_type(t) for t in block["p"]]
        block["i"] = renumber(block["i"])
        for row in block["i"]:
            if row[0] >= 14:
                row[0] -= 2
            if row[1] == "inj":
                row[3] = old_type(row[3])
    require(stamp(fn) == "a4f5f96379179a3fd9cb0c89c838c40a851fbcf698028e893d803e225389d557",
            "different post-dispatch behavior")
    return vm_projection(dict(module, declarations=rows))


def checked(fn):
    """Seven blocks including the error selectors and both typed joins."""
    op = fn["body"]["b"][4]["i"][0][1]
    require(op in guest.NODES, "unknown checked arithmetic")
    name = "checked_" + op + "_i64"

    def block(rows, end, *params):
        return dict(i=rows, t=end, p=list(params))

    blocks = [
        block([[0, "eq", "$1", 0]], ["br", "%0", [1], [2]]),
        block([[1, "inj", 0, 79, 0]], ["jmp", [6, "%1"]]),
        block([[2, "shl", 1, 63], [3, "eq", "$0", "%2"], [4, "eq", "$1", -1],
               [5, "and", "%3", "%4"]], ["br", "%5", [3], [4]]),
        block([[6, "inj", 0, 79, 1]], ["jmp", [5, "%6"]]),
        block([[7, op, "$0", "$1"], [8, "inj", 1, 79, "%7"]], ["jmp", [5, "%8"]]),
        block([[9, "copy", "^0"]], ["jmp", [6, "%9"]], 79),
        block([[10, "copy", "^0"]], ["ret", "%10"], 79),
    ]
    require(same(fn, {"bind": name, "k": "fn", "in": ["i64", "i64"], "eff": [],
                      "out": 79, "body": {"b": blocks}}), name)
    return op


def project(module, vm=VM):
    """Extract four operations. Pin every other field in the routed declarations."""
    require(module["ir_version"] == 2 and not module.get("omitted") and
            same(module["type_pool"][79], {"sum": ["i64", "i64"]}), "checked result type")
    fs = {f["bind"]: f for f in module["declarations"]}
    require(len(fs) == len(module["declarations"]) and fs.keys().isdisjoint(module["aliases"]),
            "ambiguous interpreter declaration")
    route, write = block_projection(module, vm)
    require(same(route, [0, 1]) and same(write, "$1"), "branch or boxed payload")
    scope = deepcopy({name: fs[name] for name in SCOPE})
    fast = scope["vm_try_fast_inst"]["body"]["b"]
    slow = scope["vm_exec_inst"]["body"]["b"]

    # Fast blocks 22/24 test low bits and shift. 30/35 check divisor,
    # 32/37 feed fast_inline_res. The -4 fallback is tested by vm_eval_insts_cfg.
    inline = []
    for pc in (32, 37):
        row = fast[pc]["i"][0]
        require(row[1] in guest.NODES, "unsupported fast opcode")
        inline.append(row[1])
        row[1] = "ARITH"

    # Slow blocks 24/32 read both handles and call the checked helper.
    # A duplicate helper can be coalesced by the compiler in a mutated VM.
    fallback = []
    for pc in (24, 32):
        call = slow[pc]["i"][-1]
        require(call[2] in ("@checked_div_i64", "@checked_mod_i64"), "unknown arithmetic call")
        fallback.append(checked(fs[call[2][1:]]))
        call[2] = "CHECKED"
    for pc, code in ((27, "E_DIV_ZERO"), (28, "E_OVERFLOW"), (35, "E_DIV_ZERO"), (36, "E_OVERFLOW")):
        require(slow[pc]["i"][0][2] == code, "VM error code")

    # Includes all earlier opcode tests, operands, jumps, error propagation,
    # success boxing, type indices and dispatch continuations.
    require(stamp([scope, module["type_pool"]]) == GRAPHS[vm], "unreviewed VM routing or operand")
    # The first divergent opcode is 96 (call). Up to that dispatch test the
    # sole changes are jumps to the two final return blocks, now 13 PCs earlier.
    prefix = slow[:182]
    for block in prefix:
        end = block["t"]
        if end[0] == "jmp" and end[1][0] in (len(slow) - 2, len(slow) - 1):
            end[1][0] -= len(slow)
    require(stamp(prefix) == "f4deea04984db9863bfff3c3041d213293aa9294ff1c352eb0850fcfc47440cb",
            "different arithmetic or collection dispatch")
    return inline, fallback


def projection_controls(module, vm=VM):
    control(lambda: project(module, VM_232 if vm == VM else VM), "mixed interpreter profile")
    fs = {f["bind"]: f["body"]["b"] for f in module["declarations"] if f["k"] == "fn"}
    if vm == VM_232:
        # Check both edges carrying the extra resume argument independently.
        for row, pos in ((fs["vm_eval_one_block"][5]["i"][-1], -1),
                         (fs["vm_eval_insts_cfg"][0]["t"][1], 1)):
            saved = row[pos]
            try:
                row[pos] = 0
                control(lambda: project(module, vm), "ignored resume operand")
            finally:
                row[pos] = saved
    for name, pc, reg, arg, bad in (
        ("checked_div_i64", 0, 0, 3, False), ("checked_mod_i64", 2, 0, 3, 62),
        ("checked_div_i64", 3, 0, 4, 0), ("checked_mod_i64", 4, 0, 2, "$1"),
        ("vm_try_fast_inst", 22, 2, 3, 2), ("vm_try_fast_inst", 30, 0, 1, "eq"),
        ("vm_try_fast_inst", 37, 0, 3, "%89"), ("vm_exec_inst", 28, 0, 2, "E_DIV_ZERO"),
        ("vm_exec_inst", 38, 1, 4, "%172"), ("fast_inline_res", 0, 0, 2, "@bool_h"),
        ("vm_eval_insts_cfg", 4, 6, 3, -2),
    ):
        row = fs[name][pc]["i"][reg]
        saved = row[arg]
        try:
            row[arg] = bad
            control(lambda: project(module, vm), (name, pc, reg, arg))
        finally:
            row[arg] = saved


def inject_faults(command, src, *edits):
    """Apply independent VM faults against one checked part snapshot."""
    names = [name for name, _, _ in edits]
    require(names and len(set(names)) == len(names), ("duplicate or empty fault set", names))
    part, uses, _ = command("part", src, *names, text=True).partition("\n;; uses\n")
    header, *bodies = part.split("\nfn ")
    request, _, tag = header.rpartition(" ")
    require(uses and "\n;;" not in part and request == ";; part " + " ".join(names)
            and len(tag) == 8 and all(c in "0123456789abcdef" for c in tag)
            and len(bodies) == len(names), ("incomplete VM snapshot", names))
    changed = [header]
    for body, (name, old, new) in zip(bodies, edits):
        require(body.startswith(name + "(") and body.count(old) == 1, name)
        changed.append(body.replace(old, new))
    command("put", src, data="\nfn ".join(changed) + "\n", text=True)


def compile_vm(command, root, image, mutated):
    src, out = root / "vm_host.bfc", root / ("bad.bf" if mutated else "vm.bf")
    src.write_bytes(SOURCE.read_bytes())
    vm = reviewed(digest(src))
    if mutated:
        # One fast quotient and one slow remainder fault. Check them in
        # isolation in Lean, then exercise both in a single real interpreter.
        inject_faults(command, src, ("vm_try_fast_inst", "(/ a b)", "(% a b)"),
                      ("checked_mod_i64", "(% $0 $1)", "(/ $0 $1)"))

    info = command("self-build", src, out, "--compiler", image, "--cross-check")
    require(info["success"] is True and info["cross_checked"] is True and info["partial"] is False
            and info["source_sha256"] == digest(src) and info["compiler_sha256"] == guest.IMAGE
            and info["sha256"] == digest(out) == (MUTANTS[vm] if mutated else vm), "unexpected interpreter")
    module = command("inspect", out, "--source")
    routes = project(module, vm)
    if not mutated:
        projection_controls(module, vm)
    require(routes == ((["mod", "mod"], ["div", "div"]) if mutated else (["div", "mod"], ["div", "mod"])),
            routes)
    return out, info["program_id"], routes


def extract(command, root, module):
    """Replay copies of the exact two guest nodes beside deliberate guard faults."""
    nodes = []
    for op in guest.NODES:
        guest.project(module, op)
        alias = "vm.checked_" + op
        row, = [r for r in module["declarations"] if r.get("bind") == alias]
        original = deepcopy(row)
        del original["node_id"]
        # Force zero and MIN/-1 through the raw instruction in a negative
        # fixture. Neither the proof nor a positive verdict uses these copies.
        broken = deepcopy(original)
        broken["bind"] += ".trap"
        broken["body"]["b"][0]["i"][0][-1] = 1
        broken["body"]["b"][2]["i"][2][-1] = -2
        nodes.extend([original, broken])

    wire, out = root / "calls.bf2.json", root / "calls.bf"
    wire.write_text(json.dumps(dict(ir_version=2, name="vm_arithmetic", declarations=nodes), sort_keys=True))
    info = command("assemble", wire, out)
    built = info["guest"]
    require(info["success"] is built["success"] is built["cross_checked"] is True
            and built["compiler_sha256"] == guest.IMAGE and built["sha256"] == digest(out) == PROBES,
            "replay fixture bytes")
    actual = command("inspect", out)
    require(actual["partial"] is False and actual["program_id"] == info["program_id"], "wrong probes")
    for op in guest.NODES:
        require(guest.project(actual, op) == guest.project(module, op), "changed guest arithmetic")
    rejected = command("verify", out, "--require-proven", expected=1)
    require(rejected["success"] is False and rejected["program_id"] == info["program_id"]
            and {r["alias"] for r in rejected["diagnostics"] if r["code"] == "E_COUNTEREXAMPLE"}
            == {"vm.checked_div.trap", "vm.checked_mod.trap"}, "unchecked bad guards")
    return out


def replay(command, image, pid, probes, mutated):
    data = probes.read_bytes().hex()
    requests = [dict(id=0, method="load", params=dict(path=str(image)))]
    expected = []

    def invoke(alias, x, y, result):
        params = dict(alias="eval_export", args=[dict(bytes=data), dict(str=alias), dict(str=json.dumps([x, y])),
                                                 dict(bool=False), dict(bool=False), dict(i64=2000000), dict(i64=1000)])
        requests.append(dict(id=len(requests), method="call_export", params=params))
        expected.append((alias, x, y, result))

    # The first two inputs distinguish both faults. The third pair has
    # immediate inputs but a quotient that requires the boxed fallback.
    pairs = [(-7, 3), (guest.MIN, 3), (-(1 << 62), -1), (guest.MIN, 1), (guest.MAX, guest.MIN),
             (7, -3), (0, 0), (guest.MIN, -1)]
    for op in guest.NODES:
        alias = "vm.checked_" + op
        zero, overflow = guest.errors(op)
        for x, y in pairs[:2] if mutated else pairs:
            if y == 0 or (x, y) == (guest.MIN, -1):
                value = dict(tag=0, val=zero if y == 0 else overflow)
            else:
                q = (abs(x) // abs(y)) * (-1 if (x < 0) != (y < 0) else 1)
                value = dict(tag=1, val=q if op == "div" else x - y * q)
            invoke(alias, x, y, value)
        if not mutated:
            invoke(alias + ".trap", 7, 0, "E_DIV_ZERO")
            invoke(alias + ".trap", guest.MIN, -1, "E_OVERFLOW")

    raw = command("serve", text=True, data="".join(json.dumps(q) + "\n" for q in requests))
    replies = [json.loads(row) for row in raw.splitlines()]
    require(same([r["id"] for r in replies], list(range(len(requests))))
            and all(r["ok"] is True and not r.get("omitted") and not r["result"].get("omitted") for r in replies)
            and replies[0]["result"]["program_id"] == pid, "VM replay or load failed")
    faults = []
    for (alias, x, y, result), reply in zip(expected, replies[1:]):
        row = reply["result"]["value"]
        if isinstance(result, str):
            require(same(row["tag"], 0), row)
            err = json.loads(row["val"])
            require(err["alias"] == alias and err["code"] == result and
                    same(err["coord"], dict(block=4, op=alias.split(".")[1][-3:], reg=9, region="body")) and
                    same(err["witness"]["entry_args"], [x, y]), err)
        else:
            require(same(row["tag"], 1), row)
            answer, output, steps, contracts = row["val"]["tuple"]
            require(output == "" and same([steps, contracts], [5 if y == 0 else 10, 0]), row)
            observed = json.loads(answer)
            if mutated and ((alias.endswith("div") and x == -7) or (alias.endswith("mod") and x == guest.MIN)):
                require(same(observed, dict(tag=1, val=-1 if x == -7 else -(abs(x) // y)))
                        and not same(observed, result), row)
                faults.append(alias)
            else:
                require(same(observed, result), (alias, x, y, observed, result))
    require(faults == (["vm.checked_div", "vm.checked_mod"] if mutated else []), faults)
    return dict(calls=len(expected), changed_results=faults)


def test(cli, image, prover):
    model = prover / "formal/BAIFAIProver/SafeDiv.lean"
    paths = [cli, image, SOURCE, model, Path(__file__), Path(vm_arithmetic_lean.__file__),
             Path(guest.__file__), Path(vm_arithmetic_lean.guarantee_loaded.__file__)]
    before = [digest(path) for path in paths]
    vm = reviewed(before[2])
    require(before[1] == guest.IMAGE and before[3] == guest.SAFE_DIV, "compiler or arithmetic model")

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)

        def command(*args, data="", text=False, expected=0):
            flags = [] if text else ["--full", "--json"]
            run = subprocess.run([cli, *args, *flags], env=dict(os.environ, BAIFAI_COMPILER=str(image)),
                                 cwd=root, text=True, capture_output=True, timeout=150, input=data)
            require(run.returncode == expected, (args, run.stdout[-900:], run.stderr[-900:]))
            if text:
                return run.stdout
            reply = json.loads(run.stdout)
            require(not reply.get("omitted"), args)
            return reply

        module = command("inspect", image)
        require(module["program_id"] == guest.PROGRAM and module["partial"] is False, "wrong guest")
        probes = extract(command, root, module)
        original, pid, routes = compile_vm(command, root, image, False)
        mutant, other, changed = compile_vm(command, root, image, True)
        proof = vm_arithmetic_lean.kernel(root, model.read_text(), module, routes, changed)
        good = replay(command, original, pid, probes, False)
        bad = replay(command, mutant, other, probes, True)
        require([digest(p) for p in (original, mutant, probes)] == [vm, MUTANTS[vm], PROBES], "replay bytes changed")
    require(before == [digest(path) for path in paths], "arithmetic inputs changed")
    return dict(cli_sha256=before[0], compiler_sha256=guest.IMAGE, safe_div_sha256=guest.SAFE_DIV,
                vm_source_sha256=before[2], harness_sha256={p.name: h for p, h in zip(paths[4:], before[4:])},
                vm_sha256=vm, vm_program_id=pid, mutated_vm_sha256=MUTANTS[vm], probes_sha256=PROBES,
                guest_nodes=guest.NODES, graph_sha256=GRAPHS[vm], proof=proof, replay=good, mutant=bad,
                property="resolved i64 div/mod dispatch, value readback, trap codes and checked guest pair",
                assumptions="faithful inspection, projection, primitive ops, resolved handles, guard execution, "
                            "sufficient fuel and arena length + 2 below 2^62",
                complete_vm_refinement="unproven", native_refinement="unproven", strict_guest_obligations="unchanged")


if __name__ == "__main__":
    print(json.dumps(test(*(Path(p).resolve() for p in sys.argv[1:])), sort_keys=True))
