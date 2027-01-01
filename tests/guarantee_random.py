"""Random functions with a contract, judged by the gate. What it calls proven is evaluated here on thousands of other inputs, and has to hold.

Run python3 -B tests/guarantee_random.py target/cli/baifai target/baifai/rebuilt.bf [SEED SECONDS].
Half of the modules are about numbers near the limits of 64 bits, the others about lists, texts, bytes and maps. In half of each, every claim is false for an
input that was seen here, so none may be proven. Without SEED and SECONDS the same few modules run each time. The gate runs samples after a proof: one
that overrules a proof is a failure here as well, because then the prover was wrong. This finds mistakes in the prover. It can't show that there are none.
"""
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

from guarantees import digest, require

# ---- numbers: an expression is an int, the name of an argument or (operator, parts...)
MIN,MAX=-2**63,2**63-1
wrap=lambda v:(v-MIN)%2**64+MIN
class Trap(Exception): pass
def tdiv(a,b):
    if b==0 or (a==MIN and b==-1): raise Trap
    q=abs(a)//abs(b); return q if (a<0)==(b<0) else -q
def chk(v):
    if not MIN<=v<=MAX: raise Trap
    return v
clampv=lambda v:max(MIN,min(MAX,v))
OPS={'+':lambda a,b:chk(a+b),'-':lambda a,b:chk(a-b),'*':lambda a,b:chk(a*b),'/':tdiv,'%':lambda a,b:chk(a-tdiv(a,b)*b),
 'w+':lambda a,b:wrap(a+b),'w-':lambda a,b:wrap(a-b),'w*':lambda a,b:wrap(a*b),'sadd':lambda a,b:clampv(a+b),'ssub':lambda a,b:clampv(a-b),'smul':lambda a,b:clampv(a*b),
 'band':lambda a,b:a&b,'bor':lambda a,b:a|b,'bxor':lambda a,b:a^b}
SH={'<<':lambda a,k:wrap(a<<k),'>>':lambda a,k:a>>k,'>>>':lambda a,k:wrap((a%2**64)>>k)}
CMP={'==':lambda a,b:a==b,'!=':lambda a,b:a!=b,'<':lambda a,b:a<b,'<=':lambda a,b:a<=b,'>':lambda a,b:a>b,'>=':lambda a,b:a>=b}
def num_ev(e,x):
    if isinstance(e,int): return e
    if isinstance(e,str): return x[e]
    o=e[0]
    if o=='if': return num_ev(e[2],x) if num_ev(e[1],x) else num_ev(e[3],x)
    if o=='!': return not num_ev(e[1],x)
    a=num_ev(e[1],x)
    b=num_ev(e[2],x)
    if o=='&': return a and b
    if o=='|': return a or b
    if o in SH: return SH[o](a,b)
    return (OPS.get(o) or CMP[o])(a,b)
def num_sh(e):
    if isinstance(e,int): return str(e)
    if isinstance(e,str): return e
    return '('+' '.join([e[0]]+[num_sh(x) for x in e[1:]])+')'
def num_gen(r):
    small=lambda: r.choice([0,1,2,3,4,5,7,8,10,15,16,60,100,255,256,1000,65535,1000000,-1,-2,-5,-100])
    def num(d,vs):
        if d==0 or r.random()<.25: return r.choice(vs) if r.random()<.75 else small()
        k=r.random()
        if k<.13: return ('if',cond(d-1,vs),num(d-1,vs),num(d-1,vs))
        if k<.22: return (r.choice(['<<','>>','>>>']),num(d-1,vs),r.choice([0,1,2,3,4,8,16,31,32,48,62,63]))
        if k<.38: return (r.choice(['band','bor','bxor']),num(d-1,vs),r.choice([1,3,7,15,255,65280,65535,-1,-256]) if r.random()<.7 else num(d-1,vs))
        if k<.55: return (r.choice(['/','%']),num(d-1,vs),r.choice([1,2,3,4,7,10,16,60,100,256,-1,-3,-10]) if r.random()<.75 else num(d-1,vs))
        return (r.choice(['+','+','-','-','*','w+','w-','w*','sadd','ssub','smul']),num(d-1,vs),num(d-1,vs))
    def cond(d,vs):
        k=r.random()
        if d>0 and k<.3: return (r.choice(['&','|']),cond(d-1,vs),cond(d-1,vs))
        if d>0 and k<.36: return ('!',cond(d-1,vs))
        return (r.choice(list(CMP)),num(min(d,1),vs),num(min(d,1),vs) if r.random()<.5 else small())
    n=r.choice([1,2,2,3]); vs=[f'${i}' for i in range(n)]
    hi=r.choice([1,10,100,255,1000,65535,10**6,10**9,2**31,2**40,2**62,MAX]); bounds=[]
    for v in vs:
        if r.random()<.8: lo=r.choice([0,0,1,-1,-hi,-5]); bounds.append((v,min(lo,hi),max(lo,hi)))
    pre=None
    for v,a,b in bounds:
        c=('&',('>=',v,a),('<=',v,b)); pre=c if pre is None else ('&',pre,c)
    if r.random()<.4:
        c=cond(1,vs); pre=c if pre is None else ('&',pre,c)
    body=num(r.choice([1,2,2,3]),vs)
    # a claim that is often true: a limit close to the values that were seen, a relation that the samples keep, or the same value written differently
    return n,vs,bounds,pre,body,cond(r.choice([0,1,1,2]),vs+['$ret','$ret','$ret'])
