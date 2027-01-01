"""Replay the nested call and effect routes of the inspected tail-call VM."""
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import subprocess

from guarantee_loaded import VERSION, digest, require, same
from tail_chain import fields
import vm_invocation as old

TEMPLATE = Path(__file__).with_suffix(".lean")
CLAIMS = [
    "argsExact", "accepted", "callConfig", "callStore", "callMeasure",
    "depthRefusal", "frameDepth", "evalExact", "tickRefusal", "fuelRefusal",
    "callExact", "outputExact", "emitExact", "sampleExact", "clockExact",
    "randomExact", "fileExact", "netExact", "writeExact", "renameExact",
    "removeExact", "absentMock", "consumeMock", "exhaustedMock", "noOutput",
    "hasOutput", "noFileChange", "emitStable", "mockStable", "fetchStable",
    "modifyStable", "Preserves.safe", "callSafe", "invocationSafe", "dispatchSafe",
    "evalProgress", "ctxExact", "batchLinked", "nestedRoute", "nestedReturn", "nestedReplay",
    "frameDepthNat", "fastInputExact", "mustDispatch", "noBypass",
]

SNAP = dict(enumerate(["region", "args", "result", "params", "slots", "pc"]))
INST = {0: "h.dst", 1: "h.op", 2: "h.mode", 7: "h.operands"}
STORE = {0:"arena", 3:"steps", 4:"contracts", 5:"depth", 6:"output", 7:"mocks", 9:"trace", 1:"rest", 2:"rest", 8:"rest"}
LITERALS = {"E_RESOURCE", "E_CAPABILITY", "emit", "clock_now", "rand_i64", "fs_read", "net_call", "clock", "rand", "\n", "unmocked endpoint '", "'"}
EXEC_SIG = ["i64",97,62,14,2,7,177,78]
EXEC_ARGS = "(a0 : W) (a1 : Store) (a2 : Ctx) (a3 : Node) (a4 : Blocks) (a5 : Nat) (a6 : Snapped) (a7 : Measure)"


def graph(fn, joins, projections, attributes, calls, signature, output, count, header, products=None):
    """Lower additional operations to closed Lean names in the shared SSA projection."""
    fn = deepcopy(fn)
    names = {**calls, "@vm_depth": "depth", "@inst_name":"h.name", "@mk_coord_inst":"h.coord",
             "@get_cert":"h.cert", "@opcode_name_u":"h.opName"}
    variants = {199:"CallResult", 203:"OneResult", 138:"Sample", 217:"Choice"}
    for block in fn["body"]["b"]:
        for row in block["i"]:
            dst, op, *xs = row

            def apply(name, args):
                key = ("synthetic", dst)
                names[key] = name
                row[1:] = ["call", key, *args]

            if op == "proj" and xs[1] in attributes:
                apply(attributes[xs[1]][xs[0]], xs[1:])
            elif op == "call" and xs[0] == "@vm_fail":
                apply("failure h", [xs[i] for i in (1,2,3,4,6)])
            elif op == "call" and xs[0] == "@cat5":
                apply('""', [])
            elif op == "call" and xs[0] == "@cat3":
                apply("cat3", xs[1:])
            elif op == "inj" and xs[1] in variants:
                apply("(" + ("Sum.inl" if xs[0] == 0 else "Sum.inr") + " : _ → " + variants[xs[1]] + ")", xs[2:])
            elif op == "tup" and dst in (products or {}):
                apply(products[dst], xs)
            elif op == "ne":
                apply("bne", xs)
            elif op == "list_push":
                apply("push", xs)
            elif op == "list_get":
                apply("readAt", xs)
            elif op == "map_len":
                apply("h.count", xs)
            elif op == "list_of" and xs[0] in (30, "i64"):
                apply("([" + ",".join(old.atom(x, 0) for x in xs[1:]) + "]" +
                      ("" if xs[1:] else (" : List Opd" if xs[0] == 30 else " : Args")) + ")", [])
            elif op == "const_bytes":
                require(xs == [""], row)
                apply("([] : List UInt8)", [])
            elif op == "const_str" and xs[0] in LITERALS:
                apply(json.dumps(xs[0]), [])
    return old.graph(fn, joins, projections, names, signature, output, count, header)


