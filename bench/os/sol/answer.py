def pick(mask,start,a,b):
    n=(mask|mask<<4)>>start
    n=(n&-n)<<start
    return (n|n>>4)&15

def pages(used,own,bit,free):
    if bit not in (1,2,4,8): return own
    return own&~bit if free==1 else own|(bit&~used)

def recover(a,b,x,y):
    if not a&32768: return b if b&32768 else 0
    return b if b&32768 and 0<((b>>8)-(a>>8)&127)<64 else a

def packet(kind,seq,data,check):
    return kind*256+data if 1<=kind<=3 and check==kind^seq^data else 0

def cas(pair,key,old,new):
    if key not in (0,1): return pair
    s=key*8
    return pair^((old^new)<<s) if pair>>s&255==old else pair

def upgrade(live,next,ok,cost):
    return next if next>live and ok==7 and cost<100 else live
