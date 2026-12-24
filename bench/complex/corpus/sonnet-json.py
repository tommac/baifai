import re
def json_fmt(s):
    t=re.findall(r'"[^"\\\x00-\x1f]*"|-?(?:0|[1-9][0-9]*)|true|false|null|[^ ]',s)[::-1]
    def need(c):
        if t.pop()!=c: raise ValueError
    def string(x):
        if len(x)<2 or x[0]!='"': raise ValueError
        return x
    def val():
        x=t.pop()
        if x in('{','['):
            e='}' if x=='{' else ']'
            a=[]
            while t[-1]!=e:
                if a: need(',')
                if x=='{':
                    k=string(t.pop())
                    need(':')
                    a.append((k[1:-1],k+':'+val()))
                else: a.append(val())
            t.pop()
            if x=='{': a=[v for _,v in sorted(a,key=lambda p:p[0])]
            return x+','.join(a)+e
        if re.fullmatch(r'-?[0-9]+|true|false|null',x): return x
        return string(x)
    try:
        r=val()
        return 'error' if t else r
    except (ValueError,IndexError,RecursionError): return 'error'
