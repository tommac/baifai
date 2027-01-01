"""Signed progress of the region and call loops on the inspected tail VM.

The block projection follows both arms of every unknown branch. It keeps the
producer of every returned store, including operands read after the terminator.
"""
from pathlib import Path
import hashlib
import json

from guarantee_loaded import require, same
import vm_invocation as old

TEMPLATE = Path(__file__).with_suffix(".lean")
CLAIMS = ["bodyBlocksExact", "prefixExact", "prefixSpent", "terminatorSpent", "blockSpent", "earlier", "loopSafe",
          "noTimeout", "extracted", "runSafe", "plainSafe", "regionSafe", "returnsSafe", "entrySafe",
          "rankSafe", "bodyCost", "traceStable", "interface", "nextSafe", "lastSafe", "pathSafe",
          "surplus", "complete", "runnerSafe", "linked", "everyDepth", "invocation", "allTransfers"]

# Pinned manually projected loops and constructors. Hash the decoded syntax
# including the decreasing registers, types, effects and every branch.
PINS = {
    "vm_call_fuel":"0a01b3492a2a8f77de72dadb254ca1f2cec06de1e28d79f17d51dad9db5ab840",
    "mk_vm_ctx":"054ae1fba1cd83efbddbb40bea1ea59cf7e86ef71de8cb285fb020b6c61867da",
    "vm_eval_region_loop":"e1aec4bf9f9121db84a72c04d10c3f7660f98d931895597f919cde1aaefadbad",
    "vm_read_opds_loop":"452da03a9d1ed14cea103b700fb9146a54dd3c0348718f588a3c6b9d0c6a5978",
    "vm_read_opd":"9348940708ccbc99bab149fa0dbc8ebc500e0d3de00e806296fad4b59ae0adfa",
    "vm_mk_i64":"f22b5354e4d8964864cd83805d7062b652c9a61766623b2499fd643e4ddc9f0a",
    "vm_push_slot":"b43cce7dbce015024e26591836bd71f0bee9025929df5d333101e44dcfe7623d",
    "vm_eval_one_block":"88ff9eef54480e183e4713437f7c666ffa2e81ff8dcbc7e2862072bd442a9acb",
    "vm_state_new":"47bb61c9947d61c8ab2b7facdd5401a5c7e2053f88234dc3ce6b9db87b3ea121",
}


def block_paths(fn):
    """Symbolically track store lineage. Reject any unrecognized successful return."""
    blocks = fn["body"]["b"]
    reached, routes = set(), set()

    def walk(pc, env, arg, guard=None):
        reached.add(pc)
        b = blocks[pc]
        env = dict(env, **{"^0":arg})
        def read(x):
            return env.get(x) if isinstance(x,str) else None
        for dst, op, *xs in b["i"]:
            v = None
            if op == "copy":
                v = read(xs[0])
            elif op == "tup":
                v = tuple(map(read, xs))
            elif op == "inj":
                v = ("sum",xs[0],read(xs[2]))
            elif op == "proj":
                source = read(xs[1])
                if isinstance(source,tuple):
                    v = source[xs[0]]
            elif op == "call":
                name = xs[0]
                s = read(xs[1])
                if name == "@vm_record_block_trace":
                    v = s + "T"
                if name == "@vm_eval_insts_cfg":
                    require(xs[3] == "$2", "batch configuration")
                    v = ("either", (None,read(xs[2]) + "B"))
                if name in ("@vm_read_opd","@vm_read_opds_loop"):
                    v = (s + "R", None)
                if name == "@vm_fast_budget":
                    require(xs[1] == "%8" and b["i"][-1] == [134,"gt","%133",1], "term test")
                    v = read(xs[2])
                if name == "@vm_add_steps":
                    require(xs[2] == 1 and guard == s, "unchecked term charge")
                    v = s + "A"
                if name == "@vm_tick":
                    require(xs[2] == "$2", "tick configuration")
                    v = ("either",s + "K")
            env["%"+str(dst)] = v
        term, x, *arms = b["t"]
        def go(i, a=None, check=guard):
            require(i > pc, "block cycle")
            walk(i,env,a,check)
        if term == "jmp":
            go(x[0],read(x[1]))
        elif term == "br":
            go(arms[0][0],check=read("%133") if x == "%134" else guard)
            go(arms[1][0])
        elif term == "match":
            l,r = arms[0]
            v = read(x)
            if v is None:
                go(l[0])
                go(r[0])
            elif v[0] == "either":
                go(l[0])
                go(r[0],v[1])
            else:
                require(v[0] == "sum", "unknown match")
                go(arms[0][v[1]][0],v[2])
        else:
            v = read(x)
            require(term == "ret" and v[0] == "sum", "unknown block reply")
            if v[1] == 1:
                routes.add(v[2][6])

    walk(0,{"$1":""},None)
    require(reached == set(range(69)), "missing block")
    expected = {trace+"B"+reads+charge+after for trace in ("","T")
                for reads in ("","R","RR") for charge in ("A","K") for after in ("","R","RR")}
    require(routes == expected, "block counter lineage")
    return sorted(routes)


