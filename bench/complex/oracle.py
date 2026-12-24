"""Reference answers and hidden cases. The models never see this file."""
import random

def bank(cmds):
    acc, stack, errs = {}, [], 0
    for c in cmds:
        p = c.split(" ")
        op = p[0]
        ok = True
        if op == "open":
            if p[1] in acc: ok = False
            else: acc[p[1]] = 0
        elif op == "dep":
            if p[1] in acc: acc[p[1]] += int(p[2])
            else: ok = False
        elif op == "wd":
            if p[1] in acc and acc[p[1]] >= int(p[2]): acc[p[1]] -= int(p[2])
            else: ok = False
        elif op == "mv":
            a, b, n = p[1], p[2], int(p[3])
            if a in acc and b in acc and a != b and acc[a] >= n:
                acc[a] -= n; acc[b] += n
            else: ok = False
        elif op == "begin": stack.append(dict(acc))
        elif op == "commit":
            if stack: stack.pop()
            else: ok = False
        elif op == "abort":
            if stack: acc = stack.pop()
            else: ok = False
        else: ok = False
        if not ok: errs += 1
    return ([f"{k}={acc[k]}" for k in sorted(acc)], errs)

def calc(src, env):
    class E(Exception): pass
    toks, i = [], 0
    while i < len(src):
        c = src[i]
        if c == " ": i += 1
        elif c.isdigit():
            j = i
            while j < len(src) and src[j].isdigit(): j += 1
            toks.append(src[i:j]); i = j
        elif c.isalpha():
            j = i
            while j < len(src) and src[j].isalpha(): j += 1
            toks.append(src[i:j]); i = j
        elif c in "+-*/^()": toks.append(c); i += 1
        else: return "error"
    pos = 0
    def peek(): return toks[pos] if pos < len(toks) else ""
    def take():
        nonlocal pos
        pos += 1; return toks[pos - 1]
    def expr():
        v = term()
        while peek() in ("+", "-"):
            if take() == "+": v += term()
            else: v -= term()
        return v
    def term():
        v = unary()
        while peek() in ("*", "/"):
            if take() == "*": v *= unary()
            else:
                d = unary()
                if d == 0: raise E
                v //= d
        return v
    def unary():
        if peek() == "-": take(); return -unary()
        return power()
    def power():
        b = atom()
        if peek() == "^":
            take(); e = unary()
            if e < 0: raise E
            return b ** e
        return b
    def atom():
        t = peek()
        if t == "(":
            take(); v = expr()
            if peek() != ")": raise E
            take(); return v
        if t[:1].isdigit(): take(); return int(t)
        if t[:1].isalpha():
            take()
            if t not in env: raise E
            return env[t]
        raise E
    try:
        v = expr()
        return str(v) if pos == len(toks) else "error"
    except E: return "error"

def sched(jobs, quantum):
    # jobs: (name, arrival, burst, priority) lower number runs first, round robin within a level
    t, queue, out, seen = 0, [], [], set()
    left = {j[0]: j[2] for j in jobs}
    order = sorted(jobs, key=lambda j: j[1])
    k, trace = 0, []
    while k < len(order) or queue:
        while k < len(order) and order[k][1] <= t: queue.append(order[k]); k += 1
        if not queue:
            t = order[k][1]; continue
        best = min(q[3] for q in queue)
        ix = next(i for i, q in enumerate(queue) if q[3] == best)
        j = queue.pop(ix)
        run = min(quantum, left[j[0]])
        if trace and trace[-1][0] == j[0]: trace[-1] = (j[0], trace[-1][1] + run)
        else: trace.append((j[0], run))
        t += run; left[j[0]] -= run
        while k < len(order) and order[k][1] <= t: queue.append(order[k]); k += 1
        if left[j[0]]: queue.append(j)
        else: out.append((j[0], t, t - j[1] - j[2]))
    return ([f"{n}:{d}" for n, d in trace], out)

def fifo(events):
    lots, back, out = {}, {}, []
    for kind, sku, qty, price in events:
        if kind == "in":
            lots.setdefault(sku, []).append([qty, price])
            while back.get(sku) and lots[sku]:
                b = back[sku][0]; l = lots[sku][0]
                n = min(b[1], l[0]); b[1] -= n; l[0] -= n
                out.append(f"fill {sku} {n} @{l[1]} profit {n*(b[0]-l[1])}")
                if not l[0]: lots[sku].pop(0)
                if not b[1]: back[sku].pop(0)
        elif kind == "out":
            cost, need = 0, qty
            while need and lots.get(sku):
                l = lots[sku][0]; n = min(need, l[0])
                cost += n * l[1]; l[0] -= n; need -= n
                if not l[0]: lots[sku].pop(0)
            sold = qty - need
            if sold: out.append(f"sold {sku} {sold} profit {sold*price-cost}")
            if need:
                back.setdefault(sku, []).append([price, need])
                out.append(f"wait {sku} {need}")
    stock = [(s, sum(q for q, _ in ls), sum(q * p for q, p in ls)) for s, ls in sorted(lots.items()) if ls]
    return (out, stock)

