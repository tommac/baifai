"""Independent kernel and regression checks of the two pinned VM images.

Requires the reference commit. Guest parsing, inspection, IR projection and
the primitive operation meanings are trusted. No stored proof result is read.
"""
import base64
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from guarantee_loaded import VERSION, VM_232, VM_NODE, tail_profile
from guarantees import LOW, HIGH, digest, require
from self_proof import same, control
from vm_registers import COMPILER
from zero_cases import FORGED

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "toolchain/vm_host.bfc"
THEORY = Path(__file__).with_suffix(".lean")
CASES = THEORY.with_suffix(".bfc")
REFERENCE = "81a809ac306981ce71cb7b552f461eb8424b51c2"
CLAIMS = ("unguarded", "guarded", "rankFits", "bisect", "lastPush", "leb", "spend", "search",
          "diagonalCollect", "renameExact", "visitId", "regionExact", "loopExact", "compression",
          "failedScan", "scanExact", "blockScan", "densePath", "roundCounter", "lebInvariant",
          "countInit", "countStep", "countDown", "boundOnce", "scannerStep", "scannerGuard", "escapeDigit")


def block(rows, end, *params, **attrs):
    return dict(i=rows, t=end, p=list(params), **attrs)


def reg(i):
    return "%" + str(i)


def compression(old, new):
    # Check each input, operation, output and jump. The proof then treats
    # the identical round as an arbitrary shared deterministic operation.
    body, = old["sha256_round_one"]["body"]["b"]
    rows = body["i"]
    projections = [[i, "proj", i, "$0"] for i in range(8)]
    require(same(rows[:8], projections) and len(rows) == 41
            and same(rows[-1], [40, "tup", "%39", "%0", "%1", "%2", "%37", "%4", "%5", "%6"])
            and same(body["t"], ["ret", "%40"]), "reference round")
    require(same(old["sha256_compress"]["body"]["b"], [
        block([], ["jmp", [1, 0, "$0", 64]]),
        block([[0,"copy","^0"], [1,"copy","^1"], [2,"copy","^2"], [3,"ge","%0",64]],
              ["br","%3",[2],[3]], "i64",194,"i64",loop=True,dec="^2"),
        block([[4,"call","@sha256_add_h8","$0","%1"]], ["ret","%4"]),
        block([[5,"call","@sha256_round_one","%1","%0","$1","$2"],
               [6,"wadd","%0",1], [7,"wsub",64,"%6"]], ["jmp",[1,"%6","%5","%7"]])
    ]), "reference compression")
    env = {"$1":"%8", "$2":"$1", "$3":"$2", **{reg(i):reg(i+9) for i in range(8)}}
    step = []
    for i, op, *args in rows[8:-1]:
        require(op in {"call","bit_xor","bit_and","wadd"} and
                (op != "call" or args[0] in ("@get_i","@rotr32")), "round opcode")
        step.append([i+12, op, *(env.get(a, a) for a in args)])
        env[reg(i)] = reg(i+12)
    step.extend([[52,"wadd","%8",1], [53,"wsub",64,"%52"]])
    require(same(new["sha256_compress"]["body"]["b"], [
        block(projections, ["jmp",[1,0,*map(reg,range(8)),64]]),
        block([[8+i,"copy","^"+str(i)] for i in range(9)] + [[17,"ge","%8",64]],
              ["br","%17",[2],[3]], *(["i64"]*10), loop=True,dec="^9"),
        block([[18,"tup",*map(reg,range(9,17))],[19,"call","@sha256_add_h8","$0","%18"]],
              ["ret","%19"]),
        block(step, ["jmp",[1,"%52",*(env[a] for a in rows[-1][2:]),"%53"]])
    ]), "scalar loop differs from the reference")


def canonical(old, new):
    name = "canonicalize_region"
    # The old CFG is the else arm, with four extra registers and two
    # additional predecessor blocks. Its return goes through one new join.
    expected = [
        block([[0,"call","@r_dense","$0"],[1,"proj",1,"%0"]], ["match","%1",[[1],[2]]]),
        block([[2,"copy","^0"]], ["jmp",[9,"$0"]], "unit")]
    def rename(v):
        return reg(int(v[1:])+4) if isinstance(v, str) and v.startswith("%") else v
    for i, b in enumerate(old[name]["body"]["b"]):
        rows = [[r+4, op, *map(rename, args)] for r,op,*args in b["i"]]
        tag, *args = b["t"]
        if tag == "ret":
            end = ["jmp",[9,rename(args[0])]]
        else:
            require(tag in ("br","jmp"), "reference fallback")
            end = [tag, *([v[0]+2,*map(rename,v[1:])] if isinstance(v,list) else rename(v) for v in args)]
        if i == 0:
            rows.insert(0, [3,"copy","^0"])
        expected.append(block(rows,end,*(["i64"] if i == 0 else b["p"])))
    expected.append(block([[14,"copy","^0"]], ["ret","%14"], 2))
    require(same(new[name]["body"]["b"],expected), "wrong guard, original value or fallback")