def equations(fs):
    # The arena, type pool and frame fields are opaque. Their indices must
    # not become interchangeable in a proof about the other store fields.
    for name,dst,src,refs in [
            ("vm_append_output",12,"$0",(1,2,10)),
            ("vm_next",44,"$0",(36,37,42)),
            ("vm_exec_inst",1241,"%1227",(1229,1230,1239))]:
        ins = {r[0]:r for b in fs[name]["body"]["b"] for r in b["i"]}
        for field,reg in zip((1,2,8),refs):
            require(same(ins[reg], [reg,"proj",field,src]) and ins[dst][field+2] == "%"+str(reg),
                    "opaque store")
    rows = fs["vm_call_args"]["body"]["b"]
    require(same(rows[4]["i"][0], [36,"proj",3,"%0"]) and
            same(rows[11]["i"][1], [50,"proj",5,"%0"]), "library projections")
    args = graph(fs["vm_call_args"], {2:(5,"Node"),5:(8,"Bool"),8:(11,"Measure"),
        11:(14,"List Nat"),14:(17,"W")}, {"$1":fields(8), "%1":{5:"limit"}, "$4":SNAP,
        "%0":{3:"id",5:"id"}, "%52":{0:"id"}}, {"$3":INST, "$2":{0:"Node.key",5:"h.group"}},
        {"@vm_read_opds_loop":"h.read", "@inst_callee_id":"h.callee", "@get_map_node":"h.resolve",
         "@bytes_list_contains":"h.contains"}, [97,62,14,7,177,78,"bool"], 199, 19,
        "callArgs (h : Primitives) (a0 : Store) (a1 : Ctx) (a2 : Node) (a3 : Nat) "
        "(a4 : Snapped) (a5 : Measure) (a6 : Bool) : CallResult", {60:"h.frame"})
    one = graph(fs["vm_eval_inst_one"], {}, {"$6":SNAP}, {"$5":INST},
        {"@vm_tick":"tick", "@vm_exec_inst":"exec", "@regs_write":"h.write"}, EXEC_SIG, 203, 8,
        "evalOne (h : Primitives) (tick : Tick) (exec : Exec) " + EXEC_ARGS + " : OneResult",
        {28:"Snapped.mk"})
    return "\n".join([args, one, effects(fs)])


def render(fs, prelude):
    proof = TEMPLATE.read_text().replace("-- EQUATIONS", equations(fs))
    return prelude + "\n" + proof + "".join("#print axioms Nested." + n + "\n" for n in CLAIMS)


def route(fn, opcode):
    """Specialize only branches whose full decision is a literal opcode test.

    The signed fuel guard, nested call, capability checks, replies and selected
    joins remain in the equation. Never fall through an unknown selector.
    """
    fn = deepcopy(fn)
    blocks = fn["body"]["b"]
    require(len(blocks) == 259 and same(blocks[0]["i"][4], [4,"proj",1,"$5"])
            and same(blocks[0]["t"], ["br","%18",[1],[2]]), "changed opcode dispatch")
    kept = set()
    def target(pc):
        while True:
            require(0 <= pc < len(blocks), pc)
            block = blocks[pc]
            data = {"%4":opcode}
            for dst, op, *args in block["i"]:
                if op == "eq" and args[0] == "%4" and type(args[1]) is int:
                    data["%" + str(dst)] = opcode == args[1]
                elif op == "or" and all(type(data.get(k)) is bool for k in args):
                    data["%" + str(dst)] = data[args[0]] or data[args[1]]
                else:
                    return pc
            term = block["t"]
            if not block["p"] and term[0] == "br" and type(data.get(term[1])) is bool:
                [dest] = term[2 if data[term[1]] else 3]
                require(dest > pc, "backward opcode test")
                pc = dest
            else:
                return pc

    def follow(pc):
        if pc in kept:
            return
        kept.add(pc)
        term = blocks[pc]["t"]
        if term[0] == "ret":
            return
        for edge in (term[2:] if term[0]=="br" else term[2] if term[0]=="match" else term[1:]):
            require(edge[0] > pc, "unexpected backward edge")
            edge[0] = target(edge[0])
            follow(edge[0])

    follow(0)
    selected = {96:182,112:186,113:193,114:194,115:208,116:216,117:224,118:224,119:224}
    require(blocks[0]["t"][3] == [selected[opcode]], ("opcode",opcode))
    mapping = {x:i for i,x in enumerate(sorted(kept))}
    fn["body"]["b"] = [blocks[pc] for pc in sorted(kept)]
    for block in fn["body"]["b"]:
        term = block["t"]
        if term[0] != "ret":
            for edge in (term[2:] if term[0]=="br" else term[2] if term[0]=="match" else term[1:]):
                edge[0] = mapping[edge[0]]
    return fn, mapping


