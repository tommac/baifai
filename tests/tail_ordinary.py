"""Resource projection of ordinary vm_exec_inst routes in the tail-call VM.

Enumerate the acyclic SSA paths. Bind each successful reply to the provenance
of its store, through tuples, projections and block parameters. Payloads,
failure records, arena updates and data-dependent branches are arbitrary.
"""
from copy import deepcopy
from pathlib import Path

from guarantee_loaded import require, same
from tail_nested import EXEC_SIG, FIXED
from tail_cost import STORE

TEMPLATE = Path(__file__).with_suffix(".lean")
CLAIMS = ["slotFields", "iterateFields", "visitFields", "routeFields", "fuelStops",
          "otherFields", "otherStable", "otherSafe"]
MUTANT_CLAIM = "slotFields"
SCOPE = "ordinary_success_store_fields_under_inspected_paths_and_arbitrary_value_choices"

# The only helpers whose store projection can reach an ordinary success.
SINGLE = {"@vm_read_opd", "@vm_mk_i64", "@vm_mk_bytes", "@vm_mk_str", "@vm_mk_sum",
          "@vm_mk_list", "@vm_mk_tuple", "@vm_mk_map"}
ORDINARY = [1,2,3,*range(16,31),*range(32,42),48,49,50,*range(64,73),*range(80,92),120,127]
SEPARATE = {(96,):182, (112,):186, (113,114):191, (115,):208, (116,):216, (117,118,119):224}
READS = [
    {"p":[],"i":[[0,"list_new","i64"],[1,"call","@pos_or0","$3"]],"t":["jmp",[1,0,"$0","%0","%1"]]},
    {"p":["i64",97,0,"i64"], "loop":True,"dec":"^3",
     "i":[[2,"copy","^0"],[3,"copy","^1"],[4,"copy","^2"],[5,"copy","^3"],[6,"ge","%2","$3"]],
     "t":["br","%6",[2],[3]]},
    {"p":[],"i":[[7,"tup","%3","%4"]],"t":["ret","%7"]},
    {"p":[],"i":[[8,"call","@get_opd","$2","%2"],[9,"call","@vm_read_opd","%3","$1","%8","$4"],
                 [10,"proj",0,"%9"],[11,"proj",1,"%9"],[12,"list_push","%4","%11"],
                 [13,"wadd","%2",1],[14,"wsub","$3","%13"],[15,"call","@pos_or0","%14"]],
     "t":["jmp",[1,"%13","%10","%12","%15"]]},
]


def interface(fn):
    return [fn[k] for k in ("in","out","eff","body")]


def slot(fs):
    # Any change to a projected word is visible to the Lean field theorem.
    graph = interface(fs["vm_push_slot"])
    layout = graph[3]["b"][0]["i"][12]
    expected = deepcopy(FIXED["vm_push_slot"])
    expected[3]["b"][0]["i"][12][5:8] = layout[5:8]
    require(same(graph, expected), "ordinary slot shape")
    fields = []
    for arg in layout[2:]:
        row = graph[3]["b"][0]["i"][int(arg[1:])]
        if row[1] == "list_push":
            fields.append("a")
        else:
            require(row[1] == "proj" and row[3] == "$0", "ordinary store field")
            fields.append("s." + STORE[row[2]])
    return "def slot (s : Store) (a : Nat) : Store := Nested.rebuild " + " ".join(fields)


def helpers(fs):
    for name in ("vm_read_opd", "vm_mk_i64", "vm_mk_bytes", "vm_mk_str", "vm_mk_sum"):
        require(same(interface(fs[name]), FIXED[name]), "ordinary operand helper")
    require(same(interface(fs["vm_read_opds_loop"]), [[97,177,31,"i64",18],107,[],{"b":READS}]),
            "ordinary operand list")
    # Each of these leaf constructors either returns the input state or
    # projects it through vm_push_slot. Ignore construction of the value.
    for name in ("vm_mk_list", "vm_mk_map", "vm_mk_tuple"):
        fn = fs[name]
        blocks = fn["body"]["b"]
        require(fn["in"][0] == 97 and fn["out"] == 100 and not fn["eff"], name)
        if name == "vm_mk_tuple":
            require(len(blocks) == 4 and same(blocks[0]["t"], ["br","%1",[1],[2]])
                    and same(blocks[1], {"i":[[2,"tup","$0",0]],"p":[],"t":["jmp",[3,"%2"]]})
                    and same(blocks[2]["t"], ["jmp",[3,"%7"]])
                    and same(blocks[3], {"i":[[8,"copy","^0"]],"p":[100],"t":["ret","%8"]}),
                    "ordinary tuple edges")
            block, result = blocks[2], 7
        else:
            require(len(blocks) == 1 and same(blocks[0]["t"], ["ret","%4"]), "ordinary allocation exit")
            block, result = blocks[0], 4
        require(block["i"][-1][:4] == [result,"call","@vm_push_slot","$0"]
                and sum(inst[0] == result for inst in block["i"]) == 1, "ordinary allocation store")