def measure(t, k):
    """Exact lowering of rank in vm_node.lean, including both arms of ssub."""
    blocks, rows, arg = [], [], "$0"
    if t:
        rows.append([0,"wsub",arg,t])
        arg = "%0"
    n = len(rows)
    d = k-t
    if d:
        # d is positive. Only the low saturation branch can be reached.
        blocks = [
            block(rows+[[n,"lt",d,0]], ["br",reg(n),[1],[2]]),
            block([[n+1,"add",HIGH,d],[n+2,"gt",arg,reg(n+1)]], ["br",reg(n+2),[3],[4]]),
            block([[n+3,"gt",d,0]], ["br",reg(n+3),[5],[6]]),
            block([], ["jmp",[9,HIGH]]),
            block([[n+4,"wsub",arg,d]], ["jmp",[9,reg(n+4)]]),
            block([[n+5,"add",LOW,d],[n+6,"lt",arg,reg(n+5)]], ["br",reg(n+6),[7],[8]]),
            block([], ["jmp",[9,arg]]),
            block([], ["jmp",[9,LOW]]),
            block([[n+7,"wsub",arg,d]], ["jmp",[9,reg(n+7)]])]
        rows, arg, n = [[n+8,"copy","^0"]], reg(n+8), n+9
    rows += [[n,"lt",arg,t],[n+1,"sel",reg(n),t,arg],
             [n+2,"gt",reg(n+1),HIGH],[n+3,"sel",reg(n+2),HIGH,reg(n+1)]]
    return {"b":blocks+[block(rows,["ret",reg(n+3)],*(["i64"] if d else []))]}


def reachable(start, graph):
    queue, seen = [start], set()
    while queue:
        v = queue.pop()
        if v not in seen:
            seen.add(v)
            queue.extend(graph[v])
    return seen


def guarded_blocks(bs, k):
    # A recursive call is guarded only if removing the false edge of
    # fuel<=limit (possibly OR another failure) makes that call unreachable.
    graph, cuts = {}, []
    for pc, b in enumerate(bs):
        tag, *args = b["t"]
        edges = {"jmp":args, "br":args[1:], "ret":[], "match":args[-1]}[tag]
        graph[pc] = [e[0] for e in edges]
        if tag == "br":
            checked = set()
            for dst,op,*xs in b["i"]:
                if (op == "le" and xs[0] == "$0" and type(xs[1]) is int and xs[1] >= 2*k
                        or op == "or" and any(x in checked for x in xs)):
                    checked.add(reg(dst))
            if args[0] in checked:
                cuts.append(pc)
    for pc in cuts:
        graph[pc] = graph[pc][:1]
    return set(graph) - reachable(0, graph)


def fuel(old, new):
    names = {n for n in old if not same(old[n].get("dec"), new[n].get("dec"))} - {"search_failures"}
    require(len(names) == 60, "unexpected number of rank changes")
    graph = {n:{r[2][1:] for b in f["body"]["b"] for r in b["i"] if r[1]=="call"}
             for n,f in new.items()}
    reach = {n:reachable(n,graph) for n in names}
    ranks = {json.dumps(measure(t,k),sort_keys=True):(t,k) for k in range(8) for t in range(k+1)}
    tiers = {n:ranks.get(json.dumps(new[n]["dec"], sort_keys=True)) for n in names}
    require(all(tiers.values()), "unsupported measure lowering")
    edges = 0
    for n in sorted(names):
        t,k = tiers[n]
        require(new[n]["in"][0]=="i64" and same(old[n]["body"],new[n]["body"]), n)
        bs = new[n]["body"]["b"]
        cut = guarded_blocks(bs,k) if t==0 else set()
        defs = {reg(r[0]):r[1:] for b in bs for r in b["i"]}
        for pc,b in enumerate(bs):
            for row in b["i"]:
                if row[1] != "call":
                    continue
                dest = row[2][1:]
                if n not in (reach[dest] if dest in reach else reachable(dest,graph)):
                    continue
                require(dest in names, "missing SCC member")
                u,m = tiers[dest]
                arg = defs.get(row[3], [])
                require(k==m and len(arg)==3 and arg[0] in ("sub","wsub") and arg[1]=="$0"
                        and type(arg[2]) is int and
                        ((t==0 and pc in cut and arg[2] in (1,2)) or
                         (u<t and arg[2]==1 and arg[0]=="wsub")), (n,pc,dest,arg))
                edges += 1
    return edges