def route(edges, src, dst, tank):
    # edges: (a, b, dist) undirected; stations (names ending in "*") refill the tank
    g = {}
    for a, b, d in edges:
        g.setdefault(a, []).append((b, d)); g.setdefault(b, []).append((a, d))
    import heapq
    h, done = [(0, [src], tank)], set()
    while h:
        d, path, fuel = heapq.heappop(h)
        u = path[-1]
        if u == dst: return (d, path)
        if (u, fuel) in done: continue
        done.add((u, fuel))
        for v, w in g.get(u, []):
            if w <= fuel: heapq.heappush(h, (d + w, path + [v], tank if v.endswith("*") else fuel - w))
    return (-1, [])

def markup(lines):
    def inline(s):
        s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        out, i = "", 0
        while i < len(s):
            hit = False
            for m, t in (("**", "b"), ("*", "i"), ("`", "code")):
                if s.startswith(m, i):
                    j = s.find(m, i + len(m))
                    if j > i + len(m):
                        inner = s[i + len(m):j]
                        out += f"<{t}>{inner if t == 'code' else inline2(inner)}</{t}>"
                        i = j + len(m); hit = True
                    break
            if not hit: out += s[i]; i += 1
        return out
    def inline2(s):
        return s
    out, para, lst = [], [], []
    def flush():
        if para: out.append("<p>" + inline(" ".join(para)) + "</p>"); para.clear()
        if lst: out.append("<ul>" + "".join(f"<li>{inline(x)}</li>" for x in lst) + "</ul>"); lst.clear()
    for l in lines:
        if not l: flush(); continue
        n = len(l) - len(l.lstrip("#"))
        if 1 <= n <= 6 and l[n:n+1] == " ":
            flush(); out.append(f"<h{n}>{inline(l[n+1:])}</h{n}>")
        elif l.startswith("- "):
            if para: flush()
            lst.append(l[2:])
        else:
            if lst: flush()
            para.append(l)
    flush()
    return out

def vm(code, limit):
    labels = {}
    prog = []
    for line in code:
        if line.endswith(":"): labels[line[:-1]] = len(prog)
        else: prog.append(line.split(" "))
    st, calls, mem, out, pc, steps = [], [], {}, [], 0, 0
    need = {"add":2,"sub":2,"mul":2,"lt":2,"eq":2,"dup":1,"drop":1,"swap":2,"jz":1,"store":1,"print":1}
    while pc < len(prog):
        if steps == limit: return (out, f"limit at {pc}")
        steps += 1
        ins = prog[pc]; op = ins[0]; pc += 1
        if len(st) < need.get(op, 0): return (out, f"underflow at {pc-1}")
        if op == "push": st.append(int(ins[1]))
        elif op in ("add","sub","mul","lt","eq"):
            b, a = st.pop(), st.pop()
            st.append({"add":a+b,"sub":a-b,"mul":a*b,"lt":int(a<b),"eq":int(a==b)}[op])
        elif op == "dup": st.append(st[-1])
        elif op == "drop": st.pop()
        elif op == "swap": st[-1], st[-2] = st[-2], st[-1]
        elif op == "load": st.append(mem.get(ins[1], 0))
        elif op == "store": mem[ins[1]] = st.pop()
        elif op == "print": out.append(st.pop())
        elif op == "halt": return (out, "ok")
        elif op in ("jmp","jz","call"):
            go = op != "jz" or st.pop() == 0
            if go:
                if ins[1] not in labels: return (out, f"no label {ins[1]}")
                if op == "call": calls.append(pc)
                pc = labels[ins[1]]
        elif op == "ret":
            if not calls: return (out, f"underflow at {pc-1}")
            pc = calls.pop()
        else: return (out, f"bad op {op}")
    return (out, "ok")

def cache(cap, ops):
    # ops: (time, "get"/"put", key, value, ttl)
    d, out, hits = {}, [], 0   # key -> [value, expiry, uses, last]
    for n, (t, op, k, v, ttl) in enumerate(ops):
        for x in [x for x in d if d[x][1] <= t]: del d[x]
        if op == "get":
            if k in d:
                d[k][2] += 1; d[k][3] = n; hits += 1; out.append(d[k][0])
            else: out.append(-1)
        else:
            if k in d: d[k] = [v, t + ttl, d[k][2] + 1, n]
            else:
                if len(d) == cap:
                    e = min(d, key=lambda x: (d[x][2], d[x][3])); del d[e]
                d[k] = [v, t + ttl, 1, n]
    return (out, hits, sorted(d))

