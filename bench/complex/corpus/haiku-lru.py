from collections import OrderedDict
def lfu(cap, ops):
    c=OrderedDict(); tot=h=m=0; ev=[]
    for op in ops:
        p=op.split()
        if p[0]=="set":
            k=p[1]; s=int(p[2])
            if s>cap: continue
            if k in c: tot-=c.pop(k)
            while c and tot+s>cap:
                k2,v=c.popitem(last=False); tot-=v; ev.append(k2)
            c[k]=s; tot+=s
        elif p[0]=="use":
            if p[1] in c: c.move_to_end(p[1]); h+=1
            else: m+=1
        elif p[0]=="del":
            if p[1] in c: tot-=c.pop(p[1])
    return h,m,ev,list(c)
