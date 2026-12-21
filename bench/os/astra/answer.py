def pick(mask,start,a,b):
    for i in range(4):
        bit=1<<((start+i)%4)
        if mask&bit:return bit
    return 0

def pages(used,own,bit,free):
    if bit not in (1,2,4,8):return own
    return own&~bit if free==1 else own|(bit&~used)

def recover(a,b,x,y):
    if b<32768:return a if a>=32768 else 0
    if a<32768 or 0<((b//256-a//256)%128)<64:return b
    return a

def packet(kind,seq,data,check):
    return 256*kind+data if 1<=kind<=3 and check==kind^seq^data else 0

def cas(pair,key,old,new):
    if key in (0,1) and pair>>(8*key)&255==old:return pair^((old^new)<<(8*key))
    return pair

def upgrade(live,next,ok,cost):
    return next if next>live and ok==7 and cost<100 else live
