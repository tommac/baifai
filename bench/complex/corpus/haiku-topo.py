def build(deps):
    g={}
    for s in deps:
        t,_,r=s.partition(':')
        g.setdefault(t.strip(),set()).update(r.split())
    for ds in list(g.values()):
        for d in ds: g.setdefault(d,set())
    done=set();levels=[]
    while True:
        lv=sorted(n for n in g if n not in done and g[n]<=done)
        if not lv: break
        levels.append(lv);done.update(lv)
    return levels,sorted(n for n in g if n not in done)