def num_inputs(r,n,vs,bounds,k):
    b={v:(a,c) for v,a,c in bounds}; out=[]
    for _ in range(k):
        x={}
        for v in vs:
            lo,hi=b.get(v,(MIN,MAX)); m=r.random()
            if m<.35: t=r.choice([lo,hi,lo+1,hi-1,lo+2,hi-2])
            elif m<.6: t=r.choice([0,1,-1,2,3,7,8,255,256,10,100,MIN,MAX,MAX-1,MIN+1,2**32,2**31,-2**31])
            elif m<.8: t=r.randint(-300,300)
            elif m<.9: t=r.randint(lo,hi)
            else: t=r.choice([1,-1])*(1<<r.randint(0,62))+r.randint(-2,2)
            x[v]=max(lo,min(hi,t))
        out.append(x)
    return out
def num_check(pre,body,post,xs):
    met=0
    for x in xs:
        try:
            if pre is not None and not num_ev(pre,x): continue
        except Trap: return 'pre traps',x,met
        met+=1
        try: y=dict(x); y['$ret']=num_ev(body,x); ok=num_ev(post,y)
        except Trap: return 'traps',x,met
        if not ok: return 'false',x,met
    return None,None,met
# ---- values: an expression is (kind, type, parts...)
T={'I':'I','B':'B','L':'[I]','S':'S','Y':'Bytes','M':'{I I}'}
HEAD='''fn inc(I)->I:(w+ $0 1)
fn pos(I)->B:(> $0 0)
fn addw(I I)->I:(w+ $0 $1)
fn snoc([I] I)->[I]:(list_push $0 $1)
fn snoc_if([I] I)->[I]:(if (> $1 0) (list_push $0 $1) $0)
fn putk({I I} I)->{I I}:(map_put $0 $1 1)
fn keep([I] I)->[I]:(match (list_set $0 0 $1) ((_) $0) ((r) r))
fn twice([I] I)->[I]:(list_push (list_push $0 $1) $1)
fn second([I])->I:(get_or $0 1 0)
fn longer([I] I)->[I] ! (> (list_len $ret) (list_len $0)):(list_push $0 $1)
fn sgn(I)->I ! (& (>= $ret -1) (<= $ret 1)):(if (> $0 0) 1 (if (< $0 0) -1 0))
fn bit(Bytes I)->Bytes:(if (== $1 0) $0 (bytes_concat $0 b"01"))
'''
def utf(b):
    try: b.decode('utf-8'); return True
    except UnicodeDecodeError: return False
def part(s,lo,hi,text):
    if not 0<=lo<=hi<=len(s): return None
    if text and not (utf(s[:lo]) and utf(s[:hi])): return None
    return s[lo:hi]
