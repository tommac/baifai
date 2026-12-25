"""Programs written twice, in Python and in BAIFAI's own compact source: how many tokens each takes, and whether they do the same.

  pairs.py tokens    visible o200k_base tokens of each pair
  pairs.py cost      what missing features cost: the BAIFAI text is rewritten as if each existed, and counted again. Nothing is built
  pairs.py expected  are the values that the BAIFAI tests expect the ones Python returns?
  pairs.py run       compile the BAIFAI programs with the guest compiler and run their tests
  pairs.py probe     inputs that no test covers, in both languages

BAIFAI is the command to use and BAIFAI_COMPILER the guest compiler.
"""
import ast, dataclasses, json, os, re, subprocess, sys, tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAIRS = HERE / "pairs"
BAIFAI = os.environ.get("BAIFAI", str(HERE.parents[1] / "target/release/baifai"))
NAMES = sorted(f.stem for f in PAIRS.glob("*.bfc"))
BROKEN = {"markdown_outline"}  # does not compile


def n(s, enc=[]):
    if not enc:
        import tiktoken
        enc.append(tiktoken.get_encoding("o200k_base"))
    return len(enc[0].encode(s))


def source(k, end): return (PAIRS / (k + end)).read_text()


def bare(s):  # no docstrings, comments, blank lines
    t=ast.parse(s); L=s.split("\n"); drop=set()
    for x in ast.walk(t):
        if isinstance(x,(ast.Module,ast.FunctionDef,ast.ClassDef)) and x.body and isinstance(x.body[0],ast.Expr) and isinstance(getattr(x.body[0],"value",None),ast.Constant) and isinstance(x.body[0].value.value,str):
            drop|=set(range(x.body[0].lineno,x.body[0].end_lineno+1))
    return "\n".join(l for i,l in enumerate(L,1) if i not in drop and l.strip() and not l.strip().startswith("#"))


# Values of BAIFAI literals, to compare them with Python's
T=re.compile(r'\s*("(?:[^"\\]|\\.)*"|[()\[\]{}]|[^\s()\[\]{}"]+)')
def tree(s):
    out=[];st=[out];i=0
    while i<len(s):
        m=T.match(s,i)
        if not m: break
        t=m.group(1); i=m.end()
        if t in "([{": n=[] if t=="(" else [t]; st[-1].append(n); st.append(n)
        elif t in ")]}": st.pop()
        else: st[-1].append(t)
    return out
ADT={"Const":"constant","Var":"variable","Not":"not","And":"and","Or":"or","Implies":"implies","Equiv":"equiv"}
def ev(x,F):
    if isinstance(x,str):
        if x[0]=='"': return json.loads(x)
        if x in("true","false"): return x=="true"
        if x=="null": return None
        return int(x)
    h=x[0]
    if h=="list": return tuple(ev(y,F) for y in x[2:])
    if h=="tup": return tuple(ev(y,F) for y in x[1:])
    if h=="inj": return None if x[1]=="0" else ev(x[3],F)
    if h=="map_new": return {}
    if h=="map_put": d=dict(ev(x[1],F)); d[ev(x[2],F)]=ev(x[3],F); return d
    if h[0]=="@" and len(x)==1: return ev(F[h[1:]],F)
    if h in ADT: return (ADT[h],*[ev(y,F) for y in x[1:]])
    if h=="Outline": return tuple(ev(y,F) for y in x[1:])
    raise ValueError(h)
def py(v):
    if dataclasses.is_dataclass(v): return tuple(py(getattr(v,f.name)) for f in dataclasses.fields(v))
    if isinstance(v,(list,tuple)): return tuple(py(x) for x in v)
    if isinstance(v,set): return tuple(sorted(py(x) for x in v))
    if isinstance(v,dict): return {py(k):py(x) for k,x in v.items()}
    return v
def consts(b):
    F={}
    for l in b.split("\n"):
        m=re.match(r"fn (\w+)\(\)->[^:]*:(.*)$",l)
        if m:
            r=tree(m.group(2)); F[m.group(1)]=r[0]
    return F


def python(k):
    s = source(k, ".py"); g = {"__name__": "m"}; sys.modules["m"] = type(sys)("m")
    exec(compile(s, k, "exec"), g)
    return s, g


# The programs as trees, and rewrites of them
def read(s):
    out=[];st=[out];i=0
    while i<len(s):
        m=T.match(s,i)
        if not m: break
        t=m.group(1); i=m.end()
        if t in "([{": q=[t]; st[-1].append(q); st.append(q)
        elif t in ")]}": st.pop()
        else: st[-1].append(t)
    assert len(st)==1; return out