# 123 named loop observations from the untouched VM under the 2.3.3 verifier.
COUNTERS = """
affected_tests_bfs aliases_for_node_loop aliases_to_wire_map_loop arena_init_u8_loop
bfs_enqueue_succs blocks_have_holes blocks_have_loop_dec blocks_to_json_loop bootstrap_corpus_loop
brts_to_json_list_loop build_cfg_edges build_type_index_loop bytes_cmp_loop bytes_list_contains
bytes_list_hex_loop cfg_edges_brts_loop check_total_proven_flag_loop chk_branch_args_loop
chk_match_arms_loop chk_prescan_blocks chk_prescan_insts collect_aliased_tests_loop
collect_block_regs collect_blocks_deps collect_insts_deps collect_region_regs
collect_unaliased_tests_loop compute_reachable_bfs decode_guest_raw_args_loop diags_to_json_loop
dom_fixpoint_loop dom_intersect_preds dom_pass_blocks enqueue_node_deps expand_blocks_arr_loop
expand_decls_arr_loop expand_insts_arr_loop filter_test_nodes_loop find_direct_callers
find_inst_by_dst_in_insts find_inst_by_dst_in_region first_diff_offset_loop gather_scc_nodes
graph_nodes_loop hash_blob_map_loop hash_blocks_loop hash_brts_loop hash_i64_seq_loop
hash_insts_loop hash_opds_raw_loop hex_decode_loop hex_encode i64_list_to_json_loop init_dom_sets
insts_have_holes insts_to_json_loop intersect_bool_lists is_all_hex_loop json_join_loop
json_obj_map_loop json_obj_pairs_loop json_str_loop make_bool_list make_empty_ilists
match_hex_prefix_nodes mock_map_to_json_loop node_cycle_bfs nodes_have_any_effects_loop
nodes_have_holes_loop nodes_to_wire_list_loop non_dom_enqueue non_dom_reach_bfs
opds_to_json_list_loop pairs_keys_loop pairs_remove_at_loop precompute_module_doms_loop
precompute_type_pool_loop prepend_i program_id_aliases_loop program_id_nids_loop
query_callers_json_loop query_deps_json_loop query_tests_json_loop r_aliases_loop r_blobs_loop
r_blocks_n_loop r_brts_n_loop r_certs_loop r_i64_list_loop r_insts_n_loop r_mock_map_loop
r_nids_n_loop r_nodes_loop r_operands_n_loop r_strings_loop r_type_refs_loop r_types_loop
reg_env_read_opds_loop regs_pad_uninit remap_blocks_loop remap_brts_loop remap_insts_loop
remap_opds_loop replay_guest_tests_loop resolve_targets_filter_loop run_tests_exec_loop
scc_hash_members_loop scc_member_ids_loop sha256_blocks sha256_pad_zeros str_join_comma_loop
str_join_pipe_loop str_list_to_json_loop test_exec_jsons_loop trace_node_steps_map_loop
types_list_eq_loop vm_pop_frame_loop vm_read_opds_loop witness_frames_loop witness_locals_bparams
witness_locals_params witness_locals_regs witness_operands_loop
""".split()


def counter(fn):
    """Check the progress projection only. Refuse other shapes, even dead edges."""
    bs = fn["body"]["b"]
    name = fn["bind"]
    require([i for i,b in enumerate(bs) if b.get("loop")]==[1], name)
    head = bs[1]
    d = int(head["dec"][1:])
    require(head["dec"]=="^"+str(d) and 0<=d<len(head["p"]) and head["p"][d]=="i64",name)
    defs = {reg(r[0]):(pc,r[1:]) for pc,b in enumerate(bs) for r in b["i"]}
    require(len(defs)==sum(len(b["i"]) for b in bs),name)

    def expr(v, pc):
        if type(v) is int or isinstance(v,str) and v.startswith("$"):
            return v
        if isinstance(v,str) and v.startswith("^"):
            require(pc==1, "wrong loop parameter")
            return v
        require(v in defs,name)
        src,(op,*args) = defs[v]
        if op=="copy":
            return expr(args[0],src)
        if op=="call":
            require(args[0]=="@pos_or0",name)
            op,args = "pos",args[1:]
        return (op,*(expr(x,src) for x in args))

    graph, incoming = {}, []
    for pc,b in enumerate(bs):
        tag,*xs = b["t"]
        edges = {"ret":[], "jmp":xs, "br":xs[1:], "match":xs[-1]}[tag]
        graph[pc] = [e[0] for e in edges]
        for edge in edges:
            require(edge[0]!=0,name)
            if edge[0]==1:
                require(tag=="jmp" and len(edge)==len(head["p"])+1,name)
                incoming.append((pc,edge[1:]))
    require(bs[0]["t"][0]=="jmp" and head["t"][0]=="br" and len(incoming)>1
            and incoming[0][0]==0 and set(graph)==reachable(0,graph),name)
    # An exit cannot reach a back edge. Removing the header must leave
    # an acyclic graph, so every repetition visits the checked branch.
    require(1 not in reachable(graph[1][0],graph),name)
    cut = graph.copy()
    cut[1] = []
    require(all(pc not in reachable(child,cut) for pc in cut for child in cut[pc]),name)
    _,initial = incoming[0]
    cond = expr(head["t"][1],1)
    start = expr(initial[d],0)
    debt = ("le",head["dec"],0)
    if cond==debt or (cond[0]=="or" and debt in cond[1:]):
        require(start[0]=="pos", name)
        less = ("wsub",head["dec"],1)
        for pc,args in incoming[1:]:
            require(expr(args[d],pc) in (less,("pos",less)),name)
        return "countdown"
    require(cond[0]=="ge" and len(cond)==3 and d>0,name)
    _,index,n = cond
    require(isinstance(n,str) and n.startswith("$") or n==("bytes_len","$0"),name)
    if index==("list_len","^0"):
        require(initial[0]=="$0" and start==("pos",("wsub",n,("list_len","$0"))),name)
        for pc,args in incoming[1:]:
            require(expr(args[0],pc)==("list_push","^0",-2)
                    and expr(args[d],pc)==("pos",("wsub",n,("list_len",expr(args[0],pc)))),name)
        return "list"
    i = initial[0]
    require(index=="^0" and head["p"][0]=="i64" and type(i) is int and i in (0,1)
            and start==("pos",n if i==0 else ("wsub",n,1)),name)
    inc = ("wadd","^0",1)
    for pc,args in incoming[1:]:
        require(expr(args[0],pc)==inc and expr(args[d],pc) in (("pos",("wsub",n,inc)),("wsub",n,inc)),name)
    return "counted"


