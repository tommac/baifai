import re
def sheet(cells):
    P={k:re.findall(r'([+-]*)\s*(\w+)',v) if v[:1]=='=' else [('',v)] for k,v in cells.items()}
    for k,v in cells.items():
        if v[:1]!='=':P[k]=[('-' if v[0]=='-' else '',v.lstrip('+-'))]
    D={k:{t for _,t in p if t in cells and not t.isdigit()} for k,p in P.items()}
    U={k:[] for k in P}
    for k in P:
        for d in D[k]:U[d].append(k)
    n={k:len(D[k]) for k in P}
    q=[k for k in P if not n[k]]
    V={}
    for k in q:
        s=0
        for o,t in P[k]:
            x=int(t) if t.isdigit() else V.get(t)
            if x is None:
                s=None
                break
            s+=x*(-1)**o.count('-')
        V[k]=s
        for u in U[k]:
            n[u]-=1
            if not n[u]:q.append(u)
    return {k:'#CYCLE' if k not in V else '#REF' if V[k] is None else str(V[k]) for k in P}
