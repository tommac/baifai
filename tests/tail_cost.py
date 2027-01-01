"""Independent projection of the signed counters of the inspected tail-call guest.

The trace histogram and trace event text are opaque. Preserve their destination,
emission guard, capacity check and every VM state field around each update.
"""
from copy import deepcopy
from pathlib import Path
import os
import re
import subprocess

from guarantee_loaded import VERSION, digest, require, same
import vm_invocation as old

TEMPLATE = Path(__file__).with_suffix(".lean")
STORE = {0:"arena", 1:"rest", 2:"rest", 3:"steps", 4:"contracts", 5:"depth",
         6:"output", 7:"mocks", 8:"rest", 9:"trace"}
TRACE = {0:"1", 1:"2.1", 2:"2.2.1", 3:"2.2.2"}
CAPS = {"@vm_contract_cap": "contractsCap", "@vm_step_cap": "stepsCap"}


def state(fn):
    """Group fields 1, 2 and 8 only after checking that each is copied intact."""
    out = deepcopy(fn)
    for b in out["body"]["b"]:
        for row in b["i"]:
            if row[1] == "tup" and len(row) == 12:
                for j in (1, 2, 8):
                    require(any(same(["%" + str(r[0]), *r[1:]], [row[j+2],"proj",j,"$0"])
                                for r in b["i"]), "opaque state changed")
                row[1:] = ["call", "@pack", *row[2:]]
    return out


def tick(fs):
    fn = state(fs["vm_tick"])
    rows = fn["body"]["b"]
    # Only the histogram search and insertion are hidden. Check both key
    # choices and the miss transition. Neither path changes a resource field.
    require(len(rows) == 18 and same(rows[6:12], [
        {"i":[[41,"proj",0,"$1"],[42,"proj",6,"%41"],[43,"proj",0,"$2"],
              [44,"call","@get_primary_alias","%42","%43"],[45,"str_len","%44"],[46,"ne","%45",0]],
         "p":[],"t":["br","%46",[8],[9]]},
        {"i":[],"p":[],"t":["jmp",[13,"%20"]]},
        {"i":[],"p":[],"t":["jmp",[10,"%44"]]},
        {"i":[[47,"proj",0,"$2"],[48,"call","@hex_encode","%47"]],"p":[],"t":["jmp",[10,"%48"]]},
        {"i":[[49,"copy","^0"],[50,"proj",1,"%20"],[51,"map_get","%50","%49"]],
         "p":["str"],"t":["match","%51",[[11],[12]]]},
        {"i":[],"p":["unit"],"t":["jmp",[12,0]]}])
        and same(rows[12]["i"][:5], [[52,"copy","^0"],[53,"proj",0,"%20"],[54,"proj",1,"%20"],
                    [55,"wadd","%52",1],[56,"map_put","%54","%49","%55"]])
        and same(rows[12]["p"],["i64"]), "tick histogram")
    rows[6] = dict(p=[],i=[[53,"proj",0,"%20"],[56,"call","@histogram","$0","$1","$2","%18"],
                          *rows[12]["i"][5:]], t=rows[12]["t"])
    del rows[8:13]
    for b in rows:
        for target in b["t"][1:]:
            if isinstance(target, list):
                require(target[0] < 8 or target[0] >= 13, "bad trace edge")
                if target[0] >= 13:
                    target[0] -= 5
    return old.graph(fn, {0:(12,"Tick"), 1:(5,"Tick"), 2:(8,"Trace"), 8:(11,"Tick")},
                     {"$0":STORE,"$1":{1:"cfg"},"%0":{3:"trace"},"%20":TRACE},
                     {**CAPS, "@pack":"pack", "@histogram":"trace"},
                     [97,62,14,81,177],206,13,
                     "tickImpl (e : Sem) (trace : Histogram) (a0 : Store) (a1 : Context) (a2 : Node) "
                     "(a3 : String) : Tick")


