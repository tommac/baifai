"""Separate v2.3.2 proof of postcheck retention. No credit from the older VM."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from copy import deepcopy

import relay_execution
import tail_chain
import tail_cost
import tail_nested
import tail_turn
import result_vm
import result_forward
import next_vm
import tail_loaded
import vm_invocation as old
from guarantee_loaded import VERSION, digest, require, same
from vm_registers import COMPILER

SOURCE = "fcac1c54b523c6a5be91dbe98711fb010c15e543c758f2102a3b159e89feaa34"
IMAGE = "8d8e857feb6d0208aca72cbeeda48d5cb07b154b2f94ff0d9b9364f89b56b828"
CLAIMS = ["elisionExact", "postExact", "saved", "droppedIdentity", "everyReturn",
          "failed", "unwindPrefix", "returnOrder", "savedOrder",
          "chargeExact", "finishExact", "resumeExact", "chargeFailure", "overBudget", "stackResult"]
PROOF = Path(__file__).with_suffix(".lean")


def render(fs):
    old.depth_setter(fs)
    skip = old.graph(fs["vm_elide_post"], {},
        {"$0": {0: "library", 1: "cfg"}, "%0": {2: "trust"}, "%2": {5: "id"},
         "$1": {0: "key"}, "%5": {0: "id"}}, old.CALLS, [62, 14], "bool", 4,
        "canSkip (e : Sem) (a0 : Context) (a1 : Node) : Bool")
    post = old.graph(fs["vm_post"], {},
        {"$3": {6: "regions"}, "%0": {2: "ensures"}, "$1": {5: "depth"}, "%24": {0: "arena"}},
        {**old.CALLS, "@vm_elide_post": "canSkip e"}, ["i64", 97, 62, 14, 0, "i64"], 187, 13,
        "postImpl (e : Sem) (a0 : W) (a1 : Store) (a2 : Context) (a3 : Node) (a4 : Args) (a5 : W) : Reply")
    # Match the callee, caller, optional post, detailed flag, branch polarity
    # and exact continuation captured on transfer. Arithmetic and unwind are
    # outside the projection.
    blocks = fs["vm_turn"]["body"]["b"]
    require(same(blocks[0]["i"][:3], [[0,"proj",0,"$1"],[1,"proj",1,"%0"],[2,"proj",2,"%0"]])
            and same(blocks[3]["i"][1], [11,"call","@vm_elide_post","%1","%2"])
            and same(blocks[7]["i"][8:15], [[33,"not","%11"],[34,"proj",6,"%2"],[35,"proj",2,"%34"],
                [36,"inj",0,89,None],[37,"ne","%35","%36"],[38,"and","%33","%37"],[39,"or","$2","%38"]])
            and same(blocks[9]["t"], ["br","%39",[10],[11]])
            and same(blocks[10]["i"][2:5], [[49,"tup","%1","%2","%26","%27","%48"],
                [50,"list_push","%47","%49"],[51,"tup","%46","%50",0]]), "unreviewed tail guard")
    # Pin every parameter, loop measure, call, failure edge and return.
    require(same(fs["vm_unwind"]["body"]["b"], [
        {"i":[[0,"list_len","$1"]],"p":[],"t":["jmp",[1,"%0","$2"]]},
        {"dec":"^0","i":[[1,"copy","^0"],[2,"copy","^1"],[3,"le","%1",0]],"loop":True,"p":["i64",187],"t":["br","%3",[2],[3]]},
        {"i":[],"p":[],"t":["ret","%2"]},
        {"i":[],"p":[],"t":["match","%2",[[4],[5]]]},
        {"i":[],"p":[108],"t":["ret","%2"]},
        {"i":[[4,"wsub","%1",1],[5,"list_get","$1","%4"],[6,"copy","^0"]],"p":[69],"t":["match","%5",[[6],[7]]]},
        {"i":[[7,"call","@vm_missing_return","%6"]],"p":["unit"],"t":["ret","%7"]},
        {"i":[[8,"wsub","$0",1],[9,"call","@vm_resume","%8","^0","%6"]],"p":[214],"t":["jmp",[1,"%4","%9"]]}]), "unreviewed unwind")
    guard = """def retain (e : Sem) (p : Pending) :=
  p.detailed || (!canSkip e p.ctx p.node && hasPost p)"""
    charge = old.graph(fs["vm_charge"], {}, {}, {**old.CALLS, "@vm_fast_budget":"t.budget",
        "@vm_add_steps":"t.add"}, [141, "i64", 187], 187, 9,
        "chargeImpl (t : Runtime) (a0 : Config) (a1 : W) (a2 : Reply) : Reply")
    finish = old.graph(fs["vm_finish"], {}, {"$1":{1:"cfg"}, "%6":{3:"trace"}},
        {**old.CALLS, "@vm_depth":"t.depth", "@vm_post":"postImpl e"}, ["i64",62,14,0,69], 187, 6,
        "finishImpl (e : Sem) (t : Runtime) (a0 : W) (a1 : Context) (a2 : Node) (a3 : Args) (a4 : Done) : Reply")
    resume = old.graph(fs["vm_resume"], {},
        {"$1": {0:"ctx",1:"node",2:"entry",3:"index",4:"debt"}, "%0":{1:"cfg",4:"rest"},
         "%1":{0:"key"}, "%2":{1:"args",3:"params",4:"slots",5:"pc"}, "%6":{4:"id"}, "%8":{0:"id"}},
        {**old.CALLS, "@vm_blocks":"t.blocks", "@get_block":"t.instructions", "@get_inst":"t.destination",
         "@regs_write":"t.write", "map_get":"t.lookup", "@vm_eval_region_loop":"t.loop",
         "@vm_plain_region":"t.plain", "@vm_charge":"chargeImpl t", "@vm_finish":"finishImpl e t"},
        ["i64",214,69], 187, 5, "resumeImpl (e : Sem) (t : Runtime) (a0 : W) (a1 : Saved) (a2 : Done) : Reply")
    template = old.SPEC.read_text()
    common = template.split("-- PROJECTED_EQUATIONS")[0]
    common += "def leave " + template.split("def leave ")[1].split("def bodySpec")[0]
    common += "def bypass " + template.split("def bypass ")[1].split("def invokeSpec")[0]
    proof = PROOF.read_text().replace("-- RESUME_EQUATIONS", "\n".join([charge,finish,resume]))
    return common + proof.replace("-- TAIL_EQUATIONS", skip+"\n"+post).replace("-- TAIL_GUARD", guard)


def check(fs, root):
    f = root / "TailPost.lean"
    f.write_text(render(fs))
    original = digest(f)
    p = subprocess.run(["lean", "+" + VERSION, "-j1", "-R", root, f], cwd=root,
                       env=dict(os.environ, LEAN_PATH=str(root)), text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)
    require(p.returncode == 0 and "sorry" not in p.stdout, p.stdout[:1800])
    rows = re.findall(r"^'Invocation\.([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                      p.stdout, re.M)
    require([x for x, _ in rows] == CLAIMS and
            all(set(deps.split(", ")) <= {"", "propext", "Classical.choice", "Quot.sound"} for _, deps in rows),
            p.stdout)
    mutations = [(7, 8, 2, "%10"), (7, 10, 2, 1), (7, 13, 1, "or"), (7, 14, 2, False), (10, 3, 3, "%48")]
    for pc, i, col, changed in mutations:
        bad = {**fs, "vm_turn": deepcopy(fs["vm_turn"])}
        bad["vm_turn"]["body"]["b"][pc]["i"][i][col] = changed
        try:
            render(bad)
        except AssertionError as err:
            require(str(err) == "unreviewed tail guard", err)
        else:
            raise AssertionError("accepted altered continuation")
    changes = [(1,"t",2,[3]), (4,"t",1,"%1"), (5,"i",0,[4,"wadd","%1",1]),
               (5,"i",1,[5,"list_get","$1",0]), (7,"i",1,[9,"call","@vm_resume","$0","^0","%6"]),
               (7,"t",1,[1,"%4","%2"])]
    for pc, key, idx, changed in changes:
        bad = {**fs, "vm_unwind": deepcopy(fs["vm_unwind"])}
        bad["vm_unwind"]["body"]["b"][pc][key][idx] = changed
        try:
            render(bad)
        except AssertionError as err:
            require(str(err) == "unreviewed unwind", err)
        else:
            raise AssertionError("accepted altered unwind")
    # Change one well-typed instruction, then insist on the kernel refusing
    # the associated equality. A timeout or frontend error grants nothing.
    substitutions = [
        ("vm_charge", 4, 3, 1, "ge", "chargeExact"),
        ("vm_finish", 0, 3, -1, "%0", "finishExact"),
        ("vm_resume", 0, 13, -1, "%3", "resumeExact"),
        ("vm_resume", 0, 14, 1, "wsub", "resumeExact"),
        ("vm_resume", 4, 6, 4, "%32", "resumeExact")]
    for name, pc, idx, col, value, thm in substitutions:
        bad = {**fs, name: deepcopy(fs[name])}
        bad[name]["body"]["b"][pc]["i"][idx][col] = value
        code = render(bad)
        wrong = root / "WrongReturn.lean"
        wrong.write_text(code)
        start = code[:code.index("theorem " + thm + " ")].count("\n") + 1
        stop = code[:code.index("\ntheorem ", code.index("theorem " + thm + " "))].count("\n") + 2
        run = subprocess.run(["lean", "+" + VERSION, "-j1", "-R", root, wrong], cwd=root,
                             env=dict(os.environ, LEAN_PATH=str(root)), text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)
        error = re.search(r"WrongReturn[.]lean:(\d+):\d+: error[^:]*: ([^\n]*)", run.stdout)
        require(run.returncode == 1 and error and start <= int(error[1]) < stop
                and "Tactic `rfl` failed" in error[2], (name, thm, run.stdout[:520]))
    require(digest(f) == original, "tail equations changed during check")
    chain = tail_chain.check(fs, root, original, CLAIMS)
    cost = tail_cost.check(fs, root, chain["kernel_sha256"])
    nested = tail_nested.check(fs, root, cost["kernel_sha256"])
    progress = tail_turn.check(fs, root, nested["kernel_sha256"])
    call_emit = result_vm.check(fs, root, progress)
    return dict(kernel_sha256=original, axioms=dict(rows), chain=chain,
                cost=cost, nested=nested, progress=progress, call_emit=call_emit,
                rejected=len(mutations) + len(changes) + len(substitutions))


def test(cli, compiler, source):
    paths = [cli, compiler, source, Path(__file__), PROOF, old.SPEC, Path(old.__file__),
             Path(tail_chain.__file__), tail_chain.TEMPLATE, tail_chain.CLOCK]
    paths.extend(tail_turn.inputs())
    paths.extend(result_vm.inputs())
    paths.extend(result_forward.inputs())
    paths.extend(next_vm.inputs())
    paths.extend([Path(relay_execution.__file__),relay_execution.TEMPLATE])
    paths.extend([Path(tail_loaded.__file__),tail_loaded.TEMPLATE,tail_loaded.FIXTURE,tail_loaded.STRICT])
    pins = list(map(digest, paths))
    require(pins[1:3] == [COMPILER, SOURCE], "wrong tail-call source or compiler")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        def command(*args):
            row = json.loads(subprocess.check_output([cli, *args, "--full", "--json"],
                             env=dict(os.environ, BAIFAI_COMPILER=str(compiler)), cwd=root, timeout=120))
            require(not row.get("omitted") and not row.get("diagnostics"), "incomplete VM evidence")
            return row
        image = root / "vm_host.bf"
        built = command("self-build", source, image, "--compiler", compiler, "--cross-check")
        require(built["success"] is built["cross_checked"] is True and not built["partial"]
                and built["sha256"] == digest(image) == IMAGE and built["compiler_sha256"] == COMPILER
                and built["source_sha256"] == SOURCE, "wrong rebuilt interpreter")
        program = command("inspect", image, "--source")
        checked = check({f["bind"]: f for f in program["declarations"] if f["k"] == "fn"}, root)
        checked["call_emit_guest"] = result_forward.check(cli, compiler, image, root, checked["call_emit"])
        checked["call_emit_region"] = next_vm.check(root, checked["call_emit_guest"])
        checked["loaded"] = tail_loaded.test(cli, compiler, image, root)
        checked["relay"] = relay_execution.check(cli, compiler, image, root)
        require(list(map(digest, paths)) == pins and digest(image) == IMAGE, "changed inputs")
    return dict(vm_sha256=IMAGE, compiler_sha256=COMPILER, proof=checked,
                scope="export and nested call accounting in the control projection plus finite loaded replays",
                full_tail_transfer="unproven", complete_vm_refinement="unproven")


if __name__ == "__main__":
    print(json.dumps(test(*(Path(p).resolve() for p in sys.argv[1:])), sort_keys=True))
