"""Force actual guest strict builds, including bad back edges missed by finite examples."""
from pathlib import Path
from copy import deepcopy
import json
import os
import subprocess

from guarantees import digest, require, scope
from self_proof_rank import check_rank

COUNT = Path(__file__).resolve().parents[1] / "verification/count.bfc"


def check_helpers(run, cli, guest, root, expected, lean):
    # These contracts belong to the verifier, outside the core compiler.
    # Require the stage used by make zero, and keep every missing result visible.
    verifier = cli.parent / "2/verifier.bf"
    identity = digest(verifier)
    require(identity == digest(cli.parent / "1/verifier.bf"), "verifier stages disagree")
    src, raw, strict = (root / ("rank-helpers" + ext) for ext in (".bfc", ".bf", ".strict.bf"))
    imports = " ".join("@" + name for name in sorted(expected))
    src.write_text(f'!bf2 ranking\n!use "verifier.bf" ({imports})\n')
    assembled = run("assemble", src, raw, "--link", verifier)
    module = run("inspect", raw)
    nodes = [n for n in module["declarations"] if n.get("bind", "").startswith("rank_")]
    require(assembled["success"] and not assembled["diagnostics"] and not module["partial"]
            and assembled["guest"]["compiler_sha256"] == digest(guest)
            and assembled["guest"]["cross_checked"] and assembled["guest"]["sha256"] == digest(raw)
            and module["program_id"] == assembled["program_id"]
            and len(nodes) == len(expected) > 0 and {n["bind"]: n["node_id"] for n in nodes} == expected
            and all(n["k"] == "fn" and n["eff"] == [] and "post" in n and "pre" not in n
                    and module["aliases"][n["bind"]] == "#" + n["node_id"] for n in nodes),
            "changed verifier contract or missing rank helper")
    verdict = run("build-total", src, strict, "--link", verifier, refuse=True)
    errors = verdict["diagnostics"]
    require(not verdict["success"] and not verdict.get("total_proven") and not strict.exists()
            and "proof_scope" not in verdict and len(errors) == len(expected)
            and {e["alias"] for e in errors} == set(expected)
            and all(e["code"] == "E_TOTAL_UNPROVEN" and e["details"]["obligation"] == "form"
                    and "overruled_proof" not in e["details"] for e in errors)
            and digest(verifier) == identity, "review changed verifier proof obligations")
    # Ill-shaped instructions are representable in RankDefs even though a
    # well-formed compiler module cannot supply them. Require the full result
    # for the helper itself, including the refusal of surplus operands.
    shapes = COUNT.with_name("rank-arguments.bfc")
    image = root / "rank-arguments.bf"
    built = run("assemble", shapes, image, "--link", verifier)
    executed = run("run", image, "--no-cache")
    require(built["success"] and not built["diagnostics"] and built["guest"]["cross_checked"]
            and built["guest"]["compiler_sha256"] == digest(guest) and built["guest"]["sha256"] == digest(image)
            and built["program_id"] == executed["program_id"]
            == "cbf349fcc2463ef68d92254427e41543c2836e0c443a8fcc8f838b9756ffa9f9"
            and executed["success"] and executed["status"] == "complete" and not executed["diagnostics"]
            and len(executed["tests"]) == 2 and {t["name"] for t in executed["tests"]} == {"clamp_shape", "signed_shape"}
            and all(t["status"] == "passed" and t["contract_steps"] > 0 for t in executed["tests"])
            and digest(verifier) == identity, "rank helper result changed on an extra operand")
    kernel = check_rank(root, module) if lean else None
    if lean:
        require(kernel["covered"] == ["rank_arg", "rank_def", "rank_inst"]
                and kernel["program_id"] == module["program_id"], "lost rank helper result")
    return dict(verifier_sha256=identity, program_id=module["program_id"], kernel=kernel,
                arity_tests=executed["program_id"], arity_source_sha256=digest(shapes),
                status="unproven", open_results=sorted(expected))


