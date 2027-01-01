"""Replay signed progress, outcome selection and detailed restart on the tail-call image."""
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import subprocess

from guarantee_loaded import VERSION, digest, require, same
import vm_invocation as old

TEMPLATE = Path(__file__).with_suffix(".lean")
CLOCK = TEMPLATE.with_name("tail_clock.lean")
CLAIMS = ["bodyExact232", "checkedEntry", "recursiveEntry", "restartExact", "doubleRetry", "depthGuard", "invokeExact", "finishExact232",
          "resumeStack", "progress", "chainExact", "stalled", "finishPath", "replayOnlyFailure"]


def fields(n):
    return {i: ".".join(["2"] * i + (["1"] if i < n - 1 else [])) for i in range(n)}


def project(fs):
    context = fields(8)
    call = fields(6)
    stack = fields(3)
    invoke = old.graph(fs["vm_invoke_fn"], {}, {"$2": context, "%0": {3: "trace", 5: "limit"}},
        {**old.CALLS, "@vm_chain":"runner", "@vm_depth":"depth", "@vm_detailed_start":"restartImpl",
         "@vm_detailed":"reportImpl"}, ["i64",97,62,14,0,78,"bool"], 187, 7,
        "invokeImpl232 (runner : Runner) (a0 : W) (a1 : Store) (a2 : Ctx) (a3 : Node) (a4 : Args) "
        "(a5 : Measure) (a6 : Bool) : Reply")
    detail = old.graph(fs["vm_detailed"], {}, {}, old.CALLS, [202,97], 187, 4,
        "reportImpl (a0 : Retry) (a1 : Store) : Reply")
    restart = old.graph(fs["vm_detailed_start"], {}, {"$0":stack,"%0":call,"%1":context},
        old.CALLS, [201], 201, 1, "restartImpl (a0 : Calls) : Calls")
    finish = old.graph(fs["vm_complete"], {0:(3,"Reply")},
        {"$1":stack,"$3":stack,"%0":call,"%1":context,"%2":call,"%3":context},
        {**old.CALLS, "@vm_charge":"chargeImpl t", "@vm_unwind":"ret"},
        ["i64",201,187,201], 202, 10,
        "completeImpl (t : Runtime) (ret : Returner) (a0 : W) (a1 : Calls) (a2 : Reply) (a3 : Calls) : Retry")
    return "\n".join([restart, detail, invoke, finish])


def render(fs, prelude):
    # Independently reviewed data for the loop, counters and arithmetic.
    # Preserve argument order, signed opcodes, jump targets and loop measure.
    for fn, expected in SHAPES.items():
        require(same([fs[fn][k] for k in ("in","out","eff","body")], expected), fn)
    prefix = prelude
    shared = old.SPEC.read_text()
    specs = "def enter " + shared.split("def enter ")[1].split("def leave ")[0]
    entry = old.graph(fs["vm_invoke_body"], {2:(14,"Reply"),16:(31,"Rank"),33:(36,"Blocks")},
        {**old.FIELDS[0], "$2":{4:"rest"}, "$3":{0:"key",6:"regions"}},
        {**old.CALLS, "@vm_start":"emptyState", "map_get":"d.lookup", "@vm_eval_region_loop":"d.loop"},
        ["i64",97,62,14,0,78,"bool"], 209, 40,
        "bodyEntry (e : Sem) (d : Dispatch) (a0 : W) (a1 : Store) (a2 : Context) (a3 : Node) "
        "(a4 : Args) (a5 : Measure) (a6 : Bool) : BodyReply")
    proof = TEMPLATE.read_text().replace("-- CONTROL", project(fs))
    proof = proof.replace("-- ENTRY_EQUATIONS", specs + "\n" + entry)
    return CLOCK.read_text() + "\n" + prefix + "\n" + proof + "".join(
        "#print axioms ChainReplay." + name + "\n" for name in CLAIMS)