def counters(fs):
    require(same(fs["pos_or0"]["body"]["b"],[
        block([[0,"lt","$0",0]],["br","%0",[1],[2]]),
        block([],["jmp",[3,0]]), block([],["jmp",[3,"$0"]]),
        block([[1,"copy","^0"]],["ret","%1"],"i64")]),"positive part")
    require(len(set(COUNTERS))==len(COUNTERS)==123,"changed loop scope")
    kinds = [counter(fs[n]) for n in COUNTERS]
    require(kinds.count("counted")==116 and kinds.count("countdown")==6 and kinds.count("list")==1,
            "changed loop class")
    for name,pc,col,value in [("json_str_loop",7,1,0),("node_cycle_bfs",7,-1,0),
                              ("hash_insts_loop",0,1,-1),("sha256_blocks",3,-1,0)]:
        fn = deepcopy(fs[name])
        fn["body"]["b"][pc]["t"][1][col] = value
        control(lambda:counter(fn),name)
    wrong = deepcopy(fs["collect_region_regs"])
    wrong["body"]["b"][1]["t"][2:] = [[3],[2]]
    control(lambda:counter(wrong),"return via exit branch")




def remove(bs, substitutions):
    """Delete only listed rows and reconnect their uses. Keep every edge."""
    wiring = {}
    for b in bs:
        keep = []
        for row in b["i"]:
            old = reg(row[0])
            if old in substitutions:
                wiring[old] = wiring[substitutions[old]]
            else:
                row[0] = len(wiring) - sum(k in substitutions for k in wiring)
                wiring[old] = reg(row[0])
                keep.append(row)
        b["i"] = keep

    def apply(obj):
        if isinstance(obj, list):
            return [apply(x) for x in obj]
        return wiring.get(obj, obj)
    for b in bs:
        b["i"] = apply(b["i"])
        b["t"] = apply(b["t"])


def hoisted(old, new):
    # The original raw count may be negative. Only replace its use in
    # i>=n and in the rank, never in the computation of a result.
    bs = deepcopy(old["body"]["b"])
    start,header = bs[:2]
    bound = start["t"][1][-1]
    n,op,callee,raw = start["i"][-1]
    require(op=="call" and callee=="@pos_or0" and reg(n)==bound,old["bind"])
    cmp = header["i"][-1]
    require(cmp[1]=="ge" and cmp[-1]==raw and header["t"][1]==reg(cmp[0]),old["bind"])
    gone = {}
    if old["bind"]=="hex_encode":
        require(same(start["i"][0],[0,"bytes_len","$0"]) and raw=="%0",old["bind"])
        gone[bound] = raw
    cmp[-1] = bound
    for b in bs[2:]:
        if b["t"][0]!="jmp" or b["t"][1][0]!=1:
            continue
        step,call = b["i"][-2:]
        require(same(call[1:],["call","@pos_or0",reg(step[0])]) and step[1:3]==["wsub",raw]
                and b["t"][1][-1] in (reg(step[0]),reg(call[0])),old["bind"])
        step[2] = bound
        gone[reg(call[0])] = reg(step[0])
    remove(bs,gone)
    require(same(bs,new["body"]["b"]), ("count hoist changed another operation", old["bind"]))


def scanner(old, new):
    # The only three additions removed computed distance + 1.
    bs = deepcopy(old["body"]["b"])
    gone = {}
    for pc in (0,11,13):
        sub,add,pos = bs[pc]["i"][-3:]
        require(sub[1:3]==["wsub","$2"] and same(add[1:],["wadd",reg(sub[0]),1])
                and same(pos[1:],["call","@pos_or0",reg(add[0])])
                and bs[pc]["t"][1][-1]==reg(pos[0]),"scanner measure")
        gone[reg(add[0])] = reg(sub[0])
    remove(bs,gone)
    require(same(bs,new["body"]["b"]),"scanner behavior changed")




