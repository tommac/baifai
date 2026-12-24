def poker(hands):
    R='23456789TJQKA'
    def score(h):
        cs=h.split()
        r=sorted((R.index(c[0])+2 for c in cs),reverse=True)
        f=len({c[1] for c in cs})==1
        cnt={}
        for x in r: cnt[x]=cnt.get(x,0)+1
        g=sorted(((v,k) for k,v in cnt.items()),reverse=True)
        groups=[k for v,k in g]
        counts=[v for v,k in g]
        st=len(cnt)==5 and (r[0]-r[4]==4 or r==[14,5,4,3,2])
        if r==[14,5,4,3,2]: groups=[5,4,3,2,1]
        if st and f: c=8
        elif counts==[4,1]: c=7
        elif counts==[3,2]: c=6
        elif f: c=5
        elif st: c=4
        elif counts[0]==3: c=3
        elif counts==[2,2,1]: c=2
        elif counts[0]==2: c=1
        else: c=0
        return (c,groups)
    s=[score(h) for h in hands]
    b=max(s)
    return [i for i,x in enumerate(s) if x==b]