def sgn(a): return (a>0)-(a<0)
def fsnoc(a,x): return a+(x,)
FOLD={'snoc':fsnoc,'snoc_if':lambda a,x:a+(x,) if x>0 else a,'keep':lambda a,x:(x,)+a[1:] if a else a,'addw':lambda a,x:wrap(a+x),'longer':fsnoc,'twice':lambda a,x:a+(x,x)}
def putk(m,x): d=dict(m); d[x]=1; return frozenset(d.items())
FOLD['putk']=putk; FOLD['bit']=lambda a,x:a if x==0 else a+b'\1'
def ev(e,x):
    k=e[0]
    if k=='mnew': return frozenset()
    if k=='lit': return e[2]
    if k=='var': return x[e[2]]
    if k=='if': return ev(e[3],x) if ev(e[2],x) else ev(e[4],x)
    if k=='fold':
        r=ev(e[3],x)
        for i in ev(e[2],x): r=FOLD[e[4]](r,i)
        return r
    a=[ev(s,x) for s in e[2:] if isinstance(s,tuple)]
    if k=='+':
        v=a[0]+a[1]
        if not MIN<=v<=MAX: raise Trap
        return v
    if k=='w+': return wrap(a[0]+a[1])
    if k=='w-': return wrap(a[0]-a[1])
    if k=='len': return len(a[0])
    if k=='at': return a[0][a[1]] if 0<=a[1]<len(a[0]) else a[2]
    if k=='mat': return dict(a[0]).get(a[1],a[2])
    if k=='opt==':
        g=lambda s,i:(s[i] if 0<=i<len(s) else None) if not isinstance(s,frozenset) else dict(s).get(i)
        return g(a[0],a[1])==g(a[2],a[3])
    if k=='==': return a[0]==a[1]
    if k=='!=': return a[0]!=a[1]
    if k=='<': return a[0]<a[1]
    if k=='<=': return a[0]<=a[1]
    if k=='>=': return a[0]>=a[1]
    if k=='&': return a[0] and a[1]
    if k=='|': return a[0] or a[1]
    if k=='!': return not a[0]
    if k=='list': return tuple(a)
    if k=='push': return a[0]+(a[1],)
    if k=='set': return a[0][:a[1]]+(a[2],)+a[0][a[1]+1:] if 0<=a[1]<len(a[0]) else a[3]
    if k=='keys': return tuple(sorted(dict(a[0])))
    if k=='map': return tuple(wrap(v+1) for v in a[0])
    if k=='filter': return tuple(v for v in a[0] if v>0)
    if k=='range': return tuple(a[0]+i for i in range(max(0,a[1])))
    if k=='cat': return a[0]+a[1]
    if k=='s2b': return a[0]
    if k=='b2s': return a[0] if utf(a[0]) else a[1]
    if k=='cut':
        p=part(a[0],a[1],a[2],e[1]=='S'); return a[3] if p is None else p
    if k=='put': d=dict(a[0]); d[a[1]]=a[2]; return frozenset(d.items())
    if k=='del': d=dict(a[0]); d.pop(a[1],None); return frozenset(d.items())
    if k=='inc': return wrap(a[0]+1)
    if k=='second': return a[0][1] if len(a[0])>1 else 0
    if k=='sgn': return sgn(a[0])
    if k=='twice': return a[0]+(a[1],a[1])
    if k=='longer': return a[0]+(a[1],)
    raise Exception(k)
LEN={'L':'list_len','S':'str_len','Y':'bytes_len','M':'map_len'}
def neg(e): return e[0]=='lit' and e[1]=='I' and e[2]<0
def sh(e):
    if e[0]=='mnew': return '(map_new I I)'
    # a position below 0 and limits in the wrong order are refused before any proof if they are literals
    if e[0] in('at','set','cut','range','opt=='): e=tuple(('w-','I',('lit','I',0),('lit','I',-i[2])) if isinstance(i,tuple) and neg(i) else i for i in e)
    k=e[0]; t=e[1]
    if k=='lit':
        v=e[2]
        if t=='I': return str(v)
        if t=='B': return 'true' if v else 'false'
        if t=='S': return '"'+v.decode()+'"'
        if t=='Y': return 'b"'+v.hex()+'"'
    if k=='var': return e[2]
    a=[sh(s) for s in e[2:] if isinstance(s,tuple)]
    if k=='fold': return f'(fold {a[0]} {a[1]} @{e[4]})'
    if k=='len': return f'({LEN[e[2][1]]} {a[0]})'
    if k=='at': return f'(get_or {a[0]} {a[1]} {a[2]})' if e[2][1]=='L' else f'(match (byte_at {a[0]} {a[1]}) ((_) {a[2]}) ((v) v))'
    if k=='mat': return f'(get_or {a[0]} {a[1]} {a[2]})'
    if k=='opt==': g={'L':'list_get','M':'map_get','Y':'byte_at'}; return f'(== ({g[e[2][1]]} {a[0]} {a[1]}) ({g[e[4][1]]} {a[2]} {a[3]}))'
    if k=='list': return '(list I'+''.join(' '+i for i in a)+')'
    if k=='push': return f'(list_push {a[0]} {a[1]})'
    if k=='set': return f'(match (list_set {a[0]} {a[1]} {a[2]}) ((_) {a[3]}) ((r) r))'
    if k=='keys': return f'(map_keys {a[0]})'
    if k=='map': return f'(map {a[0]} @inc)'
    if k=='filter': return f'(filter {a[0]} @pos)'
    if k=='range': return f'(range {a[0]} {a[1]})'
    if k=='cat': return f"({'str_concat' if t=='S' else 'bytes_concat'} {a[0]} {a[1]})"
    if k=='s2b': return f'(str_to_bytes {a[0]})'
    if k=='b2s': return f'(match (bytes_to_str {a[0]}) ((_) {a[1]}) ((r) r))'
    if k=='cut': return f"(match ({'str_slice' if t=='S' else 'bytes_slice'} {a[0]} {a[1]} {a[2]}) ((_) {a[3]}) ((r) r))"
    if k=='put': return f'(map_put {a[0]} {a[1]} {a[2]})'
    if k=='del': return f'(map_del {a[0]} {a[1]})'
    if k in('inc','second','sgn','twice','longer'): return '(@'+k+''.join(' '+i for i in a)+')'
    return '('+k+''.join(' '+i for i in a)+')'