def cursor_paths(fs):
    """Match scannerStep to whitespace, digit, ordinary and escaped byte edges."""
    def body(n):
        return fs[n]["body"]["b"]
    require(same(body("byte_u"),[
        block([[0,"byte_at","$0","$1"]],["match","%0",[[1],[2]]]),
        block([[1,"copy","^0"]],["jmp",[3,0]],"unit"),
        block([[2,"copy","^0"]],["jmp",[3,"%2"]],"i64"),
        block([[3,"copy","^0"]],["ret","%3"],"i64")]),"missing byte must give zero")
    require(same(body("json_is_ws"),[block([[0,"eq","$0",32],[1,"eq","$0",9],[2,"or","%0","%1"],
                 [3,"eq","$0",10],[4,"eq","$0",13],[5,"or","%3","%4"],[6,"or","%2","%5"]],
                 ["ret","%6"])]),"whitespace")
    for name,bound,idx,pc,guards,arm,jumps in [
        ("json_skip_ws","%0",3,3,[[6,"call","@byte_u","$0","%3"],[7,"call","@json_is_ws","%6"]],0,[4]),
        ("json_parse_int_loop","$2",2,3,[[10,"call","@byte_u","$0","%2"],[11,"ge","%10",48],
              [12,"le","%10",57],[13,"and","%11","%12"]],0,[6]),
        ("json_parse_str_loop","$2",3,5,[[15,"call","@byte_u","$0","%3"],[16,"lt","%15",32]],1,[11,13])]:
        bs = body(name)
        graph = {}
        for i,b in enumerate(bs):
            tag,*args = b["t"]
            graph[i] = [e[0] for e in {"jmp":args,"br":args[1:],"match":args[-1],"ret":[]}[tag]]
        require([i for i in graph if 1 in graph[i]]==[0,*jumps] and
                all(0 not in v for v in graph.values()) and graph[0]==[1],name)
        d = int(bs[1]["dec"][1:])
        require(bs[1]["dec"]=="^"+str(d) and bs[0]["t"][1][1]=="$1" and
                same(bs[1]["i"][0],[idx,"copy","^0"]) and bs[1]["i"][-1][1:]==["ge",reg(idx),bound]
                and bs[1]["t"][:2]==["br",reg(bs[1]["i"][-1][0])] and
                same(bs[pc]["i"],guards) and bs[pc]["t"][:2]==["br",reg(guards[-1][0])], name)
        if bound=="%0":
            require(same(bs[0]["i"][0],[0,"bytes_len","$0"]),name)
        for branch,side in ((1,1),(pc,arm)):
            cut = {**graph,branch:[graph[branch][1-side]]}
            require(set(jumps).isdisjoint(reachable(0,cut)), "unguarded scan edge")
        for i in [0,*jumps]:
            x, y = bs[i]["i"][-2:]
            dst = bs[i]["t"][1]
            require(x[1:]==["wsub",bound,dst[1]] and y[1:]==["call","@pos_or0",reg(x[0])]
                    and reg(y[0])==dst[d+1],name)
            if i==0:
                continue
            if i==13:
                require(same(bs[10]["i"][-2:],[[28,"wadd","%3",1],[29,"call","@json_decode_escape","$0","%28"]])
                        and same(bs[10]["t"],["match","%29",[[12],[13]]])
                        and [j for j in graph if 13 in graph[j]]==[10]
                        and same(bs[i]["i"][1],[35,"proj",1,"^0"]) and dst[1]=="%35",name)
            else:
                step = bs[i]["i"][-3]
                require(same(step[1:],["wadd",reg(idx),1]) and reg(step[0])==dst[1],name)

    # The three possible successful escape lengths include the backslash.
    esc, h, digit = map(body, ("json_decode_escape","json_read_hex4","decode_hex_nibble"))
    require(same(esc[2]["i"][-3:-1], [[4,"call","@byte_u","$0","$1"],[5,"wadd","$1",1]]),"escape")
    for pc,ch in zip(range(2,18,2),[34,92,47,98,102,110,114,116]):
        row = esc[pc]["i"][-1]
        require(same(row[1:],["eq","%4",ch]) and same(esc[pc]["t"],["br",reg(row[0]),[pc+1],[pc+2]]),"simple escape")
    require([(i,r[-1]) for i,b in enumerate(esc) for r in b["i"] if r[1]=="tup"]
            ==[(i,"%5") for i in range(3,18,2)]+[(29,"%75"),(34,"%44")],"escape cursor")
    require(same(esc[19]["i"][-1],[39,"call","@json_read_hex4","$0","%5"])
            and same(esc[22]["i"][1],[44,"wadd","%5",4])
            and same(esc[25]["i"][-2:],[[60,"wadd","%44",2],[61,"call","@json_read_hex4","$0","%60"]])
            and [75,"wadd","%44",6] in esc[29]["i"],"unicode cursor")
    require(same(h[8]["i"][-3:],[[25,"wadd","$1",3],[26,"call","@byte_u","$0","%25"],
                [27,"call","@decode_hex_nibble","%26"]]) and same(h[8]["t"],["match","%27",[[9],[10]]])
            and [i for i,b in enumerate(h) for r in b["i"] if r[1:3]==["inj",1]]==[10],"last hex digit")
    for pc,lo,hi in ((0,48,57),(2,97,102),(4,65,70)):
        a,b,c = digit[pc]["i"]
        require(same(a[1:],["ge","$0",lo]) and same(b[1:],["le","$0",hi])
                and c[1:]==["and",reg(a[0]),reg(b[0])] and
                same(digit[pc]["t"],["br",reg(c[0]),[pc+1],[pc+2]]),"digit bounds")