def routes(fn):
    blocks = fn["body"]["b"]
    require(same(interface(fn)[:3], [EXEC_SIG,187,[]]) and len(blocks) == 259
            and same(blocks[0]["i"][4], [4,"proj",1,"$5"])
            and same(blocks[0]["i"][10], [10,"proj",7,"$5"])
            and same(blocks[0]["i"][-1], [18,"le","$0",16])
            and same(blocks[0]["t"], ["br","%18",[1],[2]]), "ordinary entry")
    reached, successes, constructors = set(), [], set()
    edges = []
    separate = {}

    def walk(pc, env, param=None):
        reached.add(pc)
        row = blocks[pc]
        require(set(row) == {"i","p","t"} and len(row["p"]) <= 1, "ordinary block shape")
        env = {**env, "^0":param}

        def read(x):
            return env.get(x) if isinstance(x, str) else None

        for dst, op, *args in row["i"]:
            result = None
            if op == "copy":
                result = read(args[0])
            elif op == "tup":
                result = tuple(map(read,args))
            elif op == "proj":
                parent = read(args[1])
                if isinstance(parent,tuple) and 0 <= args[0] < len(parent):
                    result = parent[args[0]]
            elif op == "inj" and args[1] == 187:
                result = ("reply",dst,args[0],read(args[2]))
            elif op == "call" and args[0] in SINGLE | {"@vm_read_opds_loop"}:
                origin = read(args[1])
                many = args[0] == "@vm_read_opds_loop"
                require(isinstance(origin,list), "ordinary untracked input store")
                if many:
                    require(args[3] == "%10" and read(args[4]) == "length", "ordinary operand count")
                constructors.add(args[0])
                result = (origin + [(dst,many)],None)
            elif op == "list_len" and args == ["%10"]:
                result = "length"
            env["%" + str(dst)] = result

        kind, value, *arms = row["t"]

        def go(target,arg=None):
            require(type(target) is int and pc < target < len(blocks), "ordinary non-forward edge")
            return walk(target,env,arg)
        if kind == "jmp":
            target, arg = value
            return go(target,read(arg))
        if kind in ("br","match"):
            a,b = arms if kind == "br" else arms[0]
            require(len(a) == len(b) == 1, "ordinary arm format")
            return f"(.branch {pc} {go(a[0])} {go(b[0])})"
        answer = read(value)
        require(kind == "ret" and isinstance(answer,tuple) and answer[0] == "reply",
                "ordinary reply provenance")
        _, site, tag, payload = answer
        if tag == 0:
            return f"(.stop {site})"
        require(tag == 1 and isinstance(payload,tuple) and len(payload) == 2
                and isinstance(payload[1],list), "ordinary success provenance")
        successes.append(site)
        chain = ",".join(f"⟨{reg},{str(many).lower()}⟩" for reg,many in payload[1])
        return f"(.give {site} [{chain}])"

    # Preserve the literal opcode comparisons, including disjunctions.
    # Calls and effects are consumed by Nested.run before this projection.
    pc = 2
    while pc != 256:
        reached.add(pc)
        row = blocks[pc]
        tests = {}
        for dst, op, x, y in row["i"]:
            if op == "eq" and x == "%4" and type(y) is int:
                tests["%"+str(dst)] = (y,)
            else:
                require(op == "or" and x in tests and y in tests, "ordinary opcode guard")
                tests["%"+str(dst)] = tests[x] + tests[y]
        kind, reg, (yes,), (no,) = row["t"]
        require(kind == "br" and reg in tests and pc < yes and pc < no, "ordinary dispatch edge")
        ids = tests[reg]
        if ids in SEPARATE:
            separate[ids] = yes
        else:
            require(len(ids) == 1, "ordinary opcode disjunction")
            edges.append((ids[0], walk(yes,{"$1":[]})))
        pc = no

    unknown = walk(pc,{"$1":[]})
    fuel = walk(1,{"$1":[]})
    require(fuel == "(.stop 26)" and unknown == "(.stop 1334)", "ordinary refusal")
    require([k for k,_ in edges] == ORDINARY and separate == SEPARATE, "ordinary opcode coverage")
    require(constructors == SINGLE | {"@vm_read_opds_loop"}, "missing ordinary constructor")
    require(reached == set(range(2,182)) | {1,183,187,192,209,217,*range(225,226),*range(241,259)},
            ("ordinary paths",sorted(reached)))
    code = "def routes (op : W) : Route :=\n"
    for opcode, tree in edges:
        code += f"  if op == {opcode} then {tree} else\n"
    return code + "  " + unknown, len(set(successes)), len(successes)


def render(fs, prelude):
    helpers(fs)
    code, _, _ = routes(fs["vm_exec_inst"])
    proof = TEMPLATE.read_text().replace("-- STORE", slot(fs)).replace("-- ROUTES", code)
    return prelude + "\n" + proof + "".join("#print axioms Ordinary." + n + "\n" for n in CLAIMS)


def controls(fs):
    checks = [
        ("vm_exec_inst",2,0,3,2,"ordinary opcode coverage"),
        ("vm_exec_inst",7,0,3,"$2","ordinary untracked input store"),
        ("vm_exec_inst",7,3,3,"%41","ordinary success provenance"),
        ("vm_exec_inst",86,0,2,"$4","ordinary operand count"),
        ("vm_read_opds_loop",3,2,2,1,"ordinary operand list"),
        ("vm_mk_tuple",1,0,2,0,"ordinary tuple edges"),
        ("vm_mk_map",0,4,3,"$1","ordinary allocation store"),
    ]
    for name,b,i,k,v,why in checks:
        changed = {**fs, name:deepcopy(fs[name])}
        changed[name]["body"]["b"][b]["i"][i][k] = v
        try:
            render(changed, "")
        except AssertionError as exc:
            require(str(exc) == why, (why,exc))
        else:
            raise AssertionError("accepted " + why)
    return [c[-1] for c in checks]


def mutation(fs):
    changed = {**fs, "vm_push_slot":deepcopy(fs["vm_push_slot"])}
    fields = changed["vm_push_slot"]["body"]["b"][0]["i"][12]
    fields[5],fields[6] = fields[6],fields[5]
    return render(changed, "")