def specialized(fs, opcode):
    fn, labels = route(fs["vm_exec_inst"], opcode)
    fn["body"]["b"][0]["i"][4] = [4,"copy",opcode]
    # Project unused operand-type metadata as opaque identities. All state
    # fields relevant to resource counters and observable effects survive.
    attrs = {"$5":{**INST, **{k:"h.item " + str(k) for k in range(3,7)}},
             "%0":{k:"h.typeID " + str(k) for k in (0,1,4,5,6,8)},
             "%2":{0:"h.clocks",1:"h.randoms",2:"h.files",3:"h.endpoints"}}
    projections = {"$2":fields(8), "$6":SNAP, "%984":fields(6), "%1":{0:"emit"},
                   **{k:STORE for k in ("%1014","%1071","%1115","%1171","%1227")},
                   "%1079":fields(3), "%1177":fields(3)}
    calls = {"@vm_call_args":"callArgs h", "@vm_invoke_fn":"invokeImpl232 runner",
             "@get_opd":"getOpd", "@vm_read_opd":"readOperand h",
             "@val_display":"h.display", "@vm_append_output":"appendImpl",
             "@vm_next":"nextImpl", "@vm_mk_i64":"makeInt h",
             "@val_str":"h.string", "@val_bool":"h.truth", "@val_bytes":"h.bytes",
             "@vm_mk_bytes":"makeBytes h", "@vm_mk_sum":"makeSum h", "@vm_mk_str":"makeStr h",
             "@vm_intern_ty":"intern h", "map_get":"h.lookup", "@fs_seen":"h.seen",
             "@fs_change":"h.change", "@bool_h":"h.boolHandle"}
    joins = {labels[parent]:(labels[join],ty) for parent,join,ty in
             [(198,201,"Sample"), (202,205,"String"), (226,230,"String"),
              (230,233,"Bytes"), (233,236,"Bool")] if parent in labels}
    return graph(fn, joins, projections, attrs, calls, EXEC_SIG, 187, len(labels),
                 "op" + str(opcode) + " (h : Primitives) (runner : Runner) " + EXEC_ARGS +
                 " : Reply", {1241:"rebuild"})