def index_measures(fs):
    # The wrapping width represents b-a as an unsigned word when a<b.
    # Check the logical shifts, both halves, and the actual incoming ranks.
    bs = fs["vm_map_bsearch_loop"]["body"]["b"]
    def width(i, a, b):
        return [[i,"wsub",b,a], [i+1,"ushr",reg(i),2], [i+2,"eq",reg(i+1),0],
                [i+3,"wadd",reg(i+1),3], [i+4,"sel",reg(i+2),reg(i),reg(i+3)]]
    def mid(i):
        return [[i,"wsub","%6","%5"],[i+1,"ushr",reg(i),1],[i+2,"wadd","%5",reg(i+1)]]
    require(len(bs)==6 and same(bs[0],block(width(0,"$3","$4"),["jmp",[1,"$3","$4","%4"]]))
            and same(bs[1],block([[5,"copy","^0"],[6,"copy","^1"],[7,"copy","^2"],[8,"ge","%5","%6"]],
                                  ["br","%8",[2],[3]],"i64","i64","i64",loop=True,dec="^2"))
            and bs[2]["t"][0]==bs[4]["t"][0]=="ret" and same(bs[3]["t"],["br","%18",[4],[5]])
            and all(same(bs[j]["i"][:3],mid(i)) for j,i in [(3,10),(4,19),(5,23)])
            and same(bs[5]["i"][9:], [[32,"wadd","%25",1],[33,"sel","%31","%32","%5"],
                                      [34,"sel","%31","%6","%25"]] + width(35,"%33","%34"))
            and same(bs[5]["t"],["jmp",[1,"%33","%34","%39"]]), "bisect interval")
    bs = fs["pairs_insert_at_loop"]["body"]["b"]
    require(len(bs)==9 and same(bs[0]["i"][-1],[1,"call","@pos_or0","$1"])
            and same(bs[1],block([[2,"copy","^0"],[3,"copy","^1"],[4,"copy","^2"],[5,"gt","%2","$1"]],
                                 ["br","%5",[2],[3]],"i64",31,"i64",loop=True,dec="^2"))
            and same([b["t"] for b in bs], [
                ["jmp",[1,0,"%0","%1"]],["br","%5",[2],[3]],["ret","%3"],["br","%6",[4],[5]],
                ["jmp",[6,"%7"]],["jmp",[6,"%12"]],["br","%14",[7],[8]],["ret","%13"],
                ["jmp",[1,"%15","%13","%17"]]])
            and same(bs[6]["i"],[[13,"copy","^0"],[14,"eq","%2","$1"]])
            and same(bs[8]["i"],[[15,"wadd","%2",1],[16,"wsub","$1","%15"],[17,"call","@pos_or0","%16"]]),
            "last pair must return before increment")
    for name,n,i,acc in (("r_uleb_step",5,26,"%21"),("r_sleb_step",10,30,"%22")):
        f = fs[name]
        bs = f["body"]["b"]
        dec = block([[0,"wsub",n,"$2"],[1,"lt","%0",0],[2,"sel","%1",0,"%0"],
                     [3,"gt","%2",n],[4,"sel","%3",n,"%2"]],["ret","%4"])
        require(same(f["dec"],dict(b=[dec])) and same(bs[0],block(
                [[0,"lt","$2",0],[1,"ge","$2",n],[2,"or","%0","%1"]],["br","%2",[1],[2]]))
                and same(bs[4]["i"][3],[11,"wmul",7,"$2"])
                and same(bs[8]["i"],[[i,"wadd","$2",1],[i+1,"call_self","$0","%10",reg(i),acc]])
                and [j for j,b in enumerate(bs) for r in b["i"] if r[1]=="call_self"]==[8]
                and same(bs[1]["t"],["jmp",[len(bs)-1,"%5"]]) and bs[-1]["t"][0]=="ret", name)


