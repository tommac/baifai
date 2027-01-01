"""Extract operand reads and signed loop progress from the inspected VM."""
from copy import deepcopy
from pathlib import Path

from guarantee_loaded import require, same
from tail_nested import FIXED, SNAP
import vm_invocation as old

TEMPLATE = Path(__file__).with_suffix(".lean")
CLAIMS = ["encoding", "or1", "recover", "registerExact", "readExact", "readLapExact", "next",
          "shorter", "scanStable", "readsSafe", "beginRank", "decrease", "scanOrder", "readsOrder"]
MUTANT_CLAIM = "readLapExact"

FIXED_READS = {
    **{k:FIXED[k] for k in ("vm_mk_i64","vm_push_slot","get_opd","default_opd")},
    "get_i": [[0,"i64"],"i64",[],{"b":[
        {"i":[[0,"list_get","$0","$1"]],"p":[],"t":["match","%0",[[1],[2]]]},
        {"i":[],"p":["unit"],"t":["jmp",[2,0]]},
        {"i":[[1,"copy","^0"]],"p":["i64"],"t":["ret","%1"]}]}],
}


def emit(fields, calls, b, op, xs):
    if op in ("shl","shr","bit_or","ne"):
        sign = {"shl":"<<<", "shr":">>>", "bit_or":"|||", "ne":"!="}[op]
        return old.atom(xs[0],b)+" "+sign+" "+old.atom(xs[1],b)
    if op == "list_push":
        return "Nested.push "+" ".join(old.atom(x,b) for x in xs)
    return old.expression(fields,calls,b,op,xs)


def equations(fs):
    for name,expect in FIXED_READS.items():
        require(same([fs[name][k] for k in ("in","out","eff","body")],expect),name)
    inline = old.graph(fs["is_inline_i64"], {}, {}, {}, ["i64"],"bool",1,
                       "fits (a0 : W) : Bool",emit)
    ident = old.graph(fs["inline_i64_h"], {}, {}, {}, ["i64"],"i64",1,
                      "handle (a0 : W) : W",emit)
    boolean = old.graph(fs["bool_h"], {}, {}, {}, ["bool"],"i64",4,
                        "boolean (a0 : Bool) : W")
    reg = old.graph(fs["reg_env_read"], {}, {"$0":SNAP},
                    {"@get_i":"getI","@inline_i64_h":"handle","@bool_h":"boolean"},
                    [177,30],"i64",14,"reg (a0 : Snapped) (a1 : Opd) : W",emit)
    operand = old.graph(fs["vm_read_opd"], {}, {}, {"@vm_mk_i64":"makeInt h","@reg_env_read":"h.reg"},
                        [97,177,30,18],100,4,
                        "readImpl (h : Primitives) (a0 : Store) (a1 : Snapped) (a2 : Opd) (a3 : Nat) : Store × W")
    fn = deepcopy(fs["vm_read_opds_loop"])
    rows = fn["body"]["b"]
    require(len(rows)==4 and same(rows[0], {"i":[[0,"list_new","i64"],[1,"call","@pos_or0","$3"]],
        "p":[],"t":["jmp",[1,0,"$0","%0","%1"]]}) and rows[1]["loop"] is True
        and rows[1]["dec"]=="^3" and same(rows[1]["p"],["i64",97,0,"i64"])
        and same(rows[1]["i"][:4],[[j+2,"copy",f"^{j}"] for j in range(4)])
        and same(rows[1]["t"],["br","%6",[2],[3]])
        and same(rows[2]["t"],["ret","%7"]) and rows[3]["t"][0]=="jmp"
        and len(rows[3]["t"][1])==5 and rows[3]["t"][1][0]==1,"operand header")
    # Preserve the signed branch, return and all back-edge arguments.
    rows[1]["i"][:4] = [[j+2,"proj",j,"$5"] for j in range(4)]
    rows[1]["p"] = []
    rows[1]["t"] = ["br","%6",[1],[2]]
    rows[2]["i"].append([16,"call","@stop","%7"])
    rows[2]["t"] = ["ret","%16"]
    rows[3]["i"].append([17,"call","@more",*rows[3]["t"][1][1:]])
    rows[3]["t"] = ["ret","%17"]
    del rows[0]
    lap = old.graph(fn, {}, {"$5":dict(enumerate(["index","state","args","measure"]))},
        {"@get_opd":"getOpd", "@vm_read_opd":"readImpl h", "@pos_or0":"Clock.posOr0",
         "@stop":"stop", "@more":"more"}, [97,177,31,"i64",18],107,3,
        "readLap (h : Primitives) (a0 : Store) (a1 : Snapped) (a2 : List Opd) "
        "(a3 : W) (a4 : Nat) (a5 : Cursor) : Step", emit)
    return "\n".join([inline,ident,boolean,reg,operand,lap])


def render(fs, prelude=""):
    proof = TEMPLATE.read_text().replace("-- READ_EQUATIONS", equations(fs))
    return prelude+"\n"+proof+"".join("#print axioms Operands."+n+"\n" for n in CLAIMS)


def changed(fs,name,b,i,col,value):
    altered = {**fs, name:deepcopy(fs[name])}
    altered[name]["body"]["b"][b]["i"][i][col] = value
    return altered


def mutation(fs):
    return render(changed(fs,"vm_read_opds_loop",3,5,3,2))


def controls(fs):
    rejected = []
    for name,b,i,col,value,msg in [
        ("vm_read_opds_loop",1,3,2,"^0","operand header"),
        ("vm_read_opds_loop",0,1,3,0,"operand header"),
        ("vm_push_slot",0,5,2,4,"vm_push_slot"),
        ("vm_mk_i64",2,6,3,"%8","vm_mk_i64"),
        ("get_i",0,0,3,0,"get_i")]:
        bad = changed(fs,name,b,i,col,value)
        try:
            equations(bad)
        except AssertionError as exc:
            require(str(exc)==msg,exc)
            rejected.append((name,b,i,col))
        else:
            raise AssertionError(("accepted changed operand graph",name,b,i,col))
    return rejected