def fast_selector(fs):
    """Extract the dispatch to the -4 miss or an ordinary arithmetic candidate.

    Keep both actual miss paths (unrepresentable operand, unsupported opcode)
    and the final copy chain. The ordinary successes need no value assumption.
    """
    operand = graph(fs["fast_read_opd"], {}, {}, {},
        {"@get_i":"wordAt","@is_inline_i64":"isSmall","@inline_i64_h":"small","@bool_h":"booleanHandle"},
        [0,0,"i64",0,30],"i64",17,
        "fastInput (a0 a1 : Args) (a2 : W) (a3 : Args) (a4 : Opd) : W")
    fn = deepcopy(fs["vm_try_fast_inst"])
    rows = fn["body"]["b"]
    require(len(rows)==102 and same(rows[0]["t"],["br","%4",[1],[2]]),"fast dispatch")
    guards = [2,4,6,11,13,15,17,19,21,23,67,78,83,88]
    hits = [3,5,10,12,14,16,18,20,22,66,77,82,87,92]
    for pc, hit, miss in zip(guards,hits,guards[1:]+[93]):
        b = rows[pc]
        require(b["p"]==[] and same(b["t"],["br","%"+str(b["i"][-1][0]),[hit],[miss]])
                and rows[hit]["p"]==[], "fast selector edge")
        # Each ordinary branch returns only an i64. Abstract this result over
        # exactly the original arguments. Preserve all paths to the sentinel.
        rows[hit] = dict(p=[],i=[[209,"call","@candidate","$0","$1","$2","$3","$4","$5"]],
                         t=["jmp",[100,"%209"]])
    kept = sorted([0,1,93,100,101,*guards,*hits])
    labels = {i:k for k,i in enumerate(kept)}
    fn["body"]["b"] = [rows[k] for k in kept]
    for row in fn["body"]["b"]:
        term = row["t"]
        for arm in term[2:] if term[0]=="br" else term[1:] if term[0]=="jmp" else []:
            arm[0] = labels[arm[0]]
    selector = graph(fn, {}, {}, {"$5":INST},
        {"@fast_read_opd":"fastInput","@get_opd":"getOpd","@candidate":"raw.fast"},
        [48,0,0,"i64",0,7],"i64",len(kept),
        "fastImpl (h : Primitives) (raw : TailCost.BatchOps) (a0 : Nat) (a1 a2 : Args) "
        "(a3 : W) (a4 : Args) (a5 : Nat) : W")
    return operand + "\n" + selector


def effects(fs):
    for name, expected in FIXED.items():
        require(same([fs[name][k] for k in ("in","out","eff","body")], expected), name)
    append = graph(fs["vm_append_output"], {}, {"$0":STORE}, {}, {}, [97,"str"], 97, 1,
                   "appendImpl (a0 : Store) (a1 : String) : Store", {12:"rebuild"})
    cursor = graph(fs["vm_next"], {2:(5,"W"),5:(8,"Sample"),8:(11,"Mocks")},
                   {"$0":STORE,"%4":fields(3)}, {}, {}, [97,103,"str"], 216, 13,
                   "nextImpl (a0 : Store) (a1 : Unit ⊕ Args) (a2 : String) : Choice × Store",
                   {44:"rebuild"})
    return "\n".join([append,cursor,fast_selector(fs)] + [specialized(fs,n) for n in [96,*range(112,120)]])