def check_projection(before, after):
    def table(mod):
        by_name = {f["bind"]:f for f in mod["declarations"]}
        require(len(by_name)==len(mod["declarations"])==752 and not mod.get("omitted"), "incomplete VM")
        return by_name
    old,new = table(before), table(after)
    require(old.keys()==new.keys() and same(before["type_pool"],after["type_pool"])
            and same(before["aliases"],after["aliases"]), "type or name change")
    edits = {"vm_map_bsearch_loop", "pairs_insert_at_loop", "take_parts", "take_text",
             "slot_add", "scope_add", "r_uleb_step", "r_sleb_step", "canonicalize_region",
             "sha256_compress"}
    moved = {n for n in COUNTERS if not same(old[n]["body"],new[n]["body"])}
    require(len(moved)==112, "unexpected set of bound changes")
    edits |= moved | {"json_parse_str_loop"}
    for n in moved:
        hoisted(old[n],new[n])
    scanner(old["json_parse_str_loop"],new["json_parse_str_loop"])
    for n,f in old.items():
        require(same({k:v for k,v in f.items() if k not in ("body","dec")},
                     {k:v for k,v in new[n].items() if k not in ("body","dec")}), n)
        require(same(f["body"],new[n]["body"]) == (n not in edits), n)
    cursor_paths(new)
    broken = deepcopy(new["json_parse_int_loop"])
    broken["body"]["b"][3]["i"][1][3] = 0
    control(lambda:cursor_paths({**new,"json_parse_int_loop":broken}),"false digit guard")
    counters(old)
    # hoisted checks all changes to the proved originals, including
    # non-rank instructions and every incoming arm. The other headers
    # must still have the original bodies.
    for n in set(COUNTERS)-moved:
        counter(new[n])
    broken = deepcopy(new["hash_insts_loop"])
    broken["body"]["b"][1]["i"][-1][-1] = 0
    control(lambda:hoisted(old["hash_insts_loop"],broken),"changed hoisted bound")
    control(lambda:scanner(old["json_parse_str_loop"],old["json_parse_str_loop"]),"wrapped distance")
    index_measures(new)
    for name,pc,j,op,val in [("vm_map_bsearch_loop",5,1,1,"shr"),
                             ("pairs_insert_at_loop",6,1,1,"gt"),("r_sleb_step",0,0,3,-1)]:
        broken = deepcopy(new[name])
        broken["body"]["b"][pc]["i"][j][op] = val
        control(lambda: index_measures({**new,name:broken}),"wrong index measure "+name)
    compression(old,new)
    canonical(old,new)
    require(fuel(old,new)==86, "changed recursive edges")
    def fault(name, field, test):
        original = new[name]
        new[name] = deepcopy(original)
        try:
            field(new[name])
            control(lambda: test(old,new),name)
        finally:
            new[name] = original
    fault("sha256_compress",lambda f:f["body"]["b"][3]["t"][1].__setitem__(2,"%50"),compression)
    fault("sha256_compress",lambda f:f["body"]["b"][3]["i"][1].__setitem__(4,10),compression)
    fault("canonicalize_region",lambda f:f["body"]["b"][0]["t"][2].reverse(),canonical)
    fault("canonicalize_region",lambda f:f["body"]["b"][6]["t"][1].__setitem__(1,"%9"),canonical)
    fault("vm_unwind",lambda f:f.update(dec=old["vm_unwind"]["dec"]),fuel)
    fault("vm_eval_inst_one",lambda f:f["body"]["b"][2]["t"].reverse(),fuel)
    control(lambda: tail_profile("0"*64), "unknown profile")


def kernel(root):
    proof = root/"Node.lean"
    names = ["VMNode."+n for n in CLAIMS]
    source = THEORY.read_text()
    proof.write_text(source + "".join("#print axioms "+n+"\n" for n in names))
    def run(path):
        return subprocess.run(["lean","+"+VERSION,"-j1","-R",root,path], cwd=root,
                              env=dict(os.environ,LEAN_PATH=str(root)),timeout=180,
                              text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    pin = digest(proof)
    result = run(proof)
    require(result.returncode==0 and "sorry" not in result.stdout and pin==digest(proof),result.stdout[:1400])
    proofs = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                        result.stdout,re.M)
    require([n for n,_ in proofs]==names and
            all(set(xs.split(", ")) <= {"","propext","Quot.sound","Classical.choice"} for _,xs in proofs),
            result.stdout[:1400])
    # Accepting a same-tier edge at low fuel invalidates strict descent.
    bad = root/"Broken.lean"
    bad.write_text(source.replace("0 ≤ u ∧ u < t", "0 ≤ u ∧ u ≤ t"))
    broken = run(bad)
    require(broken.returncode!=0 and "unsolved goals" in broken.stdout, "weakened descent accepted")
    return dict(version=VERSION, axioms=dict(proofs), source=digest(THEORY))


