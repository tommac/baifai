"""Lower the inspected region preheader and one complete lap, stopping at
the back edge. tail_region checks the block paths and pins both full graphs.
"""
from copy import deepcopy
import hashlib
import json

from guarantee_loaded import require, same
import vm_invocation as old

LOOP = "vm_eval_region_loop"
BLOCK = "vm_eval_one_block"
SUCCESSES = (44, 48, 49, 56, 57, 63, 64)


def previous_pc(fn):
    # The projected Outcome omits this field. Check its producer on *each*
    # success arm before substituting the input PC for projection 2.
    require(same(fn["in"], ["i64",97,62,14,2,15,"str",0,"i64","i64","i64",0,0,28,78,"i64"])
            and same(fn["out"], 205) and fn["eff"] == [], "block signature")
    seen = []
    for pc,b in enumerate(fn["body"]["b"]):
        for i,row in enumerate(b["i"]):
            if same(row[1:4], ["inj",1,205]):
                t = b["i"][i-1]
                require(i > 0 and len(t) == 9 and t[1] == "tup" and t[4] == "$9"
                        and row[4:] == ["%"+str(t[0])], "previous pc")
                seen.append(pc)
    require(tuple(seen) == SUCCESSES, "block success arms")


def render(fs):
    previous_pc(fs[BLOCK])
    fn = fs[LOOP]
    rows = fn["body"]["b"]
    require(same(fn["in"], ["i64",97,62,14,2,15,"str",0,"i64",78,208,"bool"])
            and same(fn["out"], 209) and fn["eff"] == [] and len(rows) == 9, "loop signature")
    # The success parameter expands the entire store type in the inspection.
    raw = json.dumps(rows[3]["p"],sort_keys=True,separators=(",",":")).encode()
    require(hashlib.sha256(raw).hexdigest() ==
            "66c807ee74593b31b6fd3b39328a9cf1b6aa15b03ff5b73486a4a54a83e8b9df", "outcome")
    params = [[], ["i64","i64",0,0,28,97,"i64","i64"], [108], rows[3]["p"], [], [], [], [], []]
    for b,types in zip(rows,params):
        meta = {k:v for k,v in b.items() if k not in ("i","t")}
        want = {"p":types, "loop":True, "dec":"^6"} if b is rows[1] else {"p":types}
        require(same(meta, want), "loop header")
    # Only the head parameters carry the current store and start state.
    # The original store ($1) must never silently alias that loop parameter.
    def scoped(x):
        return all(map(scoped,x)) if type(x) is list else x not in ("$1","$10")
    require(all(scoped([b["i"],b["t"]]) for b in rows[1:]), "captured input")
    require(same([i[0] for b in rows for i in b["i"]], list(range(35))), "loop registers")
    require([len(b["i"]) for b in rows] == [7,9,1,7,3,2,3,1,2], "loop bodies")
    for pc,t in ((0,"jmp"),(5,"jmp"),(2,"ret"),(4,"ret"),(8,"ret")):
        require(rows[pc]["t"][0] == t, "loop exit")
    for pc,term in [(1,["br","$11",[6],[7]]), (6,["br","%31",[8],[7]]),
                    (7,["match","%32",[[2],[3]]]), (3,["br","%17",[4],[5]])]:
        require(same(rows[pc]["t"],term), "loop fork")

    args = ["r.fuel","s","r.c","r.node","r.blocks","r.dom","r.area","r.args","r.result","r.m","a","r.tail"]
    header = ["q.pc","q.previous","q.params","q.slots","q.measures","s","prev","q.start"]

    def emit(b,dst,op,xs):
        def a(i):
            return old.atom(xs[i],b)
        if op == "call":
            arity = {"@vm_rem_ticks":2,"@vm_tail_site":2,"@vm_eval_one_block":16,"@vm_tail_prefix":8}
            require(arity.get(xs[0]) == len(xs)-1, "loop call")
        else:
            arity = {"copy":1,"map_new":2,"proj":2,"inj":3,"gt":2,"ge":2,"wsub":2,"tup":6 if b == 8 else 2}
            require(arity.get(op) == len(xs), "loop operation")
        if op == "copy":
            require(b == 1 and xs == ["^"+str(dst-7)], "header copy")
            return header[dst-7]
        if op == "map_new":
            require(xs == ["i64","i64"], "measures")
            return "(0 : Nat)"
        if op == "proj" and b == 3:
            index,source = xs
            require(source == "^0" and type(index) is int and 0 <= index < 7, "outcome field")
            return ["out.1","out.2.1","r7","out.2.2.1","out.2.2.2.1","out.2.2.2.2","z"][index]
        if op == "call" and xs[0] == "@vm_rem_ticks":
            return f"ticks {{a2 with cfg := {a(1)}}} {a(2)}"
        if op == "call" and xs[0] == "@vm_eval_one_block":
            f,s,c,n,bs,dom,area,argv,res,pc,prev,ps,slots,ms,m,start = (a(i) for i in range(1,len(xs)))
            require(pc == "r7", "current pc")
            return (f"block e p {f} {s} {c} {n} {bs} {dom} ⟨{area},{argv},{res},{ps},{slots},{pc}⟩ "
                    f"{m} ⟨{pc},{prev},{ps},{slots},{ms},{start}⟩")
        if op == "tup" and b == 8:
            return "Snapped.mk "+" ".join(a(i) for i in range(len(xs)))
        if op == "call" and xs[0] == "@vm_tail_prefix":
            msg = f"(p.log {a(2)} {a(3)} {a(4)} {a(6)})"
            return "prefixImpl e p "+msg+" "+" ".join(a(i) for i in range(1,len(xs)))
        if op == "inj" and xs[1] == 210:
            return f"(Sum.{['inl','inr'][xs[0]]} {a(2)} : Done ⊕ Suspension)"
        fields = {"$10":{0:"1",1:"2.1",2:"2.2.1",3:"2.2.2"}, "$2":{1:"cfg"}}
        return old.expression(fields, {"@vm_tail_site":"p.site"}, b,op,xs)

    def walk(pc,indent):
        lines = []
        for dst,op,*xs in rows[pc]["i"]:
            lines.append(f"let r{dst} := "+emit(pc,dst,op,xs))
        t,x,*arms = rows[pc]["t"]
        if t == "jmp":
            target,*vs = x
            require(pc in (0,5) and same(target,1) and not arms, "back edge")
            curr,prev,ps,slots,ms,s,ticks,start = [old.atom(v,pc) for v in vs]
            frame = f"(⟨{curr},{prev},{ps},{slots},{ms},{start}⟩,{s},{ticks})"
            lines.append(("" if pc == 0 else "Sum.inr ")+frame)
        elif t == "ret":
            require(pc in (2,4,8) and not arms, "loop exit")
            lines.append("Sum.inl "+old.atom(x,pc))
        elif t == "match":
            [[err],[ok]] = arms[0]
            lines.append("match "+old.atom(x,pc)+" with")
            lines.append("| .inl p2 =>\n"+walk(err,indent+"  "))
            lines.append("| .inr (out,z) =>\n"+walk(ok,indent+"  "))
        else:
            require(t == "br", "unknown edge")
            [yes],[no] = arms
            lines.append("if "+old.atom(x,pc)+" then\n"+walk(yes,indent+"  "))
            lines.append("else\n"+walk(no,indent+"  "))
        return "\n".join(indent+l for l in lines)

    def bind(indices):
        return "".join(f"  let a{i} := {args[i]}\n" for i in indices)

    return ("def beginImpl (r : Request) (s : Store) (a : Start) : Frame × Store × W :=\n"
            + bind((1,2,10))+walk(0,"  ")+"\n\n"
            "def lapImpl (e : Sem) (p : Ops) (r : Request) (q : Frame) (s : Store) (prev : W) :\n"
            "    BodyReply ⊕ (Frame × Store × W) :=\n"+bind((0,2,3,4,5,6,7,8,9,11))+walk(1,"  ")+"\n")


def controls(fs):
    rejected = []
    def check(name,pc,path,val,reason):
        fn = deepcopy(fs[name])
        item = fn["body"]["b"][pc]
        for key in path[:-1]:
            item = item[key]
        item[path[-1]] = val
        try:
            render({**fs,name:fn})
        except AssertionError as e:
            require(str(e) == reason, e)
            rejected.append((name,pc,reason))
        else:
            raise AssertionError(("accepted change",name,pc,reason))
    for pc in SUCCESSES:
        check(BLOCK,pc,("i",-2,4),"$10","previous pc")
    check(LOOP,1,("dec",),"^7","loop header")
    check(LOOP,3,("t",3,0),4,"loop fork")
    check(LOOP,5,("t",1,0),0,"back edge")
    check(LOOP,5,("t",1,6),"$1","captured input")
    check(LOOP,7,("i",0,12),"%8","current pc")
    check(LOOP,8,("i",1,4),"$1","captured input")
    return rejected
