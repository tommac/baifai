"""Store provenance for eval_export argument conversion in the inspected guest.

For successful finite evaluations, induct on the call tree and each loop's
executed back edges. A caller can reuse the preservation rule only for a
checked callee, on a store already derived from the original one. Require
the entire mutually recursive family, including the sole allocator. This
checks a projection, not JSON typing, termination or memory availability.
"""
from copy import deepcopy
import hashlib
import json

from guarantee_loaded import require, same
from tail_nested import FIXED

ENTRY = "vals_from_json_tuple_loop"
PINS = {
    "val_from_json_map_one": "f9f2a0a6c8c66e55c2e3791d9a08cc83273409c0d4a2284b66aa2839227acc97",
    "val_from_json_node": "695f8ef1f0c7110588e6a188c84dc479248e8a7140e6852f89b8930f65c0cbbe",
    "val_from_json_strobj_one": "9c4ae38b546efe161c87d7fdd80e93cf26331d8cca6c820fe4d49965b4e24d43",
    "vals_from_json_list_loop": "ce34363aae804a7ffbdabdd45f30510df0e9bf0e8947994d1296be9b8902aacc",
    "vals_from_json_map_loop": "1cb873f8a985b5bf86f90f91ae0f6ae2fd387121e03b5b99878cf2949a0e45ca",
    "vals_from_json_strobj_loop": "362b57e4532d9cc1d49d22da05d4219b637b1f93a7788eeab39d139c52198c8f",
    "vals_from_json_tuple_loop": "5088a9258bf73495a3e75a19a8cf6dd4a5d3336d1f72558cf89dae488f59dfbc",
    "vm_mk_bytes": "bff197ae11d7864a6838045a4e48635f47a56f94ace3b30497d3d7947294632c",
    "vm_mk_i64": "8aa762154cd9fed09279b6e65390c5eea4ce8ad16f53ffc29ffda33e21329927",
    "vm_mk_list": "2fb6331ec5267f737acaec2ef700b64f43ab6e3937fba07d8022b330b68a9138",
    "vm_mk_map": "2b3c9ff65a386805a767cadab6ea8ddc8bd880cc1914a5663736078dde6b1470",
    "vm_mk_str": "e6e81a31618e3ebb1369af266f4bafd2e1d5cc40b4be275b1a39c4b6ad173c5b",
    "vm_mk_sum": "a6d23b77a3f3f8b7dc07b92a52b52960496e9d67d0e9dcfc72259fe40f02ed80",
    "vm_mk_tuple": "ae765183f2e71e4934de0894c50c060049715355fea87b25e90fa1d323772689",
    "vm_push_slot": "b810a04f1dad7b8202b8f8f6c13d40da3445cedf52f532c5d23a5e8eed407552",
}
# The seven conversion bodies and signatures are identical. Their recursive
# measures changed. Pin complete declarations for each whole family.
NODE_PINS = {**PINS,
    "val_from_json_map_one": "8f032009ee0a9114434623f6586c1131f644382f1d71c9636dec1a79698e67b3",
    "val_from_json_node": "f90c1556b3209257957820033ebe36e67259d6a21dd373960a909f7ed63b8cdc",
    "val_from_json_strobj_one": "96d81f5b5f9cc654aa1cc8a1dcdcfa81fe395edbf3d276965026d58ebe16a17d",
    "vals_from_json_list_loop": "c627b26b36e7b0ed52d1a28d8127aba562dd42f2cf96f6287e440c20ebd2c41b",
    "vals_from_json_map_loop": "e43aae3cdeb9a5eab1a80d82c49268791f01ae104379c0ef00916704e4750bc7",
    "vals_from_json_strobj_loop": "a329aee1dd14e8607c3beedbc923f248fd73622e5d0135a93110d3008fb49d5f",
    "vals_from_json_tuple_loop": "5b2b3f54f3c244af8590f5ff4a0f5215bf0d03987cf184629d3cfec78d664b8e",
}
CONVERTERS = {k for k in PINS if "_from_json_" in k}
ALLOCATORS = set(PINS) - CONVERTERS
OPAQUE = {"get_i","jnode_u","get_type_ent","get_map_i","get_s","bool_h","hex_decode",
          "pos_or0","is_inline_i64","inline_i64_h","vm_map_put_pairs"}
STATE = object()
RESULT = object()
UNION = object()