# Allocation and intern primitives erase only identities in the arena and
# opaque type pool. Check that their complete SSA never edits a counter,
# mock, trace, output or depth while synthesizing an allocated value.
FIXED = {
    "get_i": [[0,"i64"],"i64",[],{"b":[{"i":[[0,"list_get","$0","$1"]],"p":[],"t":["match","%0",[[1],[2]]]},{"i":[],"p":["unit"],"t":["jmp",[2,0]]},{"i":[[1,"copy","^0"]],"p":["i64"],"t":["ret","%1"]}]}],
    "is_inline_i64": [["i64"],"bool",[],{"b":[{"i":[[0,"shl","$0",1],[1,"shr","%0",1],[2,"eq","%1","$0"]],"p":[],"t":["ret","%2"]}]}],
    "inline_i64_h": [["i64"],"i64",[],{"b":[{"i":[[0,"shl","$0",1],[1,"bit_or","%0",1]],"p":[],"t":["ret","%1"]}]}],
    "bool_h": [["bool"],"i64",[],{"b":[{"i":[],"p":[],"t":["br","$0",[1],[2]]},{"i":[],"p":[],"t":["jmp",[3,4]]},{"i":[],"p":[],"t":["jmp",[3,2]]},{"i":[[0,"copy","^0"]],"p":["i64"],"t":["ret","%0"]}]}],
    "vm_push_slot": [[97,49],100,[],{"b":[
        {"i":[[0,"proj",0,"$0"],[1,"list_len","%0"],[2,"list_push","%0","$1"],[3,"proj",1,"$0"],[4,"proj",2,"$0"],[5,"proj",3,"$0"],[6,"proj",4,"$0"],[7,"proj",5,"$0"],[8,"proj",6,"$0"],[9,"proj",7,"$0"],[10,"proj",8,"$0"],[11,"proj",9,"$0"],[12,"tup","%2","%3","%4","%5","%6","%7","%8","%9","%10","%11"],[13,"shl","%1",1],[14,"tup","%12","%13"]],"p":[],"t":["ret","%14"]}]}],
    "vm_mk_i64": [[97,"i64",18],100,[],{"b":[
        {"i":[[0,"call","@is_inline_i64","$1"]],"p":[],"t":["br","%0",[1],[2]]},
        {"i":[[1,"call","@inline_i64_h","$1"],[2,"tup","$0","%1"]],"p":[],"t":["jmp",[3,"%2"]]},
        {"i":[[3,"proj",2,"$2"],[4,"const_str",""],[5,"const_bytes",""],[6,"list_of","i64"],[7,"list_of",30],[8,"tup",2,"$1",0,"%3","%4","%5","%6","%7"],[9,"call","@vm_push_slot","$0","%8"]],"p":[],"t":["jmp",[3,"%9"]]},
        {"i":[[10,"copy","^0"]],"p":[100],"t":["ret","%10"]}]}],
    "vm_mk_bytes": [[97,"bytes",18],100,[],{"b":[
        {"i":[[0,"proj",3,"$2"],[1,"const_str",""],[2,"list_of","i64"],[3,"list_of",30],[4,"tup",3,0,0,"%0","%1","$1","%2","%3"],[5,"call","@vm_push_slot","$0","%4"]],"p":[],"t":["ret","%5"]}]}],
    "vm_mk_str": [[97,"str",18],100,[],{"b":[
        {"i":[[0,"proj",4,"$2"],[1,"const_bytes",""],[2,"list_of","i64"],[3,"list_of",30],[4,"tup",4,0,0,"%0","$1","%1","%2","%3"],[5,"call","@vm_push_slot","$0","%4"]],"p":[],"t":["ret","%5"]}]}],
    "vm_mk_sum": [[97,"i64","i64","i64"],100,[],{"b":[
        {"i":[[0,"const_str",""],[1,"const_bytes",""],[2,"list_of","i64"],[3,"list_of",30],[4,"tup",6,"$1","$3","$2","%0","%1","%2","%3"],[5,"call","@vm_push_slot","$0","%4"]],"p":[],"t":["ret","%5"]}]}],
    "vm_intern_ty": [[97,"i64",0],100,[],{"b":[
        {"i":[[0,"proj",1,"$0"],[1,"proj",2,"$0"],[2,"tup","%0","%1"],[3,"call","@intern_type","%2","$1","$2"],[4,"proj",0,"%3"],[5,"proj",0,"$0"],[6,"proj",0,"%4"],[7,"proj",1,"%4"],[8,"proj",3,"$0"],[9,"proj",4,"$0"],[10,"proj",5,"$0"],[11,"proj",6,"$0"],[12,"proj",7,"$0"],[13,"proj",8,"$0"],[14,"proj",9,"$0"],[15,"tup","%5","%6","%7","%8","%9","%10","%11","%12","%13","%14"],[16,"proj",1,"%3"],[17,"tup","%15","%16"]],"p":[],"t":["ret","%17"]}]}],
    "vm_read_opd": [[97,177,30,18],100,[],{"b":[
        {"i":[[0,"proj",0,"$2"],[1,"eq","%0",2]],"p":[],"t":["br","%1",[1],[2]]},
        {"i":[[2,"proj",1,"$2"],[3,"call","@vm_mk_i64","$0","%2","$3"]],"p":[],"t":["jmp",[3,"%3"]]},
        {"i":[[4,"call","@reg_env_read","$1","$2"],[5,"tup","$0","%4"]],"p":[],"t":["jmp",[3,"%5"]]},
        {"i":[[6,"copy","^0"]],"p":[100],"t":["ret","%6"]}]}],
    "cat3": [["str","str","str"],"str",[],{"b":[
        {"i":[[0,"str_concat","$1","$2"],[1,"str_concat","$0","%0"]],"p":[],"t":["ret","%1"]}]}],
    "get_opd": [[31,"i64"],30,[],{"b":[
        {"i":[[0,"list_get","$0","$1"]],"p":[],"t":["match","%0",[[1],[2]]]},
        {"i":[[1,"call","@default_opd"]],"p":["unit"],"t":["jmp",[2,"%1"]]},
        {"i":[[2,"copy","^0"]],"p":[30],"t":["ret","%2"]}]}],
    "default_opd": [[],30,[],{"b":[
        {"i":[[0,"tup",0,0]],"p":[],"t":["ret","%0"]}]}],
}