class G:
    def __init__(s,r,vs): s.r=r; s.vs=vs
    def leaf(s,t):
        r=s.r; own=[('var',t,v) for v,u in s.vs if u==t]
        if own and r.random()<.8: return r.choice(own)
        if t=='I': return ('lit','I',r.choice([0,0,1,1,2,3,-1,5]))
        if t=='B': return ('lit','B',r.random()<.5)
        if t=='S': return ('lit','S',r.choice([b'',b'a',b'ab','é'.encode(),'aé'.encode()]))
        if t=='Y': return ('lit','Y',r.choice([b'',b'\0',b'\1\2',b'a',b'\xc3',bytes(range(5))]))
        if t=='L': return ('list','L')+tuple(s.leaf('I') for _ in range(r.randint(0,3)))
        if t=='M': return own[0] if own else ('put','M',('mnew','M'),s.leaf('I'),s.leaf('I'))
    def g(s,t,d):
        r=s.r
        if d<=0 or r.random()<.18: return s.leaf(t)
        g=lambda u:s.g(u,d-1); c=r.random()
        if c<.14: return ('if',t,g('B'),g(t),g(t))
        if t=='I':
            k=r.choice(['len','len','len','at','at','at','mat','mat','w+','w-','+','inc','second','sgn','foldi'])
            if k=='len': return ('len','I',g(r.choice('LLSYM')))
            if k=='at': return ('at','I',g(r.choice('LLY')),g('I'),g('I'))
            if k=='mat': return ('mat','I',g('M'),g('I'),g('I'))
            if k in('w+','w-','+'): return (k,'I',g('I'),g('I'))
            if k=='foldi': return ('fold','I',g('L'),g('I'),'addw')
            return (k,'I',g('L' if k=='second' else 'I'))
        if t=='B':
            k=r.choice(['==I','<','<=','>=','!=I','==X','==X','==X','opt','opt','&','|','!'])
            if k in('==I','!=I'): return (k[:2],'B',g('I'),g('I'))
            if k in('<','<=','>='): return (k,'B',g('I'),g('I'))
            if k=='==X': u=r.choice('LLSYM'); return (r.choice(['==','==','!=']),'B',g(u),g(u))
            if k=='opt': u=r.choice('LMMY'); return ('opt==','B',g(u),g('I'),g(u),g('I'))
            return (k,'B',g('B')) if k=='!' else (k,'B',g('B'),g('B'))
        if t=='L':
            k=r.choice(['list','push','push','push','set','set','set','keys','map','filter','range','fold','fold','fold','twice','longer'])
            if k=='list': return ('list','L')+tuple(g('I') for _ in range(r.randint(0,4)))
            if k in('push','twice','longer'): return (k,'L',g('L'),g('I'))
            if k=='set': return ('set','L',g('L'),g('I'),g('I'),g('L'))
            if k=='keys': return ('keys','L',g('M'))
            if k=='range': return ('range','L',s.leaf('I'),('lit','I',r.choice([0,1,2,3,5,-1])))
            if k=='fold': return ('fold','L',g('L'),g('L'),r.choice(['snoc','snoc_if','keep','longer','twice']))
            return (k,'L',g('L'))
        if t=='M':
            k=r.choice(['put','put','put','del','del','fold'])
            if k=='put': return ('put','M',g('M'),g('I'),g('I'))
            if k=='fold': return ('fold','M',g('L'),g('M'),'putk')
            return ('del','M',g('M'),g('I'))
        k=r.choice(['cat','cat','cat','cut','cut','conv']+(['fold'] if t=='Y' else []))
        if k=='cat': return ('cat',t,g(t),g(t))
        if k=='cut':
            lo,hi=g('I'),g('I')
            if lo[0]=='lit' and hi[0]=='lit' and lo[2]>hi[2]: lo,hi=hi,lo
            return ('cut',t,g(t),lo,hi,g(t))
        if k=='fold': return ('fold','Y',g('L'),g('Y'),'bit')
        return ('b2s','S',g('Y'),g('S')) if t=='S' else ('s2b','Y',g('S'))
    # the same expression with one or two parts written anew
    def near(s,e,d=3):
        r=s.r; subs=[i for i in range(2,len(e)) if isinstance(e[i],tuple)]
        if e[0]=='range': return e
        if not subs or d<=0 or r.random()<.25: return s.g(e[1],1) if r.random()<.6 else e
        i=r.choice(subs); return e[:i]+(s.near(e[i],d-1),)+e[i+1:]