def traces(fs):
    event = state(fs["vm_record_event"])
    for row in event["body"]["b"][3]["i"]:
        if row[1] == "list_push":
            row[1:2] = ["call","@push"]
    rec = old.graph(event, {2:(5,"Trace")}, {"$0":STORE,"%1":TRACE},
                    {"@pack":"pack", "@push":"push"}, [97,"bool","str"],97,7,
                    "recordEvent (a0 : Store) (a1 : Bool) (a2 : String) : Store")
    # Trace payloads are unconstrained strings. Preserve every conditional
    # that can change which store is returned or whether the event is emitted.
    codes = [rec]
    for name, sig, args, dst in [
        ("call",[97,62,14,0,"i64"],"(a3 : Args) (a4 : W)",31),
        ("block",[97,141,14,"str","i64",0],"(a3 : String) (a4 : W) (a5 : Args)",27),
        ("return",[97,141,14,"i64","i64"],"(a3 a4 : W)",14)]:
        fn = deepcopy(fs["vm_record_"+name+"_trace"])
        blocks = fn["body"]["b"]
        end = 3 if name == "return" else 6
        require(len(blocks) == end+1 and same(blocks[0]["t"],["br",f"%{2 if name=='call' else 1}",[1],[2]])
                and same(blocks[1]["t"],["jmp",[end,"$0"]])
                and same(blocks[-2]["t"],["jmp",[end,f"%{dst}"]])
                and same(blocks[-2]["i"][-1][:3],[dst,"call","@vm_record_event"])
                and (end == 3 or (blocks[2]["t"][0] == "br" and same(blocks[2]["t"][2:],[[3],[4]])
                     and all(b["t"][0] == "jmp" and b["t"][1][0] == 5 for b in blocks[3:5]))),
                "trace path")
        blocks[1]["t"][1][0] = 3
        emit = blocks[-2]["i"][-1]
        emit[-1] = "$6"
        fn["body"]["b"] = [blocks[0],blocks[1],dict(p=[],i=[emit],t=["jmp",[3,f"%{dst}"]]),blocks[-1]]
        typ = "Context" if name == "call" else "Config"
        codes.append(old.graph(fn, {}, {"$1":{1:"cfg",3:"trace"}, "%0":{3:"trace"}},
            {"@vm_record_event":"recordEvent"},sig,97,4,
            f"record{name.title()} (a6 : String) (a0 : Store) (a1 : {typ}) (a2 : Node) {args} : Store"))
    return "\n".join(codes)


def initial(fs):
    fn = fs["vm_state_new"]
    # The arena, initial inputs and empty map are opaque identities here.
    require(same([fn[k] for k in ("in","out","eff","body")], [[33,18],97,[],{"b":[
        {"i":[[0,"call","@arena_init","$1"],[1,"proj",0,"$0"],[2,"proj",1,"$0"],[3,"const_str",""],
              [4,"map_new","str",124],[5,"tup",0,0,"%4"],[6,"list_of",40],[7,"list_of","str"],
              [8,"map_new","str","i64"],[9,"tup","%7","%8",0,False],
              [10,"tup","%0","%1","%2",0,0,0,"%3","%5","%6","%9"]],"p":[],"t":["ret","%10"]}]}]),
        "noninitial state")


def render(fs, prelude):
    initial(fs)
    budget = old.graph(fs["vm_fast_budget"], {}, {"$0":{3:"trace"}, "$1":STORE}, CAPS,
                       [141,97],"i64",7, "budgetImpl (a0 : Config) (a1 : Store) : W")
    add = old.graph(state(fs["vm_add_steps"]), {}, {"$0":STORE}, {"@pack":"pack"}, [97,"i64"],97,7,
                     "addImpl (a0 : Store) (a1 : W) : Store")
    equations = "\n".join([budget, add, tick(fs), traces(fs)])
    proof = TEMPLATE.read_text().replace("-- COST_EQUATIONS", equations)
    proof = proof.replace("-- BATCH_EQUATIONS", batch_equations(fs))
    return prelude + "\n" + proof + "".join("#print axioms TailCost."+n+"\n" for n in CLAIMS)


CLAIMS = [
    "initialValid", "depthStable",
    "Mono.refl", "Mono.trans", "Mono.advances", "Advances.mono", "Stable.valid", "Stable.mono",
    "eventExact", "eventBound", "callExact", "blockExact", "returnExact", "callStable",
    "blockStable", "returnStable", "tickExact", "increments", "tickSpent", "tickProgress",
    "tickExhausted", "budgetExact", "addExact", "budgetRoom", "budgetBound", "addSpent",
    "chargeSpent", "beginExact", "lapExact", "lapNext", "initialRank", "batchDecrease",
    "resetFunded", "flush", "lapBudget", "finalFlush", "runSpent", "batchSpent",
    "batchSafe",
]