def check(fs, root, previous):
    prelude = root / "Cost.lean"
    require(digest(prelude) == previous, "changed cost equations before nested calls")
    paths = [Path(__file__), TEMPLATE, Path(old.__file__)]
    pins = list(map(digest, paths))
    path = root / "Nested.lean"
    code = render(fs, prelude.read_text())
    path.write_text(code)
    before = digest(path)

    def compile_lean(p):
        return subprocess.run(["lean", "+" + VERSION, "-j1", "-R", root, p], cwd=root,
                              env=dict(os.environ, LEAN_PATH=str(root)), text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)

    p = compile_lean(path)
    require(p.returncode == 0 and "sorry" not in p.stdout, p.stdout[-1800:])
    rows = re.findall(r"^'Nested[.]([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                      p.stdout, re.M)
    require([name for name,_ in rows] == CLAIMS and
            all(set(a.split(", ")) <= {"","propext","Classical.choice","Quot.sound"} for _,a in rows),
            p.stdout[-1800:])

    def mutate(name, dst, column, value):
        changed = {**fs,name:deepcopy(fs[name])}
        blocks = changed[name]["body"]["b"]
        if type(dst) is tuple:
            pc,edge = dst
            row = blocks[pc]["t"][edge]
        else:
            row, = [row for block in blocks for row in block["i"] if row[0] == dst]
        require(not same(row[column],value), ("ineffective mutation",name,row))
        row[column] = value
        return changed

    shapes = [
        ("vm_try_fast_inst",(4,3),0,5,"fast selector edge"),
        ("is_inline_i64",0,3,2,"is_inline_i64"),
        ("inline_i64_h",1,3,0,"inline_i64_h"),
        ("get_i",0,3,0,"get_i"),
        ("bool_h",(1,1),1,2,"bool_h"),
        ("vm_exec_inst",980,3,95,("opcode",96)),
        ("vm_call_args",50,2,3,"library projections"),
        ("vm_append_output",1,2,2,"opaque store"),
        ("vm_push_slot",12,5,"%6","vm_push_slot"),
        ("vm_intern_ty",15,6,"%8","vm_intern_ty"),
        ("vm_mk_i64",3,2,1,"vm_mk_i64"),
        ("vm_mk_sum",4,3,"$3","vm_mk_sum"),
        ("vm_mk_bytes",0,2,4,"vm_mk_bytes"),
        ("vm_mk_str",0,2,3,"vm_mk_str"),
        ("vm_read_opd",1,3,3,"vm_read_opd"),
        ("get_opd",0,3,0,"get_opd"),
        ("default_opd",0,3,1,"default_opd"),
        ("cat3",0,3,"$0","cat3")]
    for name,dst,column,value,reason in shapes:
        try:
            render(mutate(name,dst,column,value), "")
        except AssertionError as exc:
            require(str(exc) == str(reason), (name,exc))
        else:
            raise AssertionError(("accepted mutation",name,dst))

    controls = [
        ("fast_read_opd",2,3,1,"fastInput","fastInputExact"),
        ("vm_try_fast_inst",(1,1),1,0,"fastImpl",None),
        ("vm_try_fast_inst",(93,1),1,0,"fastImpl",None),
        *[("vm_try_fast_inst",5,3,opcode,"fastImpl",None) for opcode in [96,*range(112,120)]],
        ("vm_call_args",10,3,0,"callArgs","argsExact"),
        ("vm_call_args",12,1,"gt","callArgs","argsExact"),
        ("vm_call_args",39,1,"eq","callArgs","argsExact"),
        ("vm_call_args",49,2,"$5","callArgs","argsExact"),
        ("vm_call_args",54,3,0,"callArgs","argsExact"),
        ("vm_call_args",69,3,2,"callArgs","argsExact"),
        ("vm_call_args",72,-1,False,"callArgs","argsExact"),
        ("vm_call_args",74,2,"$0","callArgs","argsExact"),
        ("vm_eval_inst_one",10,1,"lt","evalOne","evalExact"),
        ("vm_eval_inst_one",16,1,"wadd","evalOne","evalExact"),
        ("vm_eval_inst_one",20,2,3,"evalOne","evalExact"),
        ("vm_eval_inst_one",30,-1,"$1","evalOne","evalExact"),
        ("vm_exec_inst",981,-1,False,"op96","callExact"),
        ("vm_exec_inst",985,1,"wadd","op96","callExact"),
        ("vm_exec_inst",992,4,"$1","op96","callExact"),
        ("vm_exec_inst",994,-1,True,"op112","emitExact"),
        ("vm_exec_inst",1018,3,"$1","op112","emitExact"),
        ("vm_exec_inst",1024,2,"rand","op113","clockExact"),
        ("vm_exec_inst",1029,2,0,"op114","randomExact"),
        ("vm_exec_inst",1064,3,"$1","op113","clockExact"),
        ("vm_exec_inst",1077,1,"ge","op115","fileExact"),
        ("vm_exec_inst",1121,1,"ge","op116","netExact"),
        ("vm_exec_inst",1175,1,"ge","op117","writeExact"),
        ("vm_exec_inst",1214,7,"%1185","op118","renameExact"),
        ("vm_exec_inst",1241,9,"%1177","op119","removeExact"),
        ("vm_next",25,3,0,"nextImpl",None),
        ("vm_next",30,1,"wsub","nextImpl",None),
        ("vm_next",44,9,"%4","nextImpl",None),
        ("vm_append_output",8,5,"$1","appendImpl","outputExact")]
    # Each mutation must reach its own well-typed failed equality. In
    # particular a malformed term, timeout, or earlier failure never counts.
    expected = []
    bad = code + "\nnamespace Nested\nopen Invocation ChainReplay\nset_option maxRecDepth 8192\n"
    bad += "set_option maxHeartbeats 2000000\nset_option linter.unusedVariables false\n"
    for j,(name,dst,column,value,fn,claim) in enumerate(controls):
        altered = equations(mutate(name,dst,column,value))
        start = altered.index("def "+fn+" ")
        body = re.split(r"\n(?=\S)", altered[start:], maxsplit=1)[0]
        label = "wrong"+str(j)
        bad += body.replace("def "+fn+" ", "def "+label+" ")+"\n"
        if claim:
            first = code.index("theorem "+claim+" ",code.index("namespace Nested"))
            theorem = code[first:code.index("by rfl",first)+6]
            statement = theorem.replace("theorem "+claim+" ", "theorem reject"+str(j)+" ")
            bad += statement.replace(fn,label)+"\n"
        else:
            # The cursor and selector proofs need case splits. A changed
            # operation must first lose equality with the extracted function.
            bad += "theorem reject"+str(j)+" : "+label+" = "+fn+" := by rfl\n"
        expected.append(bad.count("\n"))
    wrong = root / "BadNested.lean"
    wrong.write_text(bad+"end Nested\n")
    q = compile_lean(wrong)
    errors = re.findall(r"BadNested[.]lean:(\d+):\d+: error[^:]*: ([^\n]*)",q.stdout)
    require(q.returncode == 1 and [int(i) for i,_ in errors] == expected and
            all("Tactic `rfl` failed" in text for _,text in errors) and
            q.stdout.count(": error") == len(expected), (expected,errors,q.stdout[-900:]))
    require(digest(path)==before and digest(prelude)==previous and list(map(digest, paths))==pins,
            "nested proof changed during replay")
    return dict(kernel_sha256=before, prelude_sha256=previous, inputs={p.name:h for p,h in zip(paths,pins)},
                rejected=len(controls)+len(shapes), axioms=dict(rows),
                scope="nested dispatch, replay and caller write, guest effect routing and counter preservation",
                abstract="arena values, maps, formatting, register primitives and diagnostic details",
                complete_vm_refinement="unproven")