C={"(":")","[":"]","{":"}"}
def show(x): return x if isinstance(x,str) else x[0]+" ".join(map(show,x[1:]))+C[x[0]]
def head(l):  # name, params, result, measure, body
    m=re.match(r"fn (\w+)\(",l); i=m.end(); d=1
    while d: d+={"(":1,"[":1,"{":1,")":-1,"]":-1,"}":-1}.get(l[i],0); i+=1
    par=l[m.end():i-1]; assert l[i:i+2]=="->"; j=i+2; d=0
    while d or (l[j]!=":" and l[j:j+3]!=" ~ "): d+={"(":1,"[":1,"{":1,")":-1,"]":-1,"}":-1}.get(l[j],0); j+=1
    ret=l[i+2:j]; mea=""
    if l[j:j+3]==" ~ ":
        k=j+3; d=0
        while d or l[k]!=":": d+={"(":1,")":-1}.get(l[k],0); k+=1
        mea=l[j+3:k]; j=k
    return [m.group(1),read(par),ret,mea,read(l[j+1:])[0]]
def text(p): return "\n".join([p["top"]]+[f"fn {a}({' '.join(map(show,b))})->{c}{' ~ '+d if d else ''}:{show(e)}" for a,b,c,d,e in p["fns"]])
def walk(x,f):
    if isinstance(x,list): x=[x[0]]+[walk(y,f) for y in x[1:]]
    return f(x)
def calls(x,c):
    if isinstance(x,str): c[x]+=x[0]=="@"
    else: [calls(y,c) for y in x[1:]]
def load_text(s):
    L=[l for l in re.sub(r"\n (?=\()"," ",s).split("\n") if l.strip() and not l.startswith((";","test "))]
    return {"top":"\n".join(l for l in L if not l.startswith("fn ")),"fns":[head(l) for l in L if l.startswith("fn ")]}
LIB=set("""at slice text_of one_char concat push_string bytes_less string_less min_string smallest different sort_unique_loop sorted_unique double pow2
insert_pos insert_pos_loop append_from best_move_index best_move_step remove_pos remove_pos_step set_list zero zero_row remove_entry append_entry decimal_width space_byte render_number
positive_mod set_or total sum_step iabs append_byte pop_positions position_at drop_first_positions reverse_loop byte_at_or min insert_row insert_row_loop append_rows
remove_at remove_queue_step queue_index_step best_queue_index remove_stop_path append_stop_path remove_string append_string insert_pair insert_pair_loop append_pairs
direct_insert_loop append_rides push_ride same_row fill_char_step wall_byte upper sort_moves_loop""".split())
def library(p):
    p["fns"]=[f for f in p["fns"] if f[0] not in LIB]
def inline(p):
    while True:
        c=Counter(); [calls(f[4],c) for f in p["fns"]]; D={f[0]:f for f in p["fns"]}; hit=[]
        def go(x):
            if isinstance(x,list) and len(x)>2 and x[1] in("fold","map","filter"):
                k=4 if x[1]=="fold" else 3
                if len(x)>k and isinstance(x[k],str) and x[k][0]=="@" and c[x[k]]==1 and x[k][1:] in D and not hit:
                    f=D[x[k][1:]]; own=2 if x[1]=="fold" else 1; env=x[k+1:]; hit.append(f)
                    def sub(y):
                        if isinstance(y,str) and re.fullmatch(r"\$\d+",y):
                            i=int(y[1:]); return "%"+y[1:] if i<own else env[i-own]
                        return y
                    return x[:k]+[walk(f[4],sub)]
            return x
        for f in p["fns"]:
            f[4]=walk(f[4],go)
            if hit: break
        if not hit: return
        p["fns"].remove(hit[0])
def cat(p):
    def go(x):
        if isinstance(x,list) and len(x)>1 and x[1]=="str_concat":
            o=[]
            for y in x[2:]: o+= y[2:] if isinstance(y,list) and len(y)>1 and y[1]=="cat" else [y[2] if isinstance(y,list) and len(y)>1 and y[1]=="i64_to_str" else y]
            return ["(","cat"]+o
        return x
    for f in p["fns"]: f[4]=walk(f[4],go)
def measure(p):
    for f in p["fns"]: f[3]=""