def emit(fields, calls, b, op, xs):
    if op == "inj" and xs[1] == 210:
        return f"(Sum.{['inl','inr'][xs[0]]} {old.atom(xs[2], b)} : Done ⊕ Suspension)"
    if op == "proj" and xs[1] == "%15":
        return {0:"p.dst",2:"p.mode"}[xs[0]]+" r15"
    if op == "call" and xs[0] == "@vm_tick":
        require(xs[-1] == "%14", "wrong tick snapshot")
        xs = xs[:-1]  # diagnostic payload only
    return old.expression(fields, calls, b, op, xs)


def render(fs, prelude):
    for name, want in PINS.items():
        graph = [fs[name][k] for k in ("in","out","eff","body")]
        raw = json.dumps(graph,sort_keys=True,separators=(",",":")).encode()
        require(hashlib.sha256(raw).hexdigest() == want, name)
    block_paths(fs["vm_eval_one_block"])
    blocks = old.graph(fs["vm_blocks"], {}, {"$0":{6:"regions"},"%0":{3:"body"}},
        {}, [14], 2, 4, "bodyBlocks (a0 : Node) : Blocks")
    prefix = old.graph(fs["vm_tail_prefix"], {0:(3,"Store")},
        {"$2":{1:"cfg"}, "$5":{3:"params",5:"pc"}, "%0":{3:"trace"}, "%3":{4:"id"}},
        {"@get_block":"p.code", "@get_inst":"p.get", "@vm_record_block_trace":"recordBlock msg",
         "@vm_eval_insts_cfg":"p.insts", "@inst_name":"p.name", "@mk_coord_inst":"p.coord",
         "@vm_tick":"tickImpl e p.hist"},
        ["i64",97,62,14,2,177,78,30],209,8,
        "prefixImpl (e : Sem) (p : Ops) (msg : String) (a0 : W) (a1 : Store) (a2 : Context) "
        "(a3 : Node) (a4 : Blocks) (a5 : Snapped) (a6 : Measure) (a7 : W × W) : BodyReply", emit)
    plain = old.graph(fs["vm_plain_region"], {}, {"%4":{0:"1"}}, old.CALLS,
                      [209],187,6,"plain (a0 : BodyReply) : Reply")
    region = old.graph(fs["vm_eval_region"], {2:(10,"List Nat")}, {"$2":{4:"rest"}, "$3":{0:"key"}},
        {**old.CALLS, "map_get":"p.lookup", "@blocks_have_loop_dec":"p.hasLoop",
         "@compute_dominators":"p.dominators", "@vm_start":"emptyState", "@vm_eval_region_loop":"run e p",
         "@vm_plain_region":"plain"}, ["i64",97,62,14,2,"str",0,"i64",78],187,12,
        "region (e : Sem) (p : Ops) (a0 : W) (a1 : Store) (a2 : Context) (a3 : Node) "
        "(a4 : Blocks) (a5 : String) (a6 : Args) (a7 : W) (a8 : Measure) : Reply")
    proof = TEMPLATE.read_text().replace("-- PREFIX",blocks+"\n"+prefix).replace("-- REGION",plain+"\n"+region)
    return prelude + "\n" + proof + "".join("#print axioms RegionsVM."+n+"\n" for n in CLAIMS)