def loaded(cli, image, pid):
    payloads = [bytes(i%251 for i in range(n)) for n in (0,1,55,56,63,64,65,119,120,127,128,129,1024)]
    requests = [dict(id=0,method="load",params=dict(path=str(image)))]
    for b in payloads:
        requests.append(dict(id=len(requests),method="call_export",
                             params=dict(alias="sha256_digest",args=[dict(bytes=b.hex())])))
    requests.append(dict(id=len(requests),method="call_export",params=dict(
        alias="json_parse_str_loop",args=[dict(bytes="61"),dict(i64=0),dict(i64=HIGH)])))
    requests.append(dict(id=len(requests),method="call_export",params=dict(alias="walk_ended",args=[])))
    stream = "".join(json.dumps(q)+"\n" for q in requests)
    run = subprocess.run([cli,"serve"],input=stream,capture_output=True,text=True,check=True,timeout=120)
    rows = [json.loads(s) for s in run.stdout.splitlines()]
    require([r["id"] for r in rows]==list(range(len(requests))) and rows[0]["ok"]
            and rows[0]["result"]["program_id"]==pid and rows[0]["result"]["total_proven"] is False, "load")
    for b,r in zip(payloads,rows[1:]):
        require(r["ok"] and r["result"]["value"]=={"bytes":hashlib.sha256(b).hexdigest()}, len(b))
    scan = rows[-2]
    if digest(image)==VM_232["original"]:
        require(not scan["ok"] and scan["error"]["diagnostics"][0]["code"]=="E_DEC_NOT_DECREASING",
                "counterexample no longer reproduces")
    else:
        require(scan["ok"] and same(scan["result"]["value"],
                dict(tag=0,val="E_JSON: unescaped control character in string")), "scanner error lost")
    require(not rows[-1]["ok"] and rows[-1]["error"]["diagnostics"][0]["code"]=="E_DIV_ZERO",
            "exhaustion trap was masked")


def test(cli, guest, root):
    paths = [cli, guest, SOURCE, THEORY, CASES, Path(__file__), Path(__file__).with_name("guarantee_loaded.py")]
    pins = list(map(digest, paths))
    require(pins[1:3]==[COMPILER,VM_NODE["source"]], "wrong guest or source")
    require(digest(CASES)=="78f8cc6ccfbaa807c2971f4067d1928ac335b6d157fd5e3b4c1898c5f125c157", "changed controls")
    def command(*args, fail=False):
        r = subprocess.run([cli,*args,"--json","--full"],capture_output=True,cwd=root,
                           timeout=150,env=dict(os.environ,BAIFAI_COMPILER=str(guest)))
        require(r.returncode==int(fail), (args,r.stdout[:380],r.stderr[:200]))
        row = json.loads(r.stdout)
        require(not row.get("omitted"), "incomplete output")
        return row
    def build(source, image, pin):
        info = command("self-build",source,image,"--compiler",guest,"--cross-check")
        require(info["success"] is info["cross_checked"] is True and info["partial"] is False
                and info["compiler_sha256"]==COMPILER and info["source_sha256"]==digest(source)
                and digest(image)==info["sha256"]==pin, "wrong guest output")
        return info["program_id"]
    source = root/"vm_host.bfc"
    modules = []
    for profile in (VM_232,VM_NODE):
        source.write_bytes(subprocess.check_output(["git","--no-replace-objects","show",REFERENCE+":toolchain/vm_host.bfc"],cwd=ROOT)
                           if profile is VM_232 else SOURCE.read_bytes())
        require(digest(source)==profile["source"], "wrong base or candidate")
        image = root/"vm_host.bf"
        pid = build(source,image,profile["original"])
        modules.append(command("inspect",image,"--source"))
        loaded(cli,image,pid)
        require(digest(image)==profile["original"] and digest(source)==profile["source"], "VM changed")
    check_projection(*modules)
    cases, out = root/"cases.bfc", root/"cases.bf"
    cases.write_bytes(CASES.read_bytes())
    build(cases,out,"5c376dadfd10a47f124dde52eb6039fd3e67625cc695ae8bf513c74af3189221")
    checks = command("run",out,"--no-cache")
    require(checks["success"] and len(checks["tests"])==6 and all(t["status"]=="passed" for t in checks["tests"])
            and {t["name"] for t in checks["tests"]}=={"room","omission","pairs","varints","rename","scanner"},checks)
    for label,code in (("good",None),("registers in another order","E_MODULE_DECODE"),
                       ("a function outside its group","E_NODE_HASH_MISMATCH"),
                       ("an id of another body","E_NODE_HASH_MISMATCH")):
        file = root/"damaged.bf"
        file.write_bytes(base64.b85decode(FORGED[label][0]))
        reply = command("run",file,"--no-cache",fail=bool(code))
        require(reply["success"] is (not code) and
                [e["code"] for e in reply.get("diagnostics",[])]==([code] if code else []), label)
    proof = kernel(root)
    require(list(map(digest,paths))==pins,"inputs changed during replay")
    return dict(kernel=proof,cli=pins[0],compiler=pins[1],source=pins[2],vm=VM_NODE["original"],
                reference=VM_232["original"],recursive_calls=86, loop_headers=len(COUNTERS), cursor_headers=3, moved_bounds=112,vm_refinement="unproven")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(test(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp).resolve()),
                         sort_keys=True))