def one_value(r,t):
    I=lambda:r.choice([0,0,1,1,2,3,-1,-2,4,5,MAX,MIN]) if r.random()<.9 else r.randint(-9,9)
    if t=='I': return I()
    if t=='B': return r.random()<.5
    if t=='L': return tuple(I() for _ in range(r.choice([0,1,1,2,2,3,4])))
    if t=='M': return frozenset(dict((I(),I()) for _ in range(r.choice([0,1,1,2,3]))).items())
    if t=='S': return ''.join(r.choice('abé€') for _ in range(r.choice([0,1,1,2,3]))).encode()
    return bytes(r.choice([0,1,2,97,98,0xc3,0xa9,255]) for _ in range(r.choice([0,1,1,2,3,4])))
def check(pre,body,post,names,r,k,need=0):
    met=0
    for _ in range(k):
        x={v:one_value(r,t) for v,t in names}
        try:
            if pre is not None and not ev(pre,x): continue
        except Trap: return 'pre',x,met
        met+=1
        try: y=dict(x); y['$ret']=ev(body,x); ok=ev(post,y)
        except Trap: return 'trap',x,met
        if not ok: return 'false',x,met
    return None,None,met
def program(seed,false):
    r=random.Random(seed)
    for _ in range(400):
        n=r.choice([1,2,2,3]); ts=[r.choice('LLLSYMMII') for _ in range(n)]; names=[(f'${i}',t) for i,t in enumerate(ts)]
        out=r.choice('LLLSYMMIIB'); g=G(r,names); body=g.g(out,r.choice([1,2,2,3])); h=G(r,names+[('$ret',out)]*3)
        pre=g.g('B',1) if r.random()<.4 else None; c=r.random(); ret=('var',out,'$ret')
        if c<.35: post=('==','B',ret,g.near(body))
        elif c<.6 and out in LEN: post=(r.choice(['==','==','<=','>=']),'B',('len','I',ret),('w+','I',('len','I',g.g(r.choice([t for t in ts if t in LEN] or ['L']),1)),('lit','I',r.choice([0,0,1,1,2,-1]))))
        elif c<.75 and out in 'LYM': i=g.g('I',1); post=(r.choice(['==','==','!=']),'B',('at' if out!='M' else 'mat','I',ret,i,('lit','I',0)),g.g('I',2)) if r.random()<.5 else ('opt==','B',ret,i,g.near(body),i)
        else: post=h.g('B',2)
        if '$ret' not in sh(post): continue
        q=random.Random(r.random()); w,_x,met=check(pre,body,post,names,q,60)
        if false:
            # a claim that is false, but not at once: several inputs in a row keep it
            if w=='false' and met>=3: return names,out,pre,body,post
        elif met>=8 and w is None: return names,out,pre,body,post
    return None