def check_progress(cli, guest, root, helpers, lean):
    def run(*args, refuse=False):
        p = subprocess.run([cli, *args, "--json", "--full"], env=dict(os.environ, BAIFAI_COMPILER=str(guest)),
                           text=True, stdout=subprocess.PIPE, timeout=60)
        row = json.loads(p.stdout)
        require(p.returncode == int(refuse) and not row.get("omitted"), (args, p.stdout[:450]))
        return row

    positive = {}
    def prove(name, source):
        path = root / (name + ".bf")
        row = run("build-total", source, path)
        proof, = row["verification"]
        require(row["total_proven"] and row["success"] and not row["diagnostics"]
                and row["guest"]["cross_checked"] and row["proof_scope"] == scope(path, guest)
                and proof["alias"] == "count" and proof["certificate"]["status"] == "proven"
                and proof["certificate"]["solver"] == "native-total-ssa-composition", row)
        positive[name] = dict(scope=row["proof_scope"], node_id=proof["node_id"])
        return path

    image = prove("count", COUNT)
    mod = run("inspect", image)
    fn, = [x for x in mod["declarations"] if x["k"] == "fn"]
    require(fn.pop("node_id") == positive["count"]["node_id"] and "post" in fn
            and "pre" not in fn and fn.pop("cert")["verdict"] == "proven", fn)
    require(positive["count"]["node_id"] == "187f41ad1e34e02cb38375b52f1fa2fa89384542baeb904c07a4736ba4093cde",
            "review the exact counter, input and postcondition")
    controls = {}

    def trial(name, f, good=False):
        wire = root / (name + ".wire.json")
        wire.write_text(json.dumps(dict(ir_version=2, name="trial", declarations=[f])))
        if good:
            prove(name, wire)
            return
        out = root / (name + ".bf")
        res = run("build-total", wire, out, refuse=True)
        diag, = res["diagnostics"]
        details = diag["details"]
        require(res["success"] is False and not out.exists() and "proof_scope" not in res
                and diag["alias"] == "count" and diag["code"] in {"E_TOTAL_UNPROVEN", "E_COUNTEREXAMPLE"}
                and "overruled_proof" not in details, (name, res))
        controls[name] = details.get("underlying_code", diag["code"])

    # Preserve the expected result, corrupt only what the function returns.
    wrong = deepcopy(fn)
    wrong["body"]["b"][2]["t"][1] = "%2"
    trial("remaining-instead-of-index", wrong)
    require(controls["remaining-instead-of-index"] == "E_POSTCONDITION", controls)
    wrong = deepcopy(fn)
    wrong["post"]["b"][0]["i"][1][1] = "ne"
    trial("opposite-contract", wrong)
    wrong = deepcopy(fn)
    wrong["in"].append({"list":"i64"})
    wrong["post"]["b"][0]["i"][0][2] = "$1"
    trial("different-input", wrong)
    bs = deepcopy(fn)
    bs["in"] = ["bytes"]
    for region in ("body", "post"):
        bs[region]["b"][0]["i"][0][1] = "bytes_len"
    trial("byte-count", bs, True)

    # Isolate the safety rule on an unannotated copy. No credit toward results.
    plain = deepcopy(fn)
    del plain["post"]
    trial("safety-only", plain, True)
    for name, path, value in (
            ("wrong-entry", (0,"t",1,2), 0),
            ("stationary", (3,"t",1,-1), "%2"),
            ("wrong-step", (3,"i",0,-1), 2),
            ("wrapped-index", (0,"t",1,1), -1),
            ("exit-can-return", (1,"t",2), [3]),
            ("wrong-rank-bound", (3,"i",1,2), 42),
            ("wrong-guard", (1,"i",2,1), "gt"),
            ("wrong-variant", (1,"dec"), "%1")):
        bad = deepcopy(plain)
        block = bad["body"]["b"]
        for key in path[:-1]:
            block = block[key]
        block[path[-1]] = value
        if name == "exit-can-return":
            # Keep both destinations reachable. The would-be exit forks to a latch.
            bad["body"]["b"][1]["t"][2] = [4]
            bad["body"]["b"].append(dict(p=[], i=[], t=["br", "%3", [3], [2]]))
        trial(name, bad)

    # The second latch is hidden behind a length that small tests miss.
    # A proof needs both latches even if a VM example never takes the first.
    split = deepcopy(plain)
    blocks = split["body"]["b"]
    blocks[3]["i"].append([6,"eq","%0",1117])
    blocks[3]["t"] = ["br","%6",[1,"%4","%5"],[1,"%4","%5"]]
    trial("two-latches", split, True)
    blocks[3]["t"][2][-1] = "%2"
    trial("rare-stall", split)
    require(controls["rare-stall"] == "E_TOTAL_UNPROVEN", controls)
    # The argument called ^0 in a successor is not the header's ^0. If an
    # unsound step slips through, the VM check must never be its only defense.
    bad = deepcopy(plain)
    bad["body"]["b"] = [
        dict(p=[], i=[[0, "list_len", "$0"]], t=["jmp", [1, "%0"]]),
        dict(p=["i64"], loop=True, dec="^0", i=[[1,"le","^0",0]], t=["br","%1",[2],[3,100]]),
        dict(p=[], i=[], t=["ret",0]),
        dict(p=["i64"], i=[[2,"wsub","^0",1]], t=["jmp",[1,"%2"]])]
    trial("unrelated-block-argument", bad)
    return dict(positive=positive, refusals=controls, source_sha256=digest(COUNT),
                checker=check_helpers(run, cli, guest, root, helpers, lean),
                harness_sha256=digest(Path(__file__)))
