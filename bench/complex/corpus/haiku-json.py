import re
def json_fmt(s):
    R=re.compile(r'[ \t\n\r]*(?:([{}\[\]:,])|("[^"\\]*")|(-?(?:0|[1-9][0-9]*))|(true|false|null))')
    T=[];p=0
    while True:
        m=R.match(s,p)
        if not m: break
        T.append(m.group(m.lastindex));p=m.end()
    if s[p:].strip(' \t\n\r'): return "error"
    k=[0]
    def pk(): return T[k[0]] if k[0]<len(T) else None
    def nx():
        t=pk();k[0]+=1;return t
    def val():
        t=nx()
        if t is None: raise ValueError
        if t=='{':
            d={}
            if pk()=='}': nx();return '{}'
            while True:
                key=nx()
                if not key or key[0]!='"' or nx()!=':': raise ValueError
                d[key[1:-1]]=val()
                t=nx()
                if t=='}': break
                if t!=',': raise ValueError
            return '{'+','.join('"%s":%s'%(q,d[q]) for q in sorted(d))+'}'
        if t=='[':
            if pk()==']': nx();return '[]'
            a=[]
            while True:
                a.append(val())
                t=nx()
                if t==']': break
                if t!=',': raise ValueError
            return '['+','.join(a)+']'
        if t[0] in '"-0123456789' or t in ('true','false','null'): return t
        raise ValueError
    try:
        v=val()
        return v if k[0]==len(T) else "error"
    except ValueError:
        return "error"