# ---- the gate
def module(seed,kind,false):
    """20 functions whose claim the first inputs keep, or if `false`, refute after several that keep it: (source line, check on N more inputs)."""
    out=[]; i=0
    while len(out)<20:
        s=seed*1000+i; i+=1; r=random.Random(s)
        if kind=='numbers':
            for _ in range(60):
                n,vs,bounds,pre,body,post=num_gen(r); xs=num_inputs(r,n,vs,bounds,40); w,_,met=num_check(pre,body,post,xs)
                if not false and w is None and met>=5 and r.random()<.5: # a limit that is just true or just false
                    v=[num_ev(body,x) for x in xs if pre is None or num_ev(pre,x)]; m=r.choice([max(v),min(v)])
                    post=('<=' if m==max(v) else '>=','$ret',clampv(m+r.choice([0,0,1,-1])))
                if 'ret' in num_sh(post) and (w=='false' and met>=3 if false else w is None and met>=5): break
            else: continue
            types,ret,text=['I']*n,'I',num_sh
            more=lambda k,pre=pre,body=body,post=post,n=n,vs=vs,bounds=bounds,s=s: num_check(pre,body,post,num_inputs(random.Random(s+1),n,vs,bounds,k))
        else:
            p=program(s,false)
            if not p: continue
            names,o,pre,body,post=p; types,ret,text=[T[t] for _,t in names],T[o],sh
            more=lambda k,pre=pre,body=body,post=post,names=names,s=s: check(pre,body,post,names,random.Random(s+1),k)
        k=len(out); out.append((f"fn f{k}({' '.join(types)})->{ret}"+(f" ? {text(pre)}" if pre is not None else '')+f" ! {text(post)}:{text(body)}",more))
    return out
def judge(cli,guest,folder,seed,kind,false):
    fs=module(seed,kind,false); src=folder/f'{kind}{seed}{false}.bfc'
    src.write_text('!bf2 z\n'+(HEAD if kind=='values' else '')+'\n'.join(f for f,_ in fs)+'\n')
    run=subprocess.run([cli,'build-total',src,src.with_suffix('.bf'),'--json','--full'],stdout=subprocess.PIPE,timeout=300,
                       env=dict(os.environ,BAIFAI_COMPILER=str(guest),BAIFAI_MAX_MEMORY=os.environ.get('BAIFAI_MAX_MEMORY','2048')))
    reply=json.loads(run.stdout); diagnostics=reply['diagnostics']; where=(kind,seed)
    require(reply['success'] or reply.get('judged'),(where,diagnostics[:2]))
    require(not any('overruled_proof' in (d.get('details') or {}) for d in diagnostics),('a sample overrules a proof',where,diagnostics))
    left={d.get('alias') for d in diagnostics}
    if not reply['success']: require(len(left)==reply['judged']['functions']-reply['judged']['proven'],('a function without a verdict',where,reply['judged']))
    proven=0
    for i,(line,more) in enumerate(fs):
        if f'f{i}' in left: continue
        wrong,inputs,_=more(4000)
        require(not false and not wrong,('a false proof',where,line,wrong,inputs)); proven+=1
    return dict(kind=kind,claims='false' if false else 'kept by samples',functions=len(fs),proven=proven)
def main(cli,guest,seed,seconds,folder):
    hashes=digest(cli),digest(guest); rows={}; end=time.time()+seconds; modules=0
    with ThreadPoolExecutor(5) as pool:
        while True:
            jobs=[(seed+modules+i,kind,false) for i in range(3) for kind in ('numbers','values') for false in (False,True)]; modules+=3
            for r in pool.map(lambda j:judge(cli,guest,folder,*j),jobs):
                row=rows.setdefault((r['kind'],r['claims']),dict(r,functions=0,proven=0)); row['functions']+=r['functions']; row['proven']+=r['proven']
            if time.time()>=end: break
    # a prover that proves nothing would pass all of the above
    require(all(r['proven']>=r['functions']//4 for r in rows.values() if r['claims']!='false') and hashes==(digest(cli),digest(guest)),('too few proofs',list(rows.values())))
    return dict(cli_sha256=hashes[0],guest_sha256=hashes[1],seed=seed,next_seed=seed+modules,results=list(rows.values()))
if __name__=='__main__':
    if len(sys.argv) not in (3,5): sys.exit(__doc__)
    with tempfile.TemporaryDirectory() as t: print(json.dumps(main(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve(),*(map(int,sys.argv[3:]) if sys.argv[3:] else (1,0)),Path(t))))