def batch_equations(fs):
    """Split the cyclic graph at its sole header. Each back edge returns all six
    parameters, including the signed measure and the unflushed fast charges."""
    fn = deepcopy(fs["vm_eval_insts_cfg"])
    rows = fn["body"]["b"]
    require(len(rows) == 11 and same(rows[0]["p"],[]) and rows[1]["loop"] is True
            and rows[1]["dec"] == "^5" and same(rows[1]["p"],["i64",0,97,"i64","i64","i64"])
            and same(rows[1]["i"][:6],[[4+j,"copy",f"^{j}"] for j in range(6)])
            and same(rows[9]["t"],["match","%64",[[7],[10]]]), "batch header")
    sig = ["i64",97,62,14,2,6,"i64",177,78,"i64"]
    names = {"@vm_fast_budget":"budgetImpl", "@vm_add_steps":"addImpl", "@pos_or0":"Clock.posOr0",
             "@vm_exec_inst":"p.exec", "@vm_eval_inst_one":"p.one", "@vm_try_fast_inst":"p.fast",
             "@regs_write":"p.write", "@get_inst":"p.get", "@begin":"Cursor.mk",
             "@more":"more", "@done":"done"}
    fields = {"$2":{1:"cfg"}, "$7":dict(enumerate(["region","args","result","params","slots","pc"])),
              "%65":{4:"slots"}, "%6":STORE,
              "$10":dict(enumerate(["pc","slots","state","due","budget","decrease"]))}
    args = ("(p : BatchOps) (a0 : W) (a1 : Store) (a2 : Context) (a3 : Node) (a4 : Blocks) "
            "(a5 : List Nat) (a6 : W) (a7 : Snapped) (a8 : Measure) (a9 : W)")

    def jump(b, name):
        op, target = rows[b]["t"]
        require(op == "jmp" and target[0] == 1 and len(target) == 7, "batch back edge")
        rows[b]["i"].append([90,"call",name,*target[1:]])
        rows[b]["t"] = ["ret","%90"]

    def emit(fields, calls, b, op, xs):
        if op == "ne":
            return "bne " + " ".join(old.atom(x,b) for x in xs)
        if op == "inj":
            require(xs[1] == 203 and xs[0] in (0,1), "batch result tag")
            return f"(Sum.{['inl','inr'][xs[0]]} {old.atom(xs[2],b)} : Result)"
        if op == "tup" and len(xs) == 6:
            return "Snapped.mk " + " ".join(old.atom(x,b) for x in xs)
        if op == "proj" and xs[1] == "%22":
            require(xs[0] == 0, "batch destination")
            return "p.dst r22"
        return old.expression(fields,calls,b,op,xs)

    jump(0, "@begin")
    initial = old.graph({**fn,"body":{"b":[rows[0]]}}, {}, fields, names, sig,203,1,
                        "beginImpl "+args+" : Cursor", emit)
    for b in [5,8,10]:
        jump(b, "@more")
    for b in [2,7]:
        op, value = rows[b]["t"]
        require(op == "ret", "batch return")
        rows[b]["i"].append([90,"call","@done",value])
        rows[b]["t"] = ["ret","%90"]
    # Redirect the second arrival at the shared error exit to an identical
    # copy, so that every edge in the resulting finite lap points forward.
    rows.append(deepcopy(rows[7]))
    rows[9]["t"][2][0][0] = 11
    rows[1]["i"][:6] = [[4+j,"proj",j,"$10"] for j in range(6)]
    rows[1]["p"] = []
    del rows[0]
    for row in rows:
        term = row["t"]
        targets = term[2:] if term[0] == "br" else term[2] if term[0] == "match" else []
        for target in targets:
            require(1 <= target[0] <= 11, "batch edge")
            target[0] -= 1
    lap = old.graph(fn, {}, fields, names, sig,203,11, "lapImpl "+args+" (a10 : Cursor) : Lap", emit)
    return initial + "\n" + lap