def inspect(fn):
    name = fn["bind"]
    blocks = fn["body"]["b"]
    arg = int(name in CONVERTERS)
    require(fn["eff"] == [] and fn["in"][arg] == 97 and fn["in"].count(97) == 1,
            "argument conversion signature")
    if name == "vm_push_slot":
        # Field zero is list_push of the slot. Fields 1 through 9 come
        # directly from their original indices, including both signed clocks.
        require(same([fn[k] for k in ("in","out","eff","body")], FIXED[name]), "slot fields")
        return dict(calls=[], blocks=1, success_paths=1, loop_edges=0)

    reached, calls, back, accepted = set(), set(), set(), []

    def walk(pc, env, params):
        reached.add(pc)
        b = blocks[pc]
        require(len(b["p"]) == len(params), "argument arity")
        env = {**env, **{"^"+str(i):value for i,value in enumerate(params)}}

        def read(key):
            return env.get(key) if isinstance(key,str) else None

        for dst, op, *xs in b["i"]:
            value = None
            if op == "copy":
                value = read(xs[0])
            elif op == "tup":
                value = tuple(map(read,xs))
            elif op == "proj":
                parent = read(xs[1])
                if isinstance(parent,tuple):
                    value = parent[xs[0]]
            elif op == "inj":
                require(xs[1] == fn["out"] and xs[0] in (0,1), "argument result tag")
                value = (UNION,xs[0],read(xs[2]))
            elif op in ("call","call_self"):
                callee = name if op=="call_self" else xs.pop(0).removeprefix("@")
                if callee in PINS:
                    calls.add(callee)
                    require(read(xs[int(callee in CONVERTERS)]) is STATE, "argument call store")
                    # Constructors return (Store, value). Converters wrap it
                    # in a success arm and may instead return an error.
                    value = RESULT if callee in CONVERTERS else (STATE,None)
                else:
                    require(callee in OPAQUE and all(read(x) is not STATE for x in xs),
                            "untracked argument helper")
            env["%"+str(dst)] = value

        term,x,*arms = b["t"]

        def edge(to, values=()):
            require(type(to) is int and 0 <= to < len(blocks), "argument edge")
            if blocks[to].get("loop"):
                require(to == 1 and blocks[to]["p"][1] == 97 and values[1] is STATE,
                        "argument loop store")
                if to <= pc:
                    back.add((pc,to))
                    return
                # At the loop header know only that the store is preserved.
                values = (None,STATE,None,None)
            require(to > pc, "argument cycle")
            walk(to,env,values)

        if term == "jmp":
            edge(x[0],tuple(map(read,x[1:])))
        elif term == "br":
            for (target,) in arms:
                edge(target)
        elif term == "match":
            (left,), (right,) = arms[0]
            require(read(x) is RESULT or read(x) is None, "argument case")
            edge(left,(None,))
            edge(right,((STATE,None) if read(x) is RESULT else None,))
        else:
            require(term == "ret", "argument return")
            out = read(x)
            if name in CONVERTERS:
                require(isinstance(out,tuple) and out[0] is UNION, "argument sum")
                if out[1] == 0:
                    return
                out = out[2]
            require(isinstance(out,tuple) and len(out)==2 and out[0] is STATE, "argument result store")
            accepted.append(pc)

    walk(0,{"$"+str(arg):STATE},())
    require(reached == set(range(len(blocks))) and accepted, "argument graph coverage")
    require(len(back) == int(name.endswith("_loop")), "argument loop coverage")
    return dict(calls=sorted(calls), blocks=len(reached), success_paths=len(accepted), loop_edges=len(back))


def validate(fs, node=False):
    rows = {}
    for name,pin in (NODE_PINS if node else PINS).items():
        fn = fs[name]
        require(fn["bind"]==name,"argument binding")
        rows[name] = inspect(fn)
        raw = json.dumps(fn,sort_keys=True,separators=(",",":")).encode()
        require(hashlib.sha256(raw).hexdigest() == pin,"argument graph digest")
        rows[name]["sha256"] = pin
    # Nothing outside this closed family may furnish a successful store.
    reached, pending = set(), [ENTRY]
    while pending:
        name = pending.pop()
        if name not in reached:
            reached.add(name)
            pending.extend(rows[name]["calls"])
    require(reached == set(PINS), "incomplete argument conversion family")
    return rows


def controls(fs, node=False):
    mutations = [
        ("vm_push_slot",0,5,2,4,"slot fields"),
        ("vm_push_slot",0,12,8,"%9","slot fields"),
        ("vm_mk_i64",1,1,2,"$1","argument result store"),
        ("vm_mk_tuple",2,4,3,"$1","argument call store"),
        ("val_from_json_node",67,2,3,"$2","argument call store"),
        ("val_from_json_node",69,1,2,1,"argument call store"),
        ("val_from_json_map_one",6,6,2,"%23","argument result store"),
        ("val_from_json_strobj_one",2,6,2,"%7","argument result store"),
        ("vals_from_json_list_loop",5,0,2,1,"argument loop store"),
        ("vals_from_json_map_loop",5,0,2,1,"argument loop store"),
        ("vals_from_json_strobj_loop",5,0,2,1,"argument loop store"),
        (ENTRY,5,0,2,1,"argument loop store"),
        (ENTRY,3,3,2,"@vm_state_new","untracked argument helper"),
        (ENTRY,5,3,3,2,"argument graph digest")]
    rejected = []
    for name,b,i,col,value,msg in mutations:
        changed = {**fs,name:deepcopy(fs[name])}
        changed[name]["body"]["b"][b]["i"][i][col] = value
        try:
            validate(changed, node)
        except AssertionError as exc:
            require(str(exc) == msg,(name,b,i,col,exc))
            rejected.append((name,b,i,col))
        else:
            raise AssertionError(("accepted changed allocation",name,b,i,col))
    return rejected