def zero(x): return x in('0','""',"false") or isinstance(x,list) and len(x)>1 and (x[1]=="tup" and all(map(zero,x[2:])) or x[1]=="list" and len(x)==3)
def default(p):
    def go(x): return ["(","get"]+x[2:4] if isinstance(x,list) and len(x)==5 and x[1]=="get_or" and zero(x[4]) else x
    for f in p["fns"]: f[4]=walk(f[4],go)
def ops(p):
    R={"sadd":"+","ssub":"-","smul":"*","sdiv_or":"/","smod_or":"%","list_push":"push","list_len":"len","str_len":"len","bytes_len":"len","map_put":"put"}
    def go(x):
        if isinstance(x,list) and len(x)>1 and isinstance(x[1],str) and x[1] in R:
            y=x[2:4] if x[1].endswith("_or") else x[2:]; h=R[x[1]]
            if h in"+*" and y and isinstance(y[0],list) and y[0][1]==h: y=y[0][2:]+y[1:]
            return ["(",h]+y
        return x
    for f in p["fns"]: f[4]=walk(f[4],go)
def results(p):
    for f in p["fns"]: f[2]=""
def nosigil(p):
    def go(x):
        if isinstance(x,str) and x[0] in"$%" and len(x)>1: return "abcdefghij"[int(x[1:])] if x[0]=="$" else "uvwxyz"[int(x[1:])]
        return x
    for f in p["fns"]: f[4]=walk(f[4],go); f[1]=[y if isinstance(y,str) else y for y in f[1]]
    for f in p["fns"]: f[1]=["abcdefghij"[i]+" "+show(y) for i,y in enumerate(f[1])]
def noat(p):
    for f in p["fns"]: f[4]=walk(f[4],lambda x:x[1:] if isinstance(x,str) and x[0]=="@" else x)
def flatlet(p):
    def go(x):
        if isinstance(x,list) and len(x)==4 and x[1]=="let": return ["(","let"]+[z for y in x[2][1:] for z in y[1:]]+[x[3]]
        return x
    for f in p["fns"]: f[4]=walk(f[4],go)
def cond(p):
    def go(x):
        if isinstance(x,list) and len(x)==5 and x[1]=="if" and isinstance(x[4],list) and x[4][1]=="if": return x[:4]+x[4][2:]
        return x
    for f in p["fns"]: f[4]=walk(f[4],go)
def logic(p):
    def go(x):
        if isinstance(x,list) and len(x)>2 and x[1] in("&","|"):
            o=[]
            for y in x[2:]: o+=y[2:] if isinstance(y,list) and len(y)>1 and y[1]==x[1] else [y]
            return x[:2]+o
        return x
    for f in p["fns"]: f[4]=walk(f[4],go)

STEPS = (("library functions", library), ("inline steps", inline), ("cat with any number", cat), ("no written measure", measure),
         ("get with a zero default", default), ("short operator names", ops), ("no written result type", results),
         ("names instead of $0", nosigil), ("calls without @", noat), ("flat let", flatlet), ("if with more branches", cond),
         ("& and | with any number", logic))


def load(k): return load_text(source(k, ".bfc"))


def cmd_tokens():
    rows = []
    for k in NAMES:
        p, b = source(k, ".py"), source(k, ".bfc"); L = [l for l in b.split("\n") if l.strip()]
        rows.append((k, n(p), n(bare(p)), n(b), n("\n".join(l for l in L if not l.startswith((";", "test "))))))
    print(f"{'':22}{'Python':>8}{'code':>8}{'BAIFAI':>8}{'code':>8}")
    for r in rows + [("the ones that compile", *(sum(r[i] for r in rows if r[0] not in BROKEN) for i in range(1, 5)))]:
        print(f"{r[0]:22}{r[1]:8}{r[2]:8}{r[3]:8}{r[4]:8}{r[4] / r[2] * 100 - 100:+7.0f}%")


def cmd_cost():
    K = [k for k in NAMES if k not in BROKEN]; ps = [load(k) for k in K]
    py = [n(bare(source(k, ".py"))) for k in K]; total = lambda ps: sum(n(text(p)) for p in ps)
    raw = now = total(ps); print(f"{len(K)} programs: Python {sum(py)}, BAIFAI {raw} ({raw / sum(py) * 100 - 100:+.0f}%)")
    for name, f in STEPS:
        qs = [load(k) for k in K]; [f(q) for q in qs]; alone = raw - total(qs); [f(p) for p in ps]; t = total(ps)
        print(f"{name:26} alone -{alone:5} ({alone / raw * 100:4.1f}%)   after the ones above -{now - t:5} -> {t:6} ({t / sum(py) * 100 - 100:+.0f}% to Python)"); now = t


