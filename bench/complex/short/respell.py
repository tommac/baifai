"""The spelling of the short form for a Python program, and nothing else changed. A test harness: it prepares the same program for both sides of a comparison.

  respell.py FILE.py     prints FILE in the short form"""
import re, sys

STR=r"((?:rf|fr|f|r)?(?:\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'))"
def looped(L,i):
    """Does line i stand in a loop? There the last value isn't the function's."""
    deep=lambda l:len(l)-len(l.lstrip())
    d=deep(L[i])
    for l in reversed(L[:i]):
        if deep(l)<d:
            d=deep(l)
            if re.match(r"\s*(for|while)\b",l): return True
            if re.match(r"\s*else\b",l): d+=1   # the loop or `if` it belongs to stands as deep
    return False


def respell(s):
    # one statement a line: the lines of a bracket are joined
    # a text over several lines stays as it is, unless it stands alone as a statement, for people
    kept=[]
    def keep(m):
        before=s[:m.start()].rstrip()
        if (not before or before[-1] not in "([{,=+") and not s[s.rfind("\n",0,m.start())+1:m.start()].strip() and re.match(r"[ \t]*(\n|$)",s[m.end():]): return ""
        kept.append(m[2]); return m[1]+f'"\x01{len(kept)-1}\x01"'
    s=re.sub(r'((?:\b(?:rf|fr|f|r))?)("""[\s\S]*?""")',keep,s); out=[]; depth=0; buf=""
    for l in s.split("\n"):
        code=re.sub(STR,lambda m:"_"*len(m[0]),l); c=code.find("#"); 
        if c>=0: l=l[:c].rstrip(); code=code[:c]
        if not l.strip(): continue
        buf=buf+" "+l.strip() if depth>0 else l; depth+=sum(code.count(x) for x in "([{")-sum(code.count(x) for x in ")]}")
        if depth<=0: out.append(buf); buf=""; depth=0
    L=[l for l in out if not re.match(r"\s*(from|import) ",l) or re.match(r"from string import .*\bdigits\b",l)]; res=[]   # `digits` alone is a function
    for i,l in enumerate(L):
        ind=re.match(r"\s*",l)[0]; body=l[len(ind):]; ind=" "*(len(ind)//2); isdef=body.startswith("def "); body=re.sub(r"^def ","",body)
        if isdef: body=re.sub(r"\) *->.*:$","):",body); body=re.sub(r"(\w+) *: *[\w\[\], |.]+?(?=[,)=])",r"\1",body)
        parts=re.split(STR,body)
        # texts side by side are one text in Python
        k=len(parts)-2
        while k>1:
            if k%2 and not parts[k-1].strip() and k-2>0:
                a,c=parts[k-2],parts[k]; qa,qc=re.match(r"\w*",a)[0],re.match(r"\w*",c)[0]
                if qa==qc and a[-1]==c[-1]: parts[k-2:k+1]=[a[:-1]+c[len(qc)+1:]]
                else: parts[k-1]=" + "
            k-=2
        parts=[p if k%2 else re.sub(r", ?(?!\)|\s*=[^=])"," ",p) for k,p in enumerate(parts)]
        parts=[re.sub(r"^(r?)f|^f(r)",r"\1\2",p) if k%2 and not re.search(r"(?<!\{)\{['\"]",p) else p for k,p in enumerate(parts)]
        body="".join(parts); body=re.sub(r":$","",body); nxt=L[i+1] if i+1<len(L) else ""
        if (not nxt or not nxt[0].isspace()) and not looped(L,i): body=re.sub(r"^return ","",body)
        body=re.sub(r"raise ValueError\((.*)\)$",r"fail \1",body); body=re.sub(r"raise ValueError$",'fail "no"',body); body=re.sub(r"\( ","(",body)
        res.append(ind+body.rstrip())
    return re.sub('"\x01(\\d+)\x01"',lambda m:kept[int(m[1])],"\n".join(res))


if __name__ == "__main__": print(respell(open(sys.argv[1]).read()))