SHAPES = {
    "vm_start": [[],208,[],{"b":[{"i":[[0,"list_of","i64"],[1,"list_of","i64"],
        [2,"tup",0,"%0","%1",0]],"p":[],"t":["ret","%2"]}]}],
    "vm_chain": [["i64",201,"bool"],202,[],{"b":[{"i":[[0,"call","@vm_left","$1"]],"p":[],"t":["jmp",[1,"$1","%0"]]},
        {"dec":"^1","i":[[1,"copy","^0"],[2,"wsub","$0",1],[3,"call","@vm_turn","%2","%1","$2"]],"loop":True,"p":[201,"i64"],"t":["match","%3",[[2],[3]]]},
        {"i":[[4,"call","@vm_complete","%2","%1","^0","$1"]],"p":[187],"t":["ret","%4"]},
        {"i":[[5,"call","@vm_left","^0"]],"p":[201],"t":["jmp",[1,"^0","%5"]]}]}],
    "vm_depth": [[62],"i64",[],{"b":[{"i":[[0,"proj",5,"$0"],[1,"list_len","%0"],[2,"proj",6,"$0"],[3,"wadd","%1","%2"]],"p":[],"t":["ret","%3"]}]}],
    "vm_left": [[201],"i64",[],{"b":[{"i":[[0,"proj",0,"$0"],[1,"proj",1,"%0"],[2,"proj",1,"%1"],[3,"proj",0,"%0"],[4,"call","@vm_rem_ticks","%2","%3"]],"p":[],"t":["ret","%4"]}]}],
    "vm_step_cap": [[141],"i64",[],{"b":[{"i":[[0,"proj",4,"$0"],[1,"lt","%0",0]],"p":[],"t":["br","%1",[1],[2]]},
        {"i":[],"p":[],"t":["jmp",[6,0]]},
        {"i":[[2,"gt","%0",200000000000000000]],"p":[],"t":["br","%2",[3],[4]]},
        {"i":[],"p":[],"t":["jmp",[5,200000000000000000]]},
        {"i":[],"p":[],"t":["jmp",[5,"%0"]]},
        {"i":[[3,"copy","^0"]],"p":["i64"],"t":["jmp",[6,"%3"]]},
        {"i":[[4,"copy","^0"]],"p":["i64"],"t":["ret","%4"]}]}],
    "vm_contract_cap": [[141],"i64",[],{"b":[{"i":[[0,"call","@vm_step_cap","$0"],[1,"wmul","%0",8],[2,"lt","%1",500000]],"p":[],"t":["br","%2",[1],[2]]},
        {"i":[],"p":[],"t":["jmp",[3,500000]]},
        {"i":[],"p":[],"t":["jmp",[3,"%1"]]},
        {"i":[[3,"copy","^0"]],"p":["i64"],"t":["ret","%3"]}]}],
    "vm_rem_ticks": [[141,97],"i64",[],{"b":[{"i":[[0,"call","@vm_step_cap","$0"],[1,"call","@vm_contract_cap","$0"],[2,"wadd","%0","%1"],[3,"wadd","%2",4],[4,"proj",3,"$1"],[5,"proj",4,"$1"],[6,"wadd","%4","%5"],[7,"wsub","%3","%6"],[8,"call","@pos_or0","%7"]],"p":[],"t":["ret","%8"]}]}],
    "pos_or0": [["i64"],"i64",[],{"b":[{"i":[[0,"lt","$0",0]],"p":[],"t":["br","%0",[1],[2]]},
        {"i":[],"p":[],"t":["jmp",[3,0]]},
        {"i":[],"p":[],"t":["jmp",[3,"$0"]]},
        {"i":[[1,"copy","^0"]],"p":["i64"],"t":["ret","%1"]}]}],
}

CLOCK_CLAIMS = ["stepExact", "scaleExact", "contractExact", "intermediates",
                "remExact", "remBounds", "strictDecrease", "charge"]