def cmd_expected():
    for k in NAMES:
        b = source(k, ".bfc"); s, g = python(k); F = consts(b); C = re.findall(r"^# >>> (.*)$", s, re.M); bad = []
        for i, c in enumerate(C, 1):
            a = tree(re.search(rf"^test example_{i}:(.*)$", b, re.M).group(1))[0][1]
            want = ev(a[2], F) if a[0] == "==" else True; got = py(eval(c, g))
            if k == "deterministic_maze" and isinstance(got, dict): got = tuple(got.values())
            if got != want: bad.append(c)
        print(f"{k}: {len(C) - len(bad)} of {len(C)} equal", *bad, sep="\n    ")


def baifai(*a): return subprocess.run([BAIFAI, *map(str, a)], capture_output=True, text=True, timeout=90)


def cmd_run():
    def one(k):
        with tempfile.TemporaryDirectory() as t:
            a = baifai("assemble", PAIRS / (k + ".bfc"), t + "/x.bf")
            if a.returncode: return f"{k}: {(a.stdout + a.stderr).strip()[:200]}"
            r = baifai("run", t + "/x.bf", "--max-steps", 50_000_000, "--max-depth", 20_000)
            return f"{k}: {(r.stdout + r.stderr).strip().splitlines()[-1]}"
    with ThreadPoolExecutor(5) as x: print("\n".join(x.map(one, NAMES)))


# (Python call, BAIFAI call, value to test the BAIFAI call against)
Q={"boolean_logic":[('render(simplify(parse("!!A")))','(@render (@simplify (@parse "!!A")))','"A"'),('render(simplify(parse("!A -> 0")))','(@render (@simplify (@parse "!A -> 0")))','"A"'),('parse("A $ B")','(@render (@parse "A $ B"))','""'),('parse("(A")','(@render (@parse "(A"))','""'),('parse("A B")','(@render (@parse "A B"))','""'),('evaluate(parse("A"),{})','(@evaluate (@parse "A") (map_new S B))','false')],
"music_theory":[('parse_note("Eb5")','(@parse_note "Eb5")','75'),('transpose("Bb3",2)','(@transpose_note "Bb3" 2)','"C4"'),('note_name(200)','(@note_name 200)','""'),('triad_quality("C4","minor",2)','(@triad_quality "C4" "minor" 2)','"diminished"'),('scale("C4","blues")','(list_len (@scale "C4" "blues" 1))','0'),('rotate_rhythm("x--x",1)','(@rotate_rhythm "x--x" 1)','"--xx"'),('rotate_rhythm("xy",1)','(@rotate_rhythm "xy" 1)','""')],
"warehouse_inventory":[('allocate_order((Item("A","a",5,1,1),),(OrderLine("Z",1),))','(list_len (@allocate_order (list Item (tup "A" "a" 5 1 1)) (list OrderLine (tup "Z" 1))))','0'),('allocate_order((Item("A","a",5,1,1),),(OrderLine("A",0),))','(list_len (@allocate_order (list Item (tup "A" "a" 5 1 1)) (list OrderLine (tup "A" 0))))','0'),('stock_valuation((Item("A","a",5,1,1),),{})','(.1 (@stock_valuation (list Item (tup "A" "a" 5 1 1)) (map_new S I)))','-1'),('receive_stock((Item("A","a",5,1,1),),{"A":-3})','(.2 (get_or (@receive_stock (list Item (tup "A" "a" 5 1 1)) (map_put (map_new S I) "A" -3)) 0 (tup "" "" 0 0 0)))','-1')],
"round_robin":[('schedule(("A","A"))','(list_len (@schedule (list S "A" "A")))','0'),('league_table(("A","B"),{(5,5):(1,0)})','(list_len (@league_table (list S "A" "B") (map_put (map_new ResultKey Score) (tup 5 5) (tup 1 0))))','0'),('league_table(("A","B"),{(0,0):(-1,0)})','(list_len (@league_table (list S "A" "B") (map_put (map_new ResultKey Score) (tup 0 0) (tup -1 0))))','0')],
"knight_tour":[('parse_square("4d")','(.0 (@parse_square "4d"))','-1'),('parse_square("D4")','(@parse_square "D4")','(tup 3 3)'),('knight_distance(3,(0,0),(1,1))','(@knight_distance 3 (tup 0 0) (tup 1 1))','-1'),('find_tour(1,(0,0))','(@find_tour 1 (tup 0 0) 1000)','(list Pos (tup 0 0))'),('find_tour(3,(0,0))','(@find_tour 3 (tup 0 0) 100000)','(list Pos)'),('render_board(((1,2),(3,4)))','(@render_board (list [I] (list I 1 2) (list I 3 4)))','"1 2\\n3 4"')],
"life_grid":[('normalize(GLIDER)','(@normalize (@glider))','(list S ".#." "..#" "###")'),('place(BLOCK,("##",),0,5)','(@place (@block) (list S "##") 0 5)','(list S ".....#" ".##..." ".##..." "......")'),('place(BLOCK,("##",),-1,0)','(@place (@block) (list S "##") -1 0)','(list S "......" ".##..." ".##..." "......")'),('step(("#x",))','(list_len (@step (list S "#x")))','0'),('normalize(("..",))','(@normalize (list S ".."))','(list S ".")'),('detect_period(GLIDER,3)','(@detect_period (@glider) 3)','-1')],
"classical_ciphers":[('caesar("Zażółć",1)','(@caesar "Zażółć" 1)','"ABŻÓŁĆ"'),('vigenere_encrypt("AB  c!","b")','(@vigenere_encrypt "AB  c!" "b")','"BC D"'),('vigenere_encrypt("a","1")','(@vigenere_encrypt "a" "1")','""'),('rail_fence_encrypt("AB",1)','(@rail_fence_encrypt "AB" 1)','""'),('caesar("ABC",-29)','(@caesar "ABC" -29)','"XYZ"')],
"deterministic_maze":[('make_maze(5,5)','(@make_maze 5 5)','(list S "#####" "    #" "### #" "#    " "#####")'),('make_maze(4,5)','(list_len (@make_maze 4 5))','0'),('crop_maze(make_maze(9,7),3,0,2,4)','(list_len (@crop_maze (@make_maze 9 7) 3 0 2 4))','0')],
"transit_router":[('shortest_journey(NETWORK,"Airport","Harbor")','(@describe_journey (@shortest_journey (@network) "Airport" "Harbor"))','"No journey available"'),('stops(NETWORK)','(@stops (@network))','(list S "Airport" "Central" "Harbor" "Market" "Museum" "Old Town" "University")'),('shortest_journey((Ride("","a","b",1),),"a","b")','(@describe_journey (@shortest_journey (list Ride (tup "" "a" "b" 1)) "a" "b"))','"No journey available"'),('line_changes(None)','(@line_changes (inj 0 MaybeJourney null))','-1')]}


