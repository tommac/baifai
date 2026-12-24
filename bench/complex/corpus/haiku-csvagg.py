import csv,io,re
def csvagg(text):
    rows=csv.reader(io.StringIO(text));next(rows,None);d={}
    for r in rows:
        if len(r)!=3 or not re.fullmatch(r'[+-]?[0-9]+',r[2]):continue
        p=int(r[2]);k=r[0]
        if k not in d:d[k]=[p,p,r[1]]
        else:
            e=d[k];e[0]+=p
            if p>e[1]:e[1]=p;e[2]=r[1]
    return sorted(((k,v[0],v[2]) for k,v in d.items()),key=lambda x:(-x[1],x[0]))
