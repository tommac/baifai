def booking(rooms,reqs):
    R=sorted(rooms,key=lambda r:(r[1],r[0]))
    A=[]
    X=[]
    for i,p,s,e in reqs:
        F=[(n,[b for b in A if b[0]==n and max(s,b[1])<min(e,b[2])]) for n,c in R if c>=p]
        for n,C in sorted(F,key=lambda f:bool(f[1])):
            if not C or len(C)==1 and C[0][4]<p:
                for b in C:
                    A.remove(b)
                    X.append(b[3])
                A.append((n,s,e,i,p))
                break
        else:
            X.append(i)
    return sorted(b[:4] for b in A),sorted(X)