def cmd_probe():
    def one(k):
        b = source(k, ".bfc"); F = consts(b); rows = []; src = "\n".join(l for l in b.split("\n") if not l.startswith("test "))
        for i, (p, q, e) in enumerate(Q[k]):
            try: r = py(eval(p, G[k]))
            except Exception as x: r = type(x).__name__
            rows.append((p, r, e)); src += f"\ntest p{i}:(assert (== {q} {e}))"
        with tempfile.TemporaryDirectory() as t:
            Path(t, "x.bfc").write_text(src + "\n"); a = baifai("assemble", t + "/x.bfc", t + "/x.bf")
            if a.returncode: return f"{k}: {(a.stdout + a.stderr)[:200]}"
            r = baifai("run", t + "/x.bf", "--max-steps", 50_000_000, "--max-depth", 20_000, "--json"); out = r.stdout
        W = {}
        def look(x):
            if isinstance(x, dict):
                c = x.get("coord") or {}; o = (x.get("witness") or {}).get("operands")
                m = re.match(r"p(\d+)$", str(x.get("test") or x.get("name") or x.get("alias") or c.get("node") or x.get("node") or ""))
                if m and o: W.setdefault(int(m.group(1)), repr(o[0]["value"]))
                [look(y) for y in x.values()]
            elif isinstance(x, list): [look(y) for y in x]
        look(json.loads(out))
        def got(i, e): return (W[i] if i in W else repr(ev(tree(e)[0], F)))[:60]
        return k + "".join(f"\n  {p}: Python {str(v)[:60]!r}, BAIFAI {got(i, e)}" for i, (p, v, e) in enumerate(rows))
    G = {k: python(k)[1] for k in Q}
    with ThreadPoolExecutor(5) as x: print("\n".join(x.map(one, Q)))


if __name__ == "__main__":
    f = globals().get("cmd_" + (sys.argv[1] if len(sys.argv) == 2 else ""))
    f() if f else sys.exit(__doc__)