def check(fs, root, previous):
    prelude = root / "Chain.lean"
    require(digest(prelude) == previous, "changed chain before cost proof")
    paths = [Path(__file__), TEMPLATE, Path(old.__file__)]
    pins = list(map(digest, paths))
    code = render(fs, prelude.read_text())
    lemma = root / "Cost.lean"
    lemma.write_text(code)
    before = digest(lemma)

    def compile_lean(path):
        return subprocess.run(["lean", "+" + VERSION, "-j1", "-R", root, path], cwd=root,
                              env=dict(os.environ, LEAN_PATH=str(root)), text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)

    p = compile_lean(lemma)
    require(p.returncode == 0 and "sorry" not in p.stdout, p.stdout[-2000:])
    rows = re.findall(r"^'TailCost[.]([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                      p.stdout, re.M)
    require([n for n, _ in rows] == CLAIMS and
            all(set(a.split(", ")) <= {"","propext","Classical.choice","Quot.sound"} for _,a in rows),
            p.stdout[-1800:])

    def mutate(name, b, i, col, value):
        changed = {**fs,name:deepcopy(fs[name])}
        changed[name]["body"]["b"][b]["i"][i][col] = value
        return changed

    shapes = [
        ("vm_state_new",0,10,5,1,"noninitial state"),
        ("vm_tick",12,3,3,2,"tick histogram"),
        ("vm_add_steps",3,1,2,2,"opaque state changed"),
        ("vm_eval_insts_cfg",1,3,2,"^4","batch header")]
    for fn,b,i,col,value,msg in shapes:
        try:
            render(mutate(fn,b,i,col,value),"")
        except AssertionError as exc:
            require(str(exc) == msg, exc)
        else:
            raise AssertionError(("accepted changed shape",fn,b,i,col))

    # Use one kernel invocation with separate definitions. Demand one rfl
    # failure per named negative theorem and reject all other errors.
    controls = [
        ("vm_record_event",2,3,3,2049,"recordEvent","eventExact"),
        ("vm_record_call_trace",5,-1,4,False,"recordCall","callExact"),
        ("vm_record_block_trace",5,-1,4,False,"recordBlock","blockExact"),
        ("vm_record_return_trace",2,-1,4,False,"recordReturn","returnExact"),
        ("vm_tick",0,2,1,"ge","tickImpl","tickExact"),
        ("vm_tick",1,1,3,0,"tickImpl","tickExact"),
        ("vm_tick",1,-1,1,"ge","tickImpl","tickExact"),
        ("vm_tick",2,1,3,2,"tickImpl","tickExact"),
        ("vm_tick",13,-1,1,"ge","tickImpl","tickExact"),
        ("vm_tick",12,-1,4,0,"tickImpl","tickExact"),
        ("vm_fast_budget",3,2,1,"wadd","budgetImpl","budgetExact"),
        ("vm_fast_budget",4,1,2,4,"budgetImpl","budgetExact"),
        ("vm_add_steps",3,5,1,"wsub","addImpl","addExact"),
        ("vm_add_steps",4,4,1,"wsub","addImpl","addExact"),
        ("vm_eval_insts_cfg",0,0,3,"$9","beginImpl","beginExact"),
        ("vm_eval_insts_cfg",2,0,4,0,"lapImpl","lapExact"),
        ("vm_eval_insts_cfg",3,1,1,"ge","lapImpl","lapExact"),
        ("vm_eval_insts_cfg",5,2,3,0,"lapImpl","lapExact"),
        ("vm_eval_insts_cfg",6,0,3,0,"lapImpl","lapExact"),
        ("vm_eval_insts_cfg",8,5,4,"%6","lapImpl","lapExact"),
        ("vm_eval_insts_cfg",9,1,4,0,"lapImpl","lapExact"),
        ("vm_eval_insts_cfg",10,5,3,0,"lapImpl","lapExact")]
    bad = code + "\nnamespace TailCost\nopen Invocation ChainReplay\nset_option linter.unusedVariables false\n"
    expected = []
    for j,(name,b,i,col,value,fn,claim) in enumerate(controls):
        altered = render(mutate(name,b,i,col,value), "")
        start = altered.index("def "+fn+" ")
        body = re.split(r"\n(?=\S)", altered[start:],maxsplit=1)[0]
        first = code.index("theorem "+claim+" ")
        statement = code[first:code.index("by rfl", first)+6]
        label = "changed"+str(j)
        bad += body.replace("def "+fn+" ", "def "+label+" ")+"\n"
        check = statement.replace("theorem "+claim+" ", "theorem reject"+str(j)+" ")
        bad += check.replace(fn,label)+"\n"
        expected.append(bad.count("\n"))
    wrong = root / "BadCost.lean"
    wrong.write_text(bad+"end TailCost\n")
    q = compile_lean(wrong)
    errors = re.findall(r"BadCost[.]lean:(\d+):\d+: error[^:]*: ([^\n]*)",q.stdout)
    require(q.returncode == 1 and [int(i) for i,_ in errors] == expected and
            all("Tactic `rfl` failed" in text for _,text in errors) and
            q.stdout.count(": error") == len(expected),
            (expected, errors, q.stdout[-800:]))
    require(digest(lemma) == before and digest(prelude) == previous and list(map(digest, paths)) == pins,
            "cost proof changed during replay")
    return dict(kernel_sha256=before, prelude_sha256=previous, inputs={p.name:h for p,h in zip(paths,pins)},
                rejected=len(controls)+len(shapes), axioms=dict(rows),
                scope="signed tick, trace, budget, deferred charges and instruction batch under callback contracts",
                complete_vm_refinement="unproven")