def check(fs, root, previous, previous_claims):
    """Use the same inspected VM as the signed unwind proof."""
    paths = [Path(__file__), TEMPLATE, CLOCK]
    pins = list(map(digest, paths))
    require(digest(root / "TailPost.lean") == previous, "post equations changed")
    path = root / "Chain.lean"
    prelude = (root / "TailPost.lean").read_text()
    code = render(fs, prelude)
    path.write_text(code)
    before = digest(path)

    def compile_lean(f):
        return subprocess.run(["lean", "+" + VERSION, "-j1", "-R", root, f], cwd=root,
                              env=dict(os.environ, LEAN_PATH=str(root)), text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)

    p = compile_lean(path)
    require(p.returncode == 0 and "sorry" not in p.stdout, p.stdout[:1200])
    rows = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                      p.stdout, re.M)
    expected = (["Clock." + n for n in CLOCK_CLAIMS] + ["Invocation." + n for n in previous_claims] +
                ["ChainReplay." + n for n in CLAIMS])
    require([name for name, _ in rows] == expected and
            all(set(a.split(", ")) <= {"","propext","Classical.choice","Quot.sound"} for _, a in rows),
            p.stdout[:1600])

    def change(fn, b, i, j, value):
        altered = {**fs, fn: deepcopy(fs[fn])}
        altered[fn]["body"]["b"][b]["i"][i][j] = value
        return altered

    shapes = [("vm_start",0,2,2,1), ("vm_chain",0,0,3,"$0"), ("vm_depth",0,3,1,"wsub"), ("vm_left",0,3,2,1),
              ("vm_step_cap",2,0,3,0), ("vm_contract_cap",0,1,3,7),
              ("vm_rem_ticks",0,5,2,3), ("pos_or0",0,0,1,"gt")]
    for fn, b, i, col, value in shapes:
        try:
            render(change(fn, b, i, col, value), prelude)
        except AssertionError as error:
            require(str(error) == fn, error)
        else:
            raise AssertionError(("accepted changed counter", fn))

    altered = [("vm_invoke_body",0,0,3,15,"bodyExact232"),
               ("vm_invoke_body",22,5,1,"le","bodyExact232"),
               ("vm_invoke_body",24,0,1,"gt","bodyExact232"),
               ("vm_invoke_body",38,4,-1,False,"bodyExact232"),
               ("vm_invoke_fn",0,2,3,15,"depthGuard"),
               ("vm_invoke_fn",4,3,5,False,"invokeExact"),
               ("vm_detailed_start",0,9,-1,False,"restartExact"),
               ("vm_complete",0,2,3,"$1","finishExact232"),
               ("vm_complete",4,3,1,"ge","finishExact232")]
    for fn, b, i, j, value, claim in altered:
        bad = render(change(fn,b,i,j,value), prelude)
        wrong = root / "BadChain.lean"
        wrong.write_text(bad)
        q = compile_lean(wrong)
        first = bad.index("theorem " + claim + " ")
        line = bad[:first].count("\n") + 1
        stop = bad[:bad.index("\n\n", first)].count("\n") + 2
        error = re.search(r"BadChain[.]lean:(\d+):\d+: error[^:]*: ([^\n]*)", q.stdout)
        require(q.returncode == 1 and error and line <= int(error[1]) < stop and
                any(x in error[2] for x in ("unsolved goals", "Tactic `rfl` failed", "Tactic `assumption` failed")),
                (fn,claim,q.stdout[-1300:]))
    require(digest(path) == before and list(map(digest, paths)) == pins
            and digest(root / "TailPost.lean") == previous, "chain projection changed")
    return dict(axioms={k: a for k, a in rows if not k.startswith("Invocation.")},
                rejected=len(shapes)+len(altered), kernel_sha256=before, prelude_sha256=previous,
                inputs={p.name: h for p, h in zip(paths, pins)},
                scope="bounded counters, supplied decreasing turns, projected completion and replay",
                all_turns_decrease="unproven", complete_vm_refinement="unproven")
