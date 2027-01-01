"""Signed tail-site selection and deferred return charges on the inspected VM."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from guarantee_loaded import require, same
import vm_invocation as old

TEMPLATE = Path(__file__).with_suffix(".lean")
CLAIMS = ["nextIndex", "previous", "indexExact", "debtExact", "siteExact", "indexBound", "callSelected",
          "amountExact", "refusedDebt", "representedDebt", "priceBounds", "siteWord", "siteBill"]
MUTANT_CLAIM = "debtExact"
MAP = "__comb.map.vm_tail_ref.T2_i_i_.b.M_i_b__L_b_"
PINS = {
    "vm_tail_ref":"1bd01db959d6867fdd768381b9d134b72177d4eb607a6cd5e4ec4382218033f9",
    "vm_tail_copies":"71eb757dadc1269c51c7427dc304da6c442ea108eb1ab5c132e20057824f4550",
    MAP:"322a184b0d1148018291b708b12f619ed55d3e44493a4c74340194d63470ae12"}


def emit(fields, calls, b, op, xs):
    def a(j):
        return old.atom(xs[j], b)
    if op == "call_self":
        return "again " + " ".join(a(j) for j in range(len(xs)))
    if op == "proj" and "inst" in fields.get(xs[1],{}):
        return {0:"p.dst",1:"p.op"}[xs[0]]+" "+a(1)
    if op == "inj":
        require(same(xs,[0,101,None]),"unexpected guard tag")
        return "false"  # Only presence is tested.
    if op == "ne":
        return a(0)+" != "+a(1)
    if op == "call" and xs[0] == "@get_brt":
        require(same(xs[2:],[0]),"unexpected branch")
        return a(1)  # Term retains its first edge, including default selection.
    if op == "map_new":
        require(xs==["i64","bool"],"map")
        return "(fun _ : W => false)"
    if op == "map_put":
        return "mark "+a(0)+" "+a(1)+" "+a(2)
    if op == "list_of":
        require(xs==["bool"],"params")
        return "([] : List Bool)"
    return old.expression(fields,calls,b,op,xs)


def render(fs, prelude=""):
    for name,expected in PINS.items():
        data = [fs[name][k] for k in ("in","out","eff","body")]
        require(hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":")).encode()).hexdigest()
                == expected, name)
    index = old.graph(fs["vm_tail_index"], {}, {"%2":{"inst":True}},
        {"@get_inst":"p.get"},[6,"i64"],"i64",9,
        "indexBody (p : Ops) (again : List Nat → W → W) (a0 : List Nat) (a1 : W) : W",emit)
    debt = old.graph(fs["vm_tail_cost"], {},
        {"%1":{1:"loop",2:"invariant",3:"variant",4:"ins",5:"term"},
         "%2":{0:"tag",1:"result",2:"edge"}},
        {"@get_block":"block p", "@vm_tail_copies":"copies p", "@vm_tail_ref":"refers",
         "@"+MAP:"forward"},[2,"i64","i64",19,27,"i64","i64"],"i64",18,
        "debtBody (p : Ops) (again : Calculator) (a0 : Blocks) (a1 a2 : W) (a3 : Marks) "
        "(a4 : List Bool) (a5 a6 : W) : W",emit)
    site = old.graph(fs["vm_tail_site"], {}, {"%0":{4:"ins"},"%6":{"inst":True}},
        {"@get_block":"block p", "@get_inst":"p.get", "@vm_tail_index":"index p",
         "@vm_tail_cost":"debt p"}, [2,"i64"],30,4,
        "site (p : Ops) (a0 : Blocks) (a1 : W) : W × W",emit)
    proof = TEMPLATE.read_text().replace("-- BODIES",index+"\n"+debt).replace("-- SITE",site)
    return prelude+"\n"+proof+"".join("#print axioms TailSite."+n+"\n" for n in CLAIMS)


def change(fs,name,b,i,col,value):
    altered = {**fs, name:deepcopy(fs[name])}
    altered[name]["body"]["b"][b]["i"][i][col] = value
    return altered


def mutation(fs):
    return render(change(fs,"vm_tail_cost",2,5,2,0))


def controls(fs):
    rejected = []
    for name,b,i,j,value in [("vm_tail_ref",0,1,3,5), ("vm_tail_ref",2,0,3,6),
                             ("vm_tail_copies",2,2,3,96),("vm_tail_copies",4,0,3,2),
                             (MAP,4,2,3,2)]:
        try:
            render(change(fs,name,b,i,j,value))
        except AssertionError as exc:
            require(str(exc)==name,exc)
            rejected.append((name,b,i,j))
        else:
            raise AssertionError(("accepted changed site",name,b,i,j))
    return rejected