def diff(a, b):
    n, m = len(a), len(b)
    L = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            L[i][j] = L[i+1][j+1] + 1 if a[i] == b[j] else max(L[i+1][j], L[i][j+1])
    i = j = 0; out = []; same = 0
    def fl():
        nonlocal same
        if same: out.append(f"={same}"); same = 0
    while i < n or j < m:
        if i < n and j < m and a[i] == b[j]: same += 1; i += 1; j += 1
        elif i < n and (j == m or L[i+1][j] >= L[i][j+1]): fl(); out.append("-" + a[i]); i += 1
        else: fl(); out.append("+" + b[j]); j += 1
    fl()
    return out

def rx(pat, s):
    # full match; literals, ".", [abc] [^a-z], groups (a|b), postfix * + ?
    pos = 0
    def alt():
        nonlocal pos
        xs = [seq()]
        while pos < len(pat) and pat[pos] == "|": pos += 1; xs.append(seq())
        return ("alt", xs)
    def seq():
        nonlocal pos
        xs = []
        while pos < len(pat) and pat[pos] not in "|)":
            c = pat[pos]; pos += 1
            if c == "(": a = alt(); pos += 1
            elif c == "[":
                neg = pat[pos] == "^"; pos += neg; rs = []
                while pat[pos] != "]":
                    if pat[pos+1] == "-" : rs.append((pat[pos], pat[pos+2])); pos += 3
                    else: rs.append((pat[pos], pat[pos])); pos += 1
                pos += 1; a = ("set", neg, rs)
            elif c == ".": a = ("set", True, [])
            else: a = ("set", False, [(c, c)])
            if pos < len(pat) and pat[pos] in "*+?": a = ("rep", pat[pos], a); pos += 1
            xs.append(a)
        return ("seq", xs)
    tree = alt()
    def ends(n, i):
        k = n[0]
        if k == "set":
            return {i + 1} if i < len(s) and any(l <= s[i] <= h for l, h in n[2]) != n[1] else set()
        if k == "alt": return set().union(*(ends(x, i) for x in n[1]))
        if k == "seq":
            cur = {i}
            for x in n[1]: cur = set().union(*(ends(x, e) for e in cur)) if cur else cur
            return cur
        r = set() if n[1] == "+" else {i}
        new = ends(n[2], i)
        if n[1] == "?": return r | new
        while new - r:
            r |= new
            new = set().union(*(ends(n[2], e) for e in new))
        return r
    return len(s) in ends(tree, 0)

def table(csv, by, col):
    rows = []
    for line in csv:
        f, cur, q, i = [], "", False, 0
        while i < len(line):
            c = line[i]
            if q:
                if c == '"' and line[i+1:i+2] == '"': cur += '"'; i += 1
                elif c == '"': q = False
                else: cur += c
            elif c == '"': q = True
            elif c == ",": f.append(cur); cur = ""
            else: cur += c
            i += 1
        rows.append(f + [cur])
    hd = rows[0]
    if by not in hd or col not in hd: return ["missing column"]
    a, b = hd.index(by), hd.index(col)
    g = {}
    for r in rows[1:]:
        c, t = g.get(r[a], (0, 0)); g[r[a]] = (c + 1, t + int(r[b]))
    body = [[by, "count", "total"]] + [[k, str(c), str(t)] for k, (c, t) in sorted(g.items(), key=lambda x: (-x[1][1], x[0]))]
    w = [max(len(r[i]) for r in body) for i in range(3)]
    return [r[0].ljust(w[0]) + " " + r[1].rjust(w[1]) + " " + r[2].rjust(w[2]) for r in body]


