"""Run python3 -B tests/vm_loader.py CLI GUEST MODEL, or call check on a fresh loaded replay.

For the separate call-free 2.3.2 replay, append --vm-2.3.2 PATH/TO/vm_host.bfc.
This does not extend the 2.3.1 transition or invocation proofs.

Extends the two single-entry images in guarantee_loaded. Kernel checks cover
the projected entry, byte grammar and result contracts. The source-to-model
mapping, hashes, general loader, runtime and native execution remain outside.
No serialized claim authorizes execution. Never reuse a report or object cache.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import guarantee_loaded as base
from guarantee_loaded import PIN, SOURCE, VERSION, digest, require, same

PROOF = Path(__file__).with_suffix(".lean")
CLAIMS = ("targetEntry", "ruleEntry", "chooseSpec", "admitSpec", "runTarget", "runRule",
          "handleResult", "checkerSound", "malformed", "changedContracts", "wrongBodies")
# Only mutated component is the true arm of the result contract.
NEGATIVES = {
    "sentinel": ("$1 $0))", "$0 $0))", "E_COUNTEREXAMPLE",
                 "6661be50b8dbfee23200f3237e87eeb751e40ec63b6305a6a041c76e71e22e79"),
    "checker": (")) 1 0))", ")) 0 0))", "E_TOTAL_UNPROVEN",
                "414e97dc77d85bf9e883e009e4d42653b3287572959fab85fcbb1056343a799b"),
}


def tco_entry(blocks, expect):
    # This path handles the reviewed guest and checker only. Their decoded
    # bodies have comparisons, branches and returns, no calls or copies.
    # Follow the initial turn, the non-tail branch and the normal post.
    expect("vm_invoke_fn", 2, [21, "tup", "$1", "$2", "$3", "$4", "$5", "$6"])
    expect("vm_invoke_fn", 2, [23, "tup", "%21", "%22", 0])
    expect("vm_invoke_fn", 2, [28, "call", "@vm_chain", "%24", "%23", "%27"])
    expect("vm_chain", 1, [3, "call", "@vm_turn", "%2", "%1", "$2"])
    expect("vm_turn", 3, [16, "call", "@vm_invoke_body", "%12", "%10", "%1", "%2",
                           "%3", "%13", "%15"])
    expect("vm_invoke_body", 38, [167, "const_str", "body"])
    expect("vm_invoke_body", 38, [168, "call", "@vm_start"])
    expect("vm_invoke_body", 38, [169, "call", "@vm_eval_region_loop", "%166", "%155",
                                   "$2", "$3", "%160", "%165", "%167", "$4", -2, "%154", "%168", True])
    expect("vm_turn", 6, [23, "call", "@vm_finish", "%22", "%1", "%2", "%3", "%21"])
    expect("vm_finish", 0, [2, "proj", 0, "$4"])
    expect("vm_finish", 0, [3, "call", "@vm_post", "%0", "%1", "$1", "$2", "$3", "%2"])
    expect("vm_post", 0, [0, "proj", 6, "$3"])
    expect("vm_post", 0, [1, "call", "@vm_elide_post", "$2", "$3"])
    expect("vm_post", 2, [4, "proj", 2, "%0"])
    expect("vm_post", 4, [13, "const_str", "post"])
    expect("vm_post", 4, [15, "call", "@vm_eval_region", "%12", "%11", "$2", "$3",
                          "%8", "%13", "$4", "$5", "%14"])
    expect("vm_eval_region", 10, [25, "call", "@vm_start"])
    expect("vm_eval_region", 10, [26, "call", "@vm_eval_region_loop", "%24", "$1", "$2",
                                   "$3", "$4", "%23", "$5", "$6", "$7", "$8", "%25", False])
    start, = blocks["vm_start"]
    require(same(start, dict(p=[], i=[[0, "list_of", "i64"], [1, "list_of", "i64"],
                                      [2, "tup", 0, "%0", "%1", 0]], t=["ret", "%2"])),
            "wrong initial PC, register vectors or instruction offset")
    loop = "vm_eval_region_loop"
    for dst, index in [(0, 1), (1, 2), (5, 0), (6, 3)]:
        expect(loop, 0, [dst, "proj", index, "$10"])
    require(same(blocks[loop][0]["t"], ["jmp", [1, "%5", -1, "%0", "%1", "%2", "$1", "%4", "%6"]])
            and same(blocks[loop][1]["t"], ["br", "$11", [6], [7]])
            and same(blocks[loop][6]["t"], ["br", "%31", [8], [7]]), "wrong entry dispatch")
    for i in range(8):
        expect(loop, 1, [7+i, "copy", "^" + str(i)])
    expect(loop, 6, [29, "call", "@vm_tail_site", "$4", "%7"])
    expect(loop, 6, [30, "proj", 1, "%29"])
    expect(loop, 6, [31, "gt", "%30", 0])
    expect("vm_tail_site", 0, [3, "call", "@vm_tail_index", "%1", "%2"])
    expect("vm_tail_site", 0, [4, "lt", "%3", 0])
    expect("vm_tail_site", 1, [5, "tup", -1, 0])
    expect("vm_tail_index", 2, [4, "eq", "%3", 96])
    expect("vm_tail_index", 4, [5, "eq", "%3", 3])
    expect(loop, 7, [32, "call", "@vm_eval_one_block", "%15", "%12", "$2", "$3", "$4",
                     "$5", "$6", "$7", "$8", "%7", "%8", "%9", "%10", "%11", "$9", "%14"])
    return start["i"][2][2]


def projection(blocks, *, tco=False):
    # The full interpreter digest is pinned separately. Inspect data flow at
    # the joins between decoding, selection, arguments and execution.
    def expect(fn, pc, instruction):
        row, = [x for x in blocks[fn][pc]["i"] if x[0] == instruction[0]]
        require(same(row, instruction), ("changed loader instruction", fn, pc, row))

    expect("decode_bf_module", 20, [66, "call", "@sha256_digest", "%65"])
    expect("decode_bf_module", 22, [72, "call", "@decode_bf_payload", "%65", "%37"])
    expect("eval_export", 0, [0, "call", "@decode_bf_module", "$0"])
    expect("eval_export", 2, [5, "call", "@check_module_static", "%4"])
    expect("eval_export", 4, [13, "call", "@resolve_module_node", "%12", "$1"])
    expect("resolve_module_node", 0, [2, "map_get", "%0", "$1"])
    expect("resolve_module_node", 20, [42, "map_get", "%1", "%41"])
    expect("eval_export", 6, [24, "ne", "%23", 0])
    expect("eval_export", 10, [46, "ne", "%44", "%45"])
    expect("eval_export", 12, [57, "call", "@vals_from_json_tuple_loop", 4096,
                                "%54", "%38", "%55", "%40", "%56", "%52"])
    expect("eval_export", 14, [69, "call", "@vm_invoke_fn", "%65", "%66", "%64",
                                "%22", "%67", "%68", False])
    expect("vm_invoke_body", 2, [12, "proj", 6, "$3"])
    expect("vm_invoke_body", 33, [156, "proj", 3, "%12"])
    if tco:
        return tco_entry(blocks, expect)
    expect("vm_invoke_body", 36, [162, "const_str", "body"])
    expect("vm_invoke_body", 36, [163, "call", "@vm_eval_region", "%161", "%155", "$2",
                                   "$3", "%160", "%162", "$4", -2, "%154"])
    expect("vm_invoke_body", 40, [170, "proj", 2, "%12"])
    expect("vm_invoke_body", 42, [179, "const_str", "post"])
    expect("vm_invoke_body", 42, [181, "call", "@vm_eval_region", "%178", "%177", "$2",
                                   "$3", "%174", "%179", "$4", "%166", "%180"])
    jump = blocks["vm_eval_region_loop"][0]["t"]
    require(same(jump, ["jmp", [1, 0, -1, "%0", "%1", "%2", "$1", "%4"]]), "wrong start")
    expect("vm_eval_region_loop", 1, [5, "copy", "^0"])
    expect("vm_eval_region_loop", 1, [13, "call", "@vm_eval_one_block", "%12", "%10", "$2",
                                       "$3", "$4", "$5", "$6", "$7", "$8", "%5", "%6", "%7",
                                       "%8", "%9", "$9"])
    return jump[1][1]


def start_pc(program, *, tco=False):
    blocks = {f["bind"]: f["body"]["b"] for f in program["declarations"] if f["k"] == "fn"}
    pc = projection(blocks, tco=tco)
    controls = [
        (blocks["vm_eval_region_loop"][0]["t"][1], 1, 1),
        (blocks["vm_eval_region_loop"][0]["t"][1], 1, False),
        (blocks["resolve_module_node"][20]["i"][-1], 2, "%0"),
    ]
    if tco:
        controls.extend([
            (blocks["vm_post"][4]["i"][-1], -2, -2),
            (blocks["vm_start"][0]["i"][2], 2, 1),
            (blocks["vm_start"][0]["i"][2], 2, False),
            (blocks["vm_start"][0]["i"][2], 5, 1),
            (blocks["vm_eval_region_loop"][6]["t"], 3, [8]),
            (blocks["vm_tail_index"][2]["i"][-1], -1, 32),
            (blocks["vm_finish"][0]["i"][-2], 2, 1),
        ])
    else:
        controls.append((blocks["vm_invoke_body"][42]["i"][-1], -2, -2))
    for row, slot, mutant in controls:
        original, row[slot] = row[slot], mutant
        try:
            projection(blocks, tco=tco)
        except AssertionError:
            pass
        else:
            raise AssertionError("unnoticed VM entry mutation")
        finally:
            row[slot] = original
    return pc


def negative(command, guest, root, module):
    before, after, code, pin = NEGATIVES[module]
    source = SOURCE / (module + ".bfc")
    text = source.read_text()
    require(digest(source) == PIN[module][1] and text.count(before) == 1, module)
    changed = root / ("post-" + module + ".bfc")
    changed.write_text(text.replace(before, after))
    image = changed.with_suffix(".bf")
    report = command("build-total", changed, image, refuse=True)
    diag, = report["diagnostics"]
    require(not image.exists() and report["success"] is False and not report.get("total_proven")
            and "proof_scope" not in report and diag["code"] == code and diag["severity"] == "error"
            and diag["alias"] == PIN[module][0] and diag["coord"]["region"] == "post", report)
    raw = command("self-build", changed, image, "--compiler", guest, "--cross-check")
    data = image.read_bytes()
    require(raw["success"] is raw["cross_checked"] is True and raw["source_sha256"] == digest(changed)
            and raw["compiler_sha256"] == digest(guest) and raw["sha256"] == digest(image) == pin
            and sha256(data[48:]).digest() == data[16:48], raw)
    return data


def replay(run, vm, pid, target, changed):
    requests = [dict(id=0, method="load", params=dict(path=str(vm)))]
    checks = []

    def call(data, code, alias="choose", args=(-1, 10)):
        params = dict(alias="eval_export", args=[dict(bytes=data.hex()), dict(str=alias),
                      dict(str=json.dumps(args)), dict(bool=False), dict(bool=False),
                      dict(i64=2000000), dict(i64=1000)])
        requests.append(dict(id=len(requests), method="call_export", params=params))
        checks.append((code, alias))

    call(target, "ok")
    call(changed["sentinel"], "E_POSTCONDITION")
    call(changed["checker"], "E_POSTCONDITION", "admit", (0, -1, 1, 0))
    call(target, "E_ARITY", args=(1,))
    call(target, "E_QUERY_TARGET", "admit")
    for index, value in [(200, 1), (201, 0), (105, 89), (162, 4), (181, 1), (234, 0), (270, 0)]:
        damaged = bytearray(target)
        require(damaged[index] != value, index)
        damaged[index] = value
        # First reject a stale checksum. Then recompute only the transport
        # checksum so the production loader reaches the malformed payload.
        if index == 162:
            call(damaged, "E_MODULE_INTEGRITY")
        damaged[16:48] = sha256(damaged[48:]).digest()
        call(damaged, "E_NODE_HASH_MISMATCH" if index in (162, 181) else "E_MODULE_DECODE")

    data = "".join(json.dumps(q) + "\n" for q in requests)
    rows = [json.loads(line) for line in run("serve", data=data).splitlines()]
    require(same([r["id"] for r in rows], list(range(len(requests))))
            and all(r["ok"] is True and not r.get("omitted") and not r["result"].get("omitted") for r in rows)
            and rows[0]["result"]["program_id"] == pid and rows[0]["result"]["total_proven"] is False,
            "wrong VM load or replay")
    for (code, alias), row in zip(checks, rows[1:]):
        result = row["result"]["value"]
        if code == "ok":
            require(same(result, dict(tag=1, val=dict(tuple=["10", "", 3, 6]))), result)
            continue
        require(same(result["tag"], 0), result)
        if code == "E_ARITY":
            require(result["val"].startswith("E_ARITY:"), result)
            continue
        diag = json.loads(result["val"])
        require(diag["code"] == code and diag["severity"] == "error", result)
        if code == "E_POSTCONDITION":
            require(diag["alias"] == alias and diag["coord"]["region"] == "post"
                    and same(diag["details"]["result"], 10 if alias == "choose" else 1), result)
    return [code for code, _ in checks]


def kernel(root, pc, changed):
    def lean(*args):
        p = subprocess.run(["lean", "+" + VERSION, "-R", root, *args], cwd=root,
                           env=dict(os.environ, LEAN_PATH=str(root)), text=True, timeout=180,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        require(p.returncode == 0 and "sorry" not in p.stdout, (args, p.stdout[:1800]))
        return p.stdout

    # The caller owns a fresh temporary directory. When the base replay
    # did not request an object, emit one for the imported declarations.
    if not (root / "Loaded.olean").exists():
        lean("-o", "Loaded.olean", "Loaded.lean")
    source = PROOF.read_text().replace("VM_START_PC", str(pc))
    for key, module in [("VM_CHANGED_TARGET", "sentinel"), ("VM_CHANGED_RULE", "checker")]:
        source = source.replace(key, str(list(changed[module])))
    names = ["Loader." + key for key in CLAIMS]
    check_file = root / "VMLoader.lean"
    check_file.write_text(source + "".join("#print axioms " + n + "\n" for n in names))
    output = lean("-o", "VMLoader.olean", "VMLoader.lean")
    claims = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                        output, re.M)
    require(sorted(n for n, _ in claims) == sorted(names), output)
    for name, deps in claims:
        require(set(deps.split(", ")) <= {"", "propext", "Classical.choice", "Quot.sound"}, (name, deps))
    return dict(test_sha256=digest(check_file), axioms=dict(claims), version=VERSION)


def check(cli, guest, root, report, *, vm_232=None):
    """Call immediately after guarantee_loaded.exercise in its private temporary root."""
    vm, target = root / "vm.bf", root / "sentinel.bf"
    files = [cli, guest, Path(__file__), PROOF, vm, target, root / "checker.bf", root / "Loaded.lean"]
    tco = vm_232 is not None
    if tco:
        profile = base.tail_profile(digest(vm_232))
        name = "2.3.2-call-free" if profile is base.VM_232 else "node-call-free"
        require(report["vm"].get("profile") == name and
                report["vm"]["source_sha256"] == digest(vm_232) == profile["source"] and
                report["vm"]["original_sha256"] == profile["original"] and
                report["vm"]["swapped_sha256"] == profile["swapped"] and
                report["vm"]["corrupt_sha256"] == profile["boxed"], "wrong tail profile")
    else:
        require("profile" not in report["vm"] and report["vm"]["original_sha256"] ==
                "1a554d1fbf21597400e73e2459cf5cbab8dc7e05921b3c4d552399651d1b70db", "wrong 2.3.1 profile")
    pins = [digest(f) for f in files]
    require(pins[:2] == [report["cli_sha256"], report["compiler_sha256"]]
            and pins[4] == report["vm"]["original_sha256"]
            and pins[5:7] == [PIN[m][2] for m in ("sentinel", "checker")]
            and pins[-1] == report["kernel"]["test_sha256"]
            and report["kernel"]["version"] == VERSION, "changed inputs after loaded replay")

    def run(*args, data="", refuse=False):
        p = subprocess.run([cli, *args], cwd=root, env=dict(os.environ, BAIFAI_COMPILER=str(guest)),
                           input=data, capture_output=True, text=True, timeout=90)
        require(p.returncode == int(refuse), (args, p.stdout[:500], p.stderr[:500]))
        return p.stdout

    def command(*args, refuse=False):
        row = json.loads(run(*args, "--full", "--json", refuse=refuse))
        require(not row.get("omitted") and "overruled_proof" not in row
                and all("overruled_proof" not in d.get("details", {}) for d in row.get("diagnostics", [])),
                "incomplete or overruled evidence")
        return row

    program = command("inspect", vm, "--source")
    pc = start_pc(program, tco=tco)
    changed = {s: negative(command, guest, root, s) for s in NEGATIVES}
    results = replay(run, vm, command("inspect", vm)["program_id"], target.read_bytes(), changed)
    proof = kernel(root, pc, changed)
    require(pins == [digest(f) for f in files]
            and all((root / ("post-" + s + ".bf")).read_bytes() == b for s, b in changed.items()),
            "input changed during loader checks")
    return dict(harness_sha256=pins[2], template_sha256=pins[3], base_sha256=pins[-1],
                vm_sha256=pins[4], start_pc=pc, vm_cases=results, kernel=proof,
                controls_sha256={s: sha256(b).hexdigest() for s, b in changed.items()},
                proven="two_single_node_integer_entry_and_result_contracts",
                vm_refinement="unproven", native_refinement="unproven")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        require(len(sys.argv) == 4 or (len(sys.argv) == 6 and sys.argv[4] in base.TAIL_PROFILES),
                "expected CLI GUEST MODEL [--vm-2.3.2|--vm-node SOURCE]")
        cli, guest, model = (Path(x).resolve() for x in sys.argv[1:4])
        source = Path(sys.argv[5]).resolve() if len(sys.argv) == 6 else None
        if source:
            require(digest(source) == base.TAIL_PROFILES[sys.argv[4]]["source"], "wrong profile")
        root = Path(tmp).resolve()
        report = base.exercise(cli, guest, model, root, vm_232=source)
        print(json.dumps(dict(loaded=report, loader=check(cli, guest, root, report, vm_232=source)), sort_keys=True))