def cases(name, seed=20261223):
    r = random.Random(f"{seed}/{name}")
    out = []
    if name == "bank":
        out.append((["open a","open b","dep a 50","mv a b 20","begin","wd a 10","begin","dep b 5","abort","commit","wd a 100","close a","commit","open a"],))
        for _ in range(7):
            c = ["open a", "open b"]
            for _ in range(25):
                k = r.choice(["dep","dep","wd","mv","begin","commit","abort","open","zap"])
                x = r.choice("abc")
                c.append({"dep":f"dep {x} {r.randint(1,90)}","wd":f"wd {x} {r.randint(1,60)}","mv":f"mv {x} {r.choice('abc')} {r.randint(1,60)}","open":f"open {x}"}.get(k, k))
            out.append((c,))
    elif name == "calc":
        env = {"x": 7, "yy": -3, "z": 0}
        for s in ["1+2*3","2^3^2","-2^2","(x+yy)*4","10-4-3","7/2","-7/2","x/z","2^-1","(1+2","1 2","q+1","","3*-2","--4","x yy","2*(3+(4-x))^2","1$2","((8))/3-yy","2^(1+2)*x", ")", "0^0"]:
            out.append((s, env))
    elif name == "sched":
        out.append(([("a",0,5,1),("b",1,3,1),("c",2,2,0)],2))
        for _ in range(7):
            out.append(([("j%d" % i, r.randint(0,14), r.randint(1,7), r.randint(0,2)) for i in range(r.randint(1,6))], r.randint(1,4)))
    elif name == "fifo":
        for _ in range(8):
            out.append(([(r.choice(["in","out"]), r.choice(["ax","bo"]), r.randint(1,9), r.randint(1,20)) for _ in range(r.randint(6,16))],))
    elif name == "route":
        out.append(([("a","b",4),("b","c*",3),("a","c*",8),("c*","d",5),("b","d",9)],"a","d",8))
        ns = ["a","b","c*","d","e*","f"]
        for _ in range(8):
            es = {}
            for _ in range(r.randint(5,10)):
                a, b = r.sample(ns, 2); es[(min(a,b),max(a,b))] = r.randint(1,9)
            out.append(([(a,b,w) for (a,b),w in es.items()], "a", "f", r.randint(6,14)))
    elif name == "markup":
        out += [(["# Hi *you*","","one **two** `a<b`","three","- x","- y & z","tail","####### no"],),(["#no","## ","-x","- "],),
                (["**a* b** *c","`` **","a*b*c"],),([],),(["- a","","- b","para","# T","- **q**"],),(["","","***x***","a ** b ** c"],)]
    elif name == "vm":
        out.append((["push 5","store n","loop:","load n","jz end","load n","print","load n","push 1","sub","store n","jmp loop","end:","halt"],100))
        out.append((["call f","call f","halt","f:","load x","push 3","add","dup","store x","print","ret"],50))
        out += [(["push 1","add"],9),(["a:","jmp a"],7),(["push 2","push 3","swap","sub","print","push 4","push 4","eq","print","push 1","push 2","lt","print","boom"],20),
                (["ret"],5),(["jmp nope"],5),(["push 0","jz gone"],5),(["push 1","jz gone","push -6","push 7","mul","print"],9),([],3),(["swap"],3),(["push 1","print"],2),(["push 1","print"],1)]
    elif name == "cache":
        for _ in range(8):
            t, ops = 0, []
            for _ in range(r.randint(8,22)):
                t += r.randint(0,3)
                ops.append((t, r.choice(["get","put","put"]), r.choice("abcd"), r.randint(1,99), r.randint(1,12)))
            out.append((r.randint(1,3), ops))
    elif name == "diff":
        out += [(["a","b","c"],["a","c","d"]),([],["x"]),(["x"],[]),([],[]),(["q"],["q"])]
        for _ in range(5):
            out.append(([r.choice("abcd") for _ in range(r.randint(0,9))],[r.choice("abcd") for _ in range(r.randint(0,9))]))
    elif name == "rx":
        for p, ss in [("a*b",["b","aaab","aab c",""]),("(ab|c)+d?",["abcabd","d","cc","ababa"]),("[a-c0]x[^y]",["bxz","0xy","dxz","axx"]),(".+\\.",["ab\\.","ab\\x","\\."]),
                      ("(a|b*)*c",["aabbac","c","abx"]),("x?(y|)z",["z","xyz","xz","xx"]),("",["","a"]),("((a|b)c)*",["acbc","acb",""])]:
            out += [(p, s) for s in ss]
    elif name == "table":
        out += [(["city,item,qty","Rome,\"a, b\",5","Oslo,c,12","Rome,\"say \"\"hi\"\"\",9","Bern,d,-3"],"city","qty"),
                (["k,v","\"x,1\",4","y,4","\"x,1\",1"],"k","v"),(["a,b"],"a","b"),(["a,b","1,2"],"a","c"),
                (["n,name","10,zed","5,\"\"","7,amy","100,amy"],"name","n")]
    return out

DEV = ["bank", "calc", "sched"]
HELD = ["fifo", "route", "markup", "vm", "cache", "diff", "rx", "table"]
FN = {n: globals()[n] for n in DEV + HELD}

if __name__ == "__main__":
    for n in FN:
        for c in cases(n):
            print(n, FN[n](*__import__("copy").deepcopy(c)))
