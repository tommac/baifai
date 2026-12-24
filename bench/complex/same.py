#!/usr/bin/env python3
"""Differential test: each snippet must give the same answer in Python and in `!brief`.

Snippets are plain Python, so any difference is a compiler bug or a documented semantic gap.
"""
import json, os, pathlib, subprocess, sys, tempfile
sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run import BAIFAI, ROOT, lit
FORCE = False
S = []  # (source defining f, argument tuples)
def t(src, *args): S.append((src.strip("\n"), args))

INTS = [(7, 2), (-7, 2), (7, -2), (-7, -2), (0, 5), (6, 3), (-6, 3)]
t("def f(a,b): return (a//b, a%b, a-b, a*b, abs(a), -a, min(a,b), max(a,b), divmod(a,b))", *INTS)
t("def f(a,b): return (a&b, a|b, a^b, ~a, a<<3, a>>1, a>>70)", *INTS)
t("def f(a): return [a**0, a**1, a**3, 2**a]", (0,), (3,), (5,))
t("def f(a): return (str(a), int(str(a)), f'{a}', f'{a:5}|{a:<5}|{a:>5}|{a:^5}|{a:05d}')", (0,), (7,), (-12,), (123456,))
t("def f(s): return (f'{s:5}|{s:>5}|{s:^6}|{s:*<4}', s.ljust(4,'.'), s.rjust(4), s.center(5,'-'), s.zfill(4))", ("",), ("a",), ("ab",), ("abcdef",))
t("def f(s): return (s.split(' '), s.split(), s.split(' ',1), s.strip(), s.lstrip(), s.rstrip())", ("a b  c",), ("",), ("  x y ",), ("one",))
t("def f(s): return (s.upper(), s.lower(), s.isupper(), s.islower(), s.isdigit(), s.isalpha(), s.isalnum(), s.isspace())", ("",), ("aB1",), ("abc",), ("ABC",), ("12",), ("  ",), ("A1",))
t("def f(s,x): return (s.find(x), s.rfind(x), s.count(x), s.replace(x,'--'), x in s, s.startswith(x), s.endswith(x), s.partition(x))", ("abcabc", "bc"), ("aaaa", "aa"), ("x", "abc"), ("hello", "l"))
t("def f(s): return (s[::-1], s[1:3], s[-2:], s[:-1], s[5:], s[::2], s[1:], s[3:1])", ("abcdef",), ("a",), ("",))
t("def f(x): return (x[::-1], x[1:3], x[-2:], x[:-1], x[5:], x[::2], x[1:], x[:0], x*2, x+[9])", ([1, 2, 3, 4],), ([5],), ([],))
t("def f(x): return (sorted(x), sorted(x,reverse=True), sorted(x,key=lambda v:-v), sum(x), len(x), sorted(set(x)))", ([3, 1, 2, 3],), ([],), ([-1, 5, -9],))
t("def f(x): return (min(x), max(x), min(x,key=lambda v:v%3), max(x,key=lambda v:(v%3,-v)))", ([3, 1, 2, 3],), ([-1, 5, -9],))
t("def f(x): return (sorted(x), min(x), max(x), sorted(x,key=lambda p:(-p[1],p[0])))", ([("b", 1), ("a", 2), ("c", 1)],), ([("z", 0)],))
t("def f(x): return (any(v>2 for v in x), all(v>0 for v in x), next((v for v in x if v>1),-1), [i for i,v in enumerate(x) if v>1])", ([3, 1, 2],), ([],), ([1, 1],))
t("def f(x): return {k:len(k) for k in x}", (["a", "bb", "a"],), (["zz"],))
t("def f(x):\n d={}\n for w in x: d[w]=d.get(w,0)+1\n return sorted(d.items())", (["a", "bb", "a"],), ([],))
t("def f(x):\n d={}\n for w in x: d.setdefault(len(w),[]).append(w)\n return [(k,d[k]) for k in sorted(d)]", (["a", "bb", "c"],), ([],))
t("from collections import defaultdict\ndef f(x):\n d=defaultdict(list)\n for i,w in enumerate(x): d[w].append(i)\n return sorted(d.items())", (["a", "bb", "a"],), ([],))
t("from collections import Counter\ndef f(s):\n c=Counter(s)\n return sorted(c.items(),key=lambda p:(-p[1],p[0]))", ("banana",), ("",))
t("def f(n):\n a,b=0,1\n while n>0:\n  a,b=b,a+b\n  n-=1\n return a", (0,), (1,), (50,))
t("def f(n):\n r=[]\n for i in range(n):\n  if i%2: continue\n  if i>7: break\n  r.append(i)\n else: r.append(-1)\n return r", (0,), (5,), (12,))
t("def f(a,b,c): return [list(range(a,b)), list(range(b,a,-1)), list(range(a,b,c)), list(range(b,a,-c))]", (0, 5, 2), (3, 3, 1), (-4, 6, 3))
t("def f(s):\n try: return int(s)\n except ValueError: return -1", ("12",), ("x",), ("",), ("-5",), (" 7 ",))
t("def f(x,i):\n try: return x[i]\n except IndexError: return 99", ([1, 2], 0), ([1, 2], -1), ([1, 2], 2), ([1, 2], -3))
t("def f(d,k):\n try:\n  v=d[k]\n  v+=1\n except KeyError: v=0\n else: v*=2\n return v", ({"a": 1}, "a"), ({"a": 1}, "b"))
t("def f(a,b):\n try: return a//b\n except ZeroDivisionError: return 0", (6, 4), (1, 0))
t("def f(n):\n def g(k):\n  if k<0: raise ValueError\n  return k*2\n try: return g(n)+g(n-1)\n except ValueError: return -1", (3,), (0,), (-1,))
t("def f(n):\n c=0\n def g(k):\n  nonlocal c\n  c+=1\n  return 1 if k<2 else g(k-1)+g(k-2)\n r=g(n)\n return r,c", (1,), (5,), (10,))
t("def f(s):\n i=0\n def e():\n  nonlocal i\n  v=t()\n  while i<len(s) and s[i] in '+-':\n   o=s[i];i+=1\n   w=t()\n   v=v+w if o=='+' else v-w\n  return v\n def t():\n  nonlocal i\n  if s[i]=='(':\n   i+=1;v=e();i+=1;return v\n  j=i\n  while i<len(s) and s[i].isdigit(): i+=1\n  return int(s[j:i])\n return e()", ("1+2",), ("10-(3-2)+4",), ("7",))
t("def f(x):\n r=[]\n def walk(l,d):\n  for v in l:\n   r.append((v,d))\n   if v>1: walk([v-1],d+1)\n walk(x,0)\n return r", ([2, 1],), ([3],))
t("def f(x):\n s=[]\n for c in x:\n  if c in '([{': s.append(c)\n  elif not s or {'(':')','[':']','{':'}'}[s.pop()]!=c: return False\n return not s", ("([]{})",), ("(]",), ("((",), (")",))
t("def f(m):\n return [list(r) for r in zip(*m)] if m else []", ) if False else None
t("def f(m):\n return [[r[i] for r in m] for i in range(len(m[0]))]", ([[1, 2], [3, 4], [5, 6]],))
t("def f(n):\n g=[[0]*n for _ in range(n)]\n for i in range(n):\n  for j in range(n): g[i][j]=i*j\n g[0][n-1]+=7\n return g", (1,), (3,))
t("def f(x):\n x=x[:]\n for i in range(len(x)):\n  for j in range(len(x)-1-i):\n   if x[j]>x[j+1]: x[j],x[j+1]=x[j+1],x[j]\n return x", ([3, 1, 2],), ([],))
t("def f(x):\n x=list(x)\n x.insert(1,9); x.append(4); a=x.pop(0); x.remove(9); x.extend([1,2]); x.reverse(); del x[0]\n return x,a,x.index(4),x.count(1)", ([3, 5],), ([1, 1, 1],))
t("def f(a,b):\n a,b=set(a),set(b)\n return sorted(a|b),sorted(a&b),sorted(a-b),sorted(a^b),a<=b,a==b,len(a),1 in a", ([1, 2], [2, 3]), ([], []), ([1], [1, 2]))
t("import heapq\ndef f(x):\n h=[]\n for v in x: heapq.heappush(h,v)\n r=[]\n while h: r.append(heapq.heappop(h))\n return r", ([3, 1, 2, 3, 0],), ([],))
t("from collections import deque\ndef f(n):\n q=deque([(0,'a')]);r=[]\n while q:\n  d,s=q.popleft(); r.append(s)\n  if d<n: q.append((d+1,s+'l')); q.append((d+1,s+'r'))\n return r", (0,), (2,))
t("def f(a,b): return (a<b, a<=b, a>b, a>=b, a==b)", ("a", "b"), ("ab", "a"), ("", ""))
t("def f(a,b): return (a<b, a<=b, a>b, a>=b, a==b)", ([1, 2], [1, 3]), ([1], [1, 0]))
t("def f(a,b): return (a<b, a<=b, a>b, a>=b, a==b)", ((1, "x"), (1, "y")))
t("def f(s): return [ord(c) for c in s], ''.join(chr(ord(c)+1) for c in s), ','.join(sorted(s))", ("abc",), ("",))
t("def f(a,b,c): return (a<b<c, a and b, a or b, not a, a if b else c, a<b or b<c, a==b!=c)", (1, 2, 3), (0, 2, 1), (3, 0, 0), (2, 2, 2))
t("def f(s): a,*b=s.split(); *c,d=s.split(); return a,b,c,d", ("x y z",), ("x",))
t("def f(p):\n (a,b),c=p\n return c,b,a", (((1, 2), "z"),))
t("def f(x):\n for i,(a,b) in enumerate(x):\n  if a==b: return i\n return -1", ([(1, 2), (3, 3)],), ([],))
t("def f(a,b): return [x+y for x,y in zip(a,b)], [x for l in (a,b) for x in l if x>1], list(reversed(a)), list(zip(a,b))", ([1, 2], [3, 4, 5]), ([], [1]))
t("def f(d): return sorted(d), sorted(d.values()), sum(d.values()), max(d,key=lambda k:d[k]), len(d), 'a' in d, {v:k for k,v in d.items()}", ({"a": 1, "b": 5},), ({"q": 3},))
t("def f(d,k):\n d=dict(d)\n a=d.pop(k,-1); d.update({'z':1}); \n if 'a' in d: del d['a']\n return a,sorted(d.items())", ({"a": 1, "b": 5}, "b"), ({"a": 3}, "x"))
t("def f(n):\n memo={}\n def g(i,j):\n  if (i,j) in memo: return memo[i,j]\n  r=1 if i==0 or j==0 else g(i-1,j)+g(i,j-1)\n  memo[i,j]=r\n  return r\n return g(n,n)", (0,), (6,))
t("def f(s):\n s=s.strip()\n n=0\n for c in s:\n  if c=='a': n+=1\n  elif c=='b': n-=1\n  else: pass\n return n", ("aab",), (" zb",))
t("def f(s,n):\n x=s.split(',')\n n=str(n)\n return x+[n]", ("a,b", 3))
t("def f(c):\n o,*p=c.split()\n k,n=p\n n=int(n)\n if o=='neg': n=-n\n return k,n+1", ("pos a 3",), ("neg b 4",))
t("def f(a):\n import heapq\n heapq.heapify(a)\n return heapq.heappop(a)", ([3, 1, 2],))
t("def f(x):\n t=[0]*3\n t[0],t[-1]=x,x+1\n a=b=t[0]\n b+=1\n return t,a,b", (4,))
t("def f(x):\n def h(v,k=2): return v*k\n return h(x)+h(x,3)+h(x,k=4)", (4,))
t("def f(s):\n r=''\n i=0\n while i<len(s):\n  j=i\n  while j<len(s) and s[j]==s[i]: j+=1\n  r+=s[i]+str(j-i)\n  i=j\n return r", ("aaabcc",), ("",))
t("def f(x):\n seen=set();r=[]\n for v in x:\n  if v not in seen: seen.add(v); r.append(v)\n return r", ([3, 1, 3, 2, 1],))
t("def f(x,k):\n lo,hi=0,len(x)\n while lo<hi:\n  m=(lo+hi)//2\n  if x[m]<k: lo=m+1\n  else: hi=m\n return lo", ([1, 3, 5, 7], 4), ([1, 3, 5, 7], 9), ([], 1))
t("def f(w,x):\n d=[[0]*(len(x)+1) for _ in range(len(w)+1)]\n for i in range(len(w)+1):\n  for j in range(len(x)+1):\n   if not i or not j: d[i][j]=i+j\n   else: d[i][j]=min(d[i-1][j]+1,d[i][j-1]+1,d[i-1][j-1]+(w[i-1]!=x[j-1]))\n return d[-1][-1]", ("kitten", "sitting"), ("", "a"))
t("def f(op,a,b):\n return {'+':a+b,'-':a-b,'*':a*b}[op]", ("+", 1, 2), ("*", 3, 4))
t("def f(op,a,b):\n t={'+':lambda x,y:x+y,'-':lambda x,y:x-y}\n return t[op](a,b)", ) if False else None
t("def f(x):\n while True:\n  if x%7==0: return x\n  x+=1", (1,), (7,))
t("def f(l):\n o=[]\n for s in l:\n  if s=='': continue\n  if s[0]=='#':\n   n=len(s)-len(s.lstrip('#'))\n   o.append((n,s[n:].strip()))\n return o", (["# a", "", "## b c", "x"],))
t("def f(x):\n x=sorted(x)\n out=[]\n for a,b in x:\n  if out and a<=out[-1][1]: out[-1]=(out[-1][0],max(out[-1][1],b))\n  else: out.append((a,b))\n return out", ([(1, 3), (2, 6), (8, 10)],), ([],))
t("def f(g,s):\n d={s:0};q=[s]\n for u in q:\n  for v in g.get(u,[]):\n   if v not in d: d[v]=d[u]+1; q.append(v)\n return sorted(d.items())", ({"a": ["b", "c"], "b": ["d"]}, "a"))
t("def f(x):\n assert x>0\n return x", (3,))
t("X=5\nY=[1,2]\ndef gg(a): return a+X\ndef f(a): return gg(a)+Y[1]", (1,))
t("def f(q):\n r=[]\n for u in q:\n  q=q[1:]\n  r.append((u,len(q)))\n return r", ([1, 2, 3],))
t("def f(s):\n t=0\n for w in s.split():\n  w=len(w)\n  if w>2: continue\n  t+=w\n w=str(t)\n return w+'!'", ("a bbb cc",), ("",))
t("def f(s):\n x=s\n if len(s)>1: x=s[1:]\n y=x\n x=len(x)\n while x>3: x-=2\n return y,x", ("a",), ("abcdefgh",))
t("def f(x):\n try:\n  v=x[0]\n  x=str(v)\n  v=int(x[1])\n except IndexError: return 'none'\n return x+'/'+str(v)", ([],), ([5],), ([57],))
t("def f(a):\n b=a>1\n return b+1, b*3, sum(v>1 for v in [1,2,3]), int(b), str(b)", (0,), (5,))
t("def f(s): return s.encode()[0], bytes([1,2]) if False else 0", ) if False else None
t("def f(a, b):\n r = []\n i = j = 0\n while i < len(a) or j < len(b):\n  if j == len(b) or i < len(a) and a[i] <= b[j]:\n   r.append(a[i]); i += 1\n  else:\n   r.append(b[j]); j += 1\n return r", ([1, 4], [2, 3, 9]), ([], [1]))
t("def f(x):\n last=None\n r=[]\n for v in x:\n  if v!=last: r.append(v)\n  last=v\n return r, last is None", ([1, 1, 2, 1],), ([],))
t("def f(d,k):\n v=d.get(k)\n if v is None: return -1\n return v*2", ({"a": 3, "z": 0}, "a"), ({"a": 3}, "b"))
t("def f(d,k):\n v=d.get(k)\n if not v: return -1\n return v+1", ({"a": 3, "z": 0}, "a"), ({"a": 3, "z": 0}, "z"), ({"a": 3}, "b"))
t("def f(t):\n p=0\n def pk(): return t[p] if p<len(t) else None\n r=[]\n while pk() is not None:\n  r.append(pk()+'!');p+=1\n return r" .replace(" r=[]\n while", " r=[]\n while").replace("p<len(t) else None\n", "p<len(t) else None\n"), (["a", "b"],), ([],))
t("def f(x):\n d={}\n for k in x: d[k]=d.get(k,0)+1\n return list(d), list(d.items()), [k for k in d if d[k]>1], list(d.values())", (["b", "a", "b", "c"],), ([],))
t("def f(x):\n d={}\n for k in x: d[k]=len(k)\n if 'q' in d: del d['q']\n d['q']=0\n v=d.pop('zz',None)\n return list(d), next(iter(d)), len(d), v", (["zz", "q", "abc"],), (["b"],))
t("def f(x):\n d={}\n for i,k in enumerate(x): d[k]=i\n return d", (["b", "a", "b"],), ([],))
t("def f(x):\n d={}\n for i,k in enumerate(x): d[k]=i\n for k in d: pass\n return d, [d]", (["b", "a", "b"],), ([],))
t("def f(d): return max(d,key=lambda k:d[k]), sorted(d,key=lambda k:-d[k]), [k+str(v) for k,v in d.items()]", ({"z": 1, "a": 1, "b": 0},))
t("def f(a,b):\n x=a or b\n y=a and b\n return x,y", (0, 3), (2, 0), (2, 5))
t("def f(x):\n def g(v,w=None):\n  if w is None: w=v\n  return v*w\n return g(x),g(x,2)", (3,))
t("def f(x):\n t=[None]*len(x)\n for i,v in enumerate(x):\n  if v>1: t[i]=v\n return [v if v is not None else 0 for v in t], t.count(None)", ([1, 2, 3],))
# Shared references, mixed types and recursive data: these need the dynamic runtime.
t("def f(x):\n t={}\n for n in x:\n  v=t.setdefault(n,[0,0]); v[0]+=1; v[1]+=len(n)\n return t", (["a", "bb", "a"],))
t("def f(x):\n d={}\n for k,p in x:\n  if k not in d: d[k]=[p,p,k]\n  else:\n   e=d[k]; e[0]+=p\n   if p>e[1]: e[1]=p; e[2]=k+'!'\n return d", ([("a", 1), ("b", 2), ("a", 5)],))
t("def f(n):\n g=[[0]*n for _ in range(n)]\n for r in g: r[0]=1\n h=g[0]; h[n-1]=9\n return g", (3,))
t("def f(n):\n r=[[0]*n]*n\n r[0][0]=5\n return r", (2,))
t("def f(x):\n out=[];cur=[]\n for v in x:\n  if not cur: out.append(cur)\n  cur.append(v)\n  if len(cur)==2: cur=[]\n return out", ([1, 2, 3, 4, 5],))
t("def f(x):\n out=[];cur=[]\n for v in x:\n  cur.append(v)\n  if v%2: out.append(cur); cur=[]\n if cur: out.append(cur)\n return out", ([1, 2, 3, 4, 6],))
t("def f(ws):\n t={}\n for w in ws:\n  n=t\n  for c in w: n=n.setdefault(c,{})\n  n['$']=w\n def go(n):\n  r=[]\n  for k in sorted(n):\n   if k=='$': r.append(n[k])\n   else: r+=go(n[k])\n  return r\n return go(t)", (["tea", "ten", "a"],), ([],))
t("def f(s):\n root=[];st=[root]\n for c in s:\n  if c=='(': n=[]; st[-1].append(n); st.append(n)\n  elif c==')': st.pop()\n  else: st[-1].append(c)\n return str(root)", ("a(b(c)d)e",), ("",))
t("def f(x):\n def add(l,v): l.append(v)\n r=[]\n for v in x: add(r,v)\n return r", ([1, 2],))
t("def f(x):\n def swap(a,i,j): a[i],a[j]=a[j],a[i]\n def sort(a,l,h):\n  if l>=h: return\n  p=a[h];i=l\n  for j in range(l,h):\n   if a[j]<p: swap(a,i,j); i+=1\n  swap(a,i,h); sort(a,l,i-1); sort(a,i+1,h)\n sort(x,0,len(x)-1)\n return x", ([3, 1, 2, 5, 4, 1],), ([],))
t("def f(x):\n r=[]\n for v in x:\n  if isinstance(v,int): r.append(v+1)\n  elif isinstance(v,str): r.append(v.upper())\n  else: r.append(None)\n return str(r)", ([1, "a", None, "it's"],))
t("def f(s):\n try: v=int(s)\n except ValueError: v=s\n return v if isinstance(v,str) else v*2", ("4",), ("x",))
t("def f(n):\n a=[1,2];b=a;b.append(n);c=a[:];c.append(0)\n return a,b,c,a is b", (3,))
t("def f(n):\n q=[n]\n for v in q:\n  if v>0: q.append(v-1)\n return q", (3,))
t("def f(d):\n for k,v in d.items(): v.sort()\n for v in d.values(): v.append(0)\n return d", ({"a": [2, 1], "b": []},))
t("import copy\ndef f(g):\n h=copy.deepcopy(g);h[0][0]=9\n k=list(g);k[0]=[7]\n return g,h,k", ([[1, 2], [3]],))
t("def f(a,b):\n best=None\n for x in (a,b):\n  if best is None or sum(x)>sum(best): best=x\n best.append(1)\n return best,a,b", ([1], [2, 3]))
t("def f(x):\n s={1,2};u=s;u|=set(x);d={'a':1};e=d;e.update(b=2)\n return sorted(s),d,len(u)", ([5],))
t("def f(j):\n def g(v):\n  if isinstance(v,dict): return '{'+','.join(k+':'+g(v[k]) for k in sorted(v))+'}'\n  if isinstance(v,list): return '['+','.join(map(g,v))+']'\n  return repr(v)\n return g({'b':[1,'x',[True,None]],'a':{'z':j}})", (3,))
# Everyday library and syntax.
t("import re\ndef f(s): return re.findall(r'\\d+|[a-z]+|\\S',s), re.sub(r'(\\w)(\\w)',r'\\2\\1',s), re.split(r'[,;]\\s*',s), [m.start() for m in re.finditer('a',s)]", ("ab12, a;c-3",), ("",))
t("import re\ndef f(s):\n m=re.match(r'(?P<k>\\w+)(?:=(\\d+))?$',s)\n if not m: return None if s else 'e'\n return m.group('k')+'/'+str(m.group(2))", ("ab=12",), ("x",), ("",))
t("import re\ndef f(s): return [m.groups() for m in re.finditer(r'(a)|(b+)',s)], re.sub(r'\\d+',lambda m:str(int(m.group())*2),s), bool(re.fullmatch('[ab]*',s)), re.findall(r'(a)(b)?',s)", ("abb7a",), ("ba",))
t("import re\nP=re.compile(r'\\s*(?:(\\d+)|(.))')\ndef f(s):\n r=[]\n for n,o in P.findall(s): r.append(n or o)\n return r", (" 12 + 3*(4)",), ("",))
t("def f(x):\n match x:\n  case 0: return 'zero'\n  case 1|2: return 'few'\n  case n if n<0: return 'neg'\n  case _: return 'many'", (0,), (2,), (-4,), (9,))
t("def f(s):\n match s.split():\n  case ['go',d]: return 'go '+d\n  case ['put',k,*v]: return k+str(len(v))\n  case [x]: return x\n  case _: return '?'", ("go n",), ("put a b c",), ("look",), ("",), ("a b",))
t("def f(n):\n def g():\n  for i in range(n):\n   if i%2: yield i\n  yield -1\n return list(g()), sum(g())", (5,), (0,))
t("from functools import lru_cache\ndef f(n):\n @lru_cache(None)\n def fib(k): return k if k<2 else fib(k-1)+fib(k-2)\n return fib(n)", (60,))
t("import itertools\ndef f(x): return list(itertools.combinations(x,2)), list(itertools.permutations(x)), [a+b for a,b in itertools.product(x,x)], list(itertools.chain(x,[9])), list(itertools.accumulate(x))", ([1, 2, 3],))
t("from itertools import groupby\ndef f(s): return ''.join(f'{len(list(g))}{k}' for k,g in groupby(s)), [k for k,g in groupby(sorted(s))]", ("aabccc",), ("",))
t("def f(x): return list(zip(*x)), [list(r) for r in zip(*x)], [sum(c) for c in zip(*x)]", ([[1, 2], [3, 4]],))
t("def f(a,b): return '%s-%3d|%-4s|%05d%%' % (a,b,a,b), '{} {:>4} {n}'.format(a,b,n=b), f'{a!r}{b:{b}}'", ("xy", 7))
t("def f(x):\n x[1:3]=[9];y=x[:];del y[0];y[:0]=[4,4]\n return x,y,[*x,*y],(*x,1)", ([1, 2, 3, 4],))
t("from collections import OrderedDict\ndef f(x):\n d=OrderedDict()\n for k in x:\n  d[k]=1\n  d.move_to_end(k)\n  if len(d)>2: d.popitem(last=False)\n return list(d)", (["a", "b", "a", "c", "d"],))
t("from collections import defaultdict\ndef f(x):\n d=defaultdict(lambda:[0,0])\n for i,k in enumerate(x): d[k][0]+=1; d[k][1]=i\n e=defaultdict(lambda:defaultdict(int))\n for k in x: e[k]['n']+=2\n return d['a'],len(d),e['a']['n']", (["a", "b", "a"],), ([],))
t("def f(d,k):\n try: d[k]+=1\n except KeyError: return -1\n return d[k]", ({"a": 1}, "a"), ({"a": 1}, "b"))
t("class Bad(ValueError): pass\ndef f(n):\n try:\n  if n<0: raise Bad('no')\n  return 10//n\n except (Bad,ZeroDivisionError) as e: return -1", (2,), (0,), (-1,))
t("OPS={'+':lambda a,b:a+b,'*':lambda a,b:a*b}\ndef f(o,a,b): return OPS[o](a,b) if o in OPS else None", ("+", 2, 3), ("*", 2, 3))
t("def f(x,r):\n key=lambda v:(-v%3,v)\n return sorted(x,key=key,reverse=r),sorted(x,reverse=not r),max(x,key=key)", ([1, 2, 3, 4], True), ([4, 3, 9], False))
t("def f(s): return s.title(), s.capitalize(), s.rsplit('.',1), s.rpartition('.'), int('ff',16), bin(5), hex(255), s.split('.',1)", ("ab cd.e.f",), ("",))
t("import bisect\ndef f(x,v):\n i=bisect.bisect_left(x,v); j=bisect.bisect(x,v); bisect.insort(x,v)\n return i,j,x", ([1, 3, 3, 5], 3), ([], 1))
t("import math\ndef f(a,b): return math.gcd(a,b), math.isqrt(a), a if a<math.inf else 0, min(math.inf,b)", (12, 18), (0, 5))
t("from functools import reduce\ndef f(x): return reduce(lambda a,b:a*b,x,1), reduce(max,x) if x else None", ([3, 4],), ([],))
t("def f(x):\n s=set();s.update(x,[7]);return sorted(s.union([1],[2])), sorted(set().union(*[[1],x])), {**{'a':1},'b':2}, {*x,1}=={1}", ([1],), ([2],))
t("N=3\nW={'a':1}\ndef f(k): return W.get(k,N), [N]*2, k in W", ("a",), ("b",))
t("def f(n):\n i=0\n while (m:=n-i)>2: i+=1\n return i,m", (5,), (1,))
t("def f(s):\n it=iter(s);a=next(it,'-');b=next(it,'-')\n return a+b,type(a)==str", ("xyz",), ("",))
# Forms met in stored model answers after the first corpus, and their neighbours.
t("def f(h):\n g={k:set(v) for k,v in h.items()}\n l=[];v=set()\n while r:=sorted(k for k in g.keys()-v if g[k]<=v):\n  l+=[r];v.update(r)\n return l,sorted(g.keys()-v),sorted(g.keys()&{'a'}),g.keys()=={'a','b','c'}", ({"a": ["b"], "b": [], "c": ["c"]},))
t("def f(c):\n v={};q=['a']\n for k in q:\n  try:v[k]=1+v['z']\n  except KeyError:v[k]=None\n  if len(q)<4:q+=[k+'b']\n return len(v),q", (1,))
t("def f(n):\n q=[n];s=0\n for x in q:\n  s+=x\n  if x>1:q+=[x//2,x-2]\n return s,len(q)", (9,), (1,))
t("def f(n):\n t=[1,2,3]\n return '%d. %s %d %d:%d'%(n,'x',*t),'%s-%s'%tuple('ab'),'%5d|%-5s|%05d|%%'%(n,'q',7)", (3,))
t("def f(s): return s.split(None,1),s.split(None,2),s.split(maxsplit=1),s.rsplit(None,1),s.rsplit(maxsplit=2),s.split(None),s.split(sep=' ',maxsplit=1)", ("a  b c d",), ("  a b ",), ("",))
t("def f(s):\n a=set(s);a.difference_update('a');b=set(s);b.intersection_update(['a','c']);c={1};c.symmetric_difference_update({1,2})\n return sorted(a),sorted(b),sorted(c)", ("abc",))
t("def f(n): return (lambda a,b:a*b+n)(n,2),(lambda:n)()", (3,))
t("def f(xs):\n lo,hi=0,len(xs)\n while lo<hi:\n  m=(lo+hi)//2\n  if xs[m]<5:lo=m+1\n  else:hi=m\n return lo", ([1, 4, 5, 9],), ([],))
t("def f(s):\n st=[]\n for c in s:\n  if c in '([{':st.append(c)\n  elif not st or '([{'.index(st.pop())!=')]}'.index(c):return False\n return not st", ("([])",), ("(]",), ("(",))
t("def f(n): return f'{n:b}',f'{n:x}',f'{n:08b}',f'{n:,}',f'{n:+d}',f'{n:>6}',f'{n:X}',format(n,'b'),format(n,'>5'),f'{n:o}'", (10,), (1234567,), (0,))
t("def f(n): return bin(n),hex(n),oct(n),int('ff',16),int('101',2),divmod(n,7),abs(-n),pow(n,3),pow(n,3,7),n**2", (10,), (255,))
t("def f(xs):\n a,*b=xs\n *c,d=xs\n (e,g),h=(xs[0],xs[1]),xs[2]\n return a,b,c,d,e,g,h", ([1, 2, 3, 4],))
t("def f(s):\n r=''\n for i,(a,b) in enumerate(zip(s,s[1:]),1):\n  r+=str(i)+a+b if a!=b else '='\n return r", ("aabc",))
t("def f(d):\n for k in sorted(d,key=d.get,reverse=True):\n  if d[k]>1:return k\n return None", ({"a": 1, "b": 3},), ({"a": 1},))
t("def f(xs):\n from collections import Counter\n c=Counter(xs);c.update(['a']);c['z']-=1\n return c.most_common(1),sum(c.values()),c['q'],sorted(c.items())", (["a", "b", "a"],))
t("def f(t):\n def go(n):\n  if n is None:return 0\n  v,l,r=n\n  return v+go(l)+go(r)\n return go(t)", ((1, (2, None, None), (3, None, None)),))
t("def f(m):\n h,w=len(m),len(m[0]);seen=set();q=[(0,0,0)]\n while q:\n  d,y,x=q.pop(0)\n  if (y,x)==(h-1,w-1):return d\n  if (y,x) in seen:continue\n  seen.add((y,x))\n  for dy,dx in((0,1),(1,0),(0,-1),(-1,0)):\n   Y,X=y+dy,x+dx\n   if 0<=Y<h and 0<=X<w and m[Y][X]!='#':q.append((d+1,Y,X))\n return -1", (["..#", "#..", "#.."],), ([".#", "#."],))
t("def f(s):\n import re\n return re.split(r'\\s*,\\s*',s),re.split('(-)','a-b'),[t or n for t,n in re.findall(r'([a-z]+)|(\\d+)',s)],re.sub('b+','<\\\\g<0>>',s),re.sub(r'(\\w),',r'\\1;',s)", ("a , bb,3",))
t("def f(s):\n import re\n o=[]\n for m in re.finditer(r'(?P<n>\\d+)|(?P<o>[-+*])',s):\n  o.append((m.lastgroup,m.group(),m.start(),m.end()))\n return o", ("12+3",))
t("class E(Exception):pass\ndef f(x):\n def g(n):\n  if n<0:raise E('neg')\n  if n==0:raise ValueError('zero')\n  return 10//n\n try:return g(x)\n except E:return -1\n except ValueError:return -2", (5,), (-1,), (0,))
t("def f(x):\n try:\n  r=int(x)\n except ValueError:\n  return 'bad'\n else:\n  r+=1\n finally:\n  pass\n return str(r)", ("4",), ("x",))
t("def f(xs):\n from itertools import groupby,chain,product,combinations,accumulate,zip_longest\n return [(k,len(list(g))) for k,g in groupby(xs)],list(chain(*[xs,xs])),list(product([1,2],[3])),list(combinations(xs,2)),list(accumulate(xs)),list(zip_longest(xs,[1],fillvalue=0))", ([1, 1, 2],))
t("def f(xs):\n from functools import reduce\n return reduce(lambda a,b:a*b,xs,1),reduce(lambda a,b:a+b,xs)", ([1, 2, 3],))
t("def f(n):\n import heapq\n h=[(3,'c'),(1,'a')];heapq.heapify(h);heapq.heappush(h,(n,'b'))\n return [heapq.heappop(h) for _ in range(len(h))],heapq.nsmallest(2,[3,1,2]),heapq.nlargest(1,[3,1,2])", (2,))
t("def f(s): return s.translate(str.maketrans('ab','xy')),s.count('a'),s.index('b'),s.find('q'),s.swapcase(),s.zfill(6),s.center(7,'*'),s.casefold(),ord(s[0])-97,chr(98)", ("abA",))
t("def f(xs): return sorted(xs,key=lambda p:(-p[1],p[0])),max(xs,key=lambda p:p[1]),min(xs)[0],sum(b for _,b in xs),any(b>2 for a,b in xs),all(xs),max((b for a,b in xs),default=0)", ([("a", 1), ("b", 3), ("c", 3)],))
t("def f(a):\n b=[r[:] for r in a];b[0][0]=9;c=[list(r) for r in zip(*a)];d=[x for r in a for x in r if x%2];e=list(map(list,zip(*a[::-1])))\n return a,b,c,d,e", ([[1, 2], [3, 4]],))
t("def f(n):\n x=y=0;a=b=[];a.append(n);x+=1\n return x,y,b", (4,))
t("def f(d):\n e=dict(d);e['n']=1;g={**d,'m':2};h=d|{'k':3};e.pop('zz',None);del e['a']\n return d,e,g,h,list(d),'a' in d,len(h),dict(zip('ab',[1,2])),dict(sorted(h.items(),reverse=True)),{v:k for k,v in d.items()}", ({"a": 5},))
t("def f(xs):\n d={}\n for k,v in xs:d.setdefault(k,[]).append(v)\n for k,v in d.items():v.sort()\n return d,[k for k,v in d.items() if len(v)>1]", ([["a", 2], ["b", 1], ["a", 1]],))
t("def f(s):\n i=0;o=[]\n def peek():return s[i] if i<len(s) else ''\n def num():\n  nonlocal i\n  j=i\n  while peek().isdigit():i+=1\n  return int(s[j:i])\n while i<len(s):\n  if peek().isdigit():o.append(num())\n  else:i+=1\n return o", ("12+3,45",))
t("def f(s):\n toks=s.split();pos=[0]\n def nxt():\n  pos[0]+=1\n  return toks[pos[0]-1]\n def ex():\n  t=nxt()\n  if t=='(':\n   r=[]\n   while toks[pos[0]]!=')':r.append(ex())\n   nxt();return r\n  return t\n return ex()", ("( a ( b c ) )",))
t("def f(n):\n class_=1\n if n>5 and not n%2 or n==1:return 'A'\n elif 2<=n<4:return 'B'\n return 'C' if n!=4 else 'D'", (6,), (1,), (3,), (4,), (7,))
t("def f(xs):\n while True:\n  for i in range(len(xs)-1):\n   if xs[i]>xs[i+1]:xs[i],xs[i+1]=xs[i+1],xs[i];break\n  else:return xs", ([3, 1, 2],))
t("def f(w):\n r=[]\n for i in range(0,len(w),3):r.append(w[i:i+3])\n return r,w[::-1],w[-2:],w[:-1],w[1::2],r[-1][0]", ("abcdefg",))
t("def f(s):\n b=s.encode();h=0\n for c in b:h=(h*31+c)&0xffffffff\n return h,h>>3,h^5,~h,h%1000,b[0],len(b)", ("hello",))
t("from dataclasses import dataclass\ndef f(xs):\n from collections import deque\n q=deque(xs);q.append(9);q.rotate(1);q.rotate(-2)\n return list(q)", ([1, 2, 3],))
t("def f(xs):\n s=sum(x*x for x in xs);t=[*xs,s];u={*xs};a=(1,)+tuple(xs)\n return t,sorted(u),a,(*xs,1),[0]*3+[1],max(3,*xs)", ([1, 2, 2],))
t("def f(s): return ' '.join(w.capitalize() for w in s.split('_')),'\\n'.join(f'{i}: {l!r}' for i,l in enumerate(s.splitlines())),repr(s),str([1,'a',(2,),{'k':None},True]),'a' 'b'", ("ab_c",), ("it's",))
t("def f(n):\n t=[[0]*(n+1) for _ in range(n+1)]\n for i in range(n+1):\n  t[i][0]=1\n  for j in range(1,i+1):t[i][j]=t[i-1][j-1]+t[i-1][j]\n return t[n]", (4,))
t("def f(a,b):\n m,n=len(a),len(b);p=list(range(n+1))\n for i in range(1,m+1):\n  c=[i]+[0]*n\n  for j in range(1,n+1):c[j]=min(p[j]+1,c[j-1]+1,p[j-1]+(a[i-1]!=b[j-1]))\n  p=c\n return p[n]", ("kitten", "sitting"))
t("def f(k,cap=2,*,sep='-'):return sep.join([k]*cap)\n", ("a",))
t("X={'a':1}\nY=[1,2]\ndef g(k,m=X):return m.get(k,0)\ndef f(k):\n assert k,'empty'\n return g(k),Y[-1],g('b')", ("a",))
# Exceptions carry a kind and a value.
t("class VMError(Exception):\n def __init__(self,m,pc=0):super().__init__(m)\nclass Halt(VMError):pass\ndef f(p):\n def step(i):\n  if p[i]=='h':raise Halt('done at '+str(i))\n  if p[i]=='x':raise VMError(f'bad op {p[i]}')\n  return int(p[i])\n s=0\n try:\n  for i in range(9):s+=step(i)\n except Halt as e:return s,str(e)\n except VMError as e:return -1,f'error: {e}'\n except (ValueError,IndexError):return -2,'index'\n return s,'ok'", (["1", "2", "h"],), (["1", "x"],), (["1"],), (["1", "q"],))
t("def f(x):\n try:\n  try:return {'a':1}[x]\n  except ValueError:return -1\n except KeyError:return -2", ("a",), ("b",))
t("def f(xs):\n o=[]\n for x in xs:\n  try:o.append(10//int(x))\n  except ZeroDivisionError:o.append('zero')\n  except ValueError:o.append('bad')\n  finally:o.append('.')\n return o", (["2", "0", "q"],))
t("def f(x):\n log=[]\n def g():\n  try:\n   if x>0:return 'r'\n   if x<0:raise RuntimeError('neg')\n   log.append('body')\n  finally:\n   log.append('fin')\n  return 'end'\n try:v=g()\n except Exception as e:v=type(e).__name__+':'+str(e)\n return v,log", (1,), (0,), (-1,))
t("def f(x):\n def g(v):\n  if v>2:raise KeyError(v)\n  if v>1:raise ValueError('v',)\n  return v\n try:return g(x)\n except LookupError as e:return str(e),e.args[0]\n except ValueError as e:return repr(str(e)),e.args", (1,), (2,), (3,))
t("def f(x):\n try:\n  try:raise ValueError('a'+x)\n  except ValueError as e:raise RuntimeError(f'wrapped {e}') from e\n except RuntimeError as e:\n  return str(e)", ("b",))
t("def f(x):\n def g():\n  try:return int(x)\n  except ValueError:\n   if x=='n':raise\n   return 0\n try:return g()\n except ValueError:return 'again'", ("4",), ("n",), ("z",))
t("def f(xs):\n r=[]\n for i in range(6):\n  try:\n   if i==0:r.append(xs[10])\n   if i==1:r.append(xs.index(99))\n   if i==2:r.append(min([v for v in xs if v>50]))\n   if i==3:a,b=xs;r.append(a+b)\n   if i==4:r.append({1:2}[xs[0]+7])\n   if i==5:assert not xs,'empty'\n  except IndexError:r.append('I')\n  except KeyError:r.append('K')\n  except ValueError:r.append('V')\n  except AssertionError:r.append('A')\n return r", ([1, 2, 3],))
t("def f(s):\n for w in s.split():\n  try:n=int(w,16)\n  except ValueError:continue\n  else:\n   if n>9:break\n else:return 'none',0\n return w,n", ("zz 5 ff",), ("q",))
t("def f(x):\n try:v=[1,2].pop(x)\n except IndexError:v=-1\n try:w=chr(-5) if x==9 else [].pop()\n except (IndexError,ValueError):w='e'\n try:u=next(iter([]))\n except StopIteration:u='s'\n try:{1}.remove(3)\n except KeyError:u+='k'\n try:'abc'.index('z')\n except ValueError:u+='v'\n try:q=1+(None if x else 2)\n except TypeError:q=0\n return v,w,u,q", (0,), (9,))
t("def f(l):\n def push(v):\n  l.append(v)\n  if v>1:raise ValueError\n n=0\n for v in (1,2,3):\n  try:push(v)\n  except ValueError:n+=1\n return l,n", ([],))
t("def f(d):\n o=[];q=[]\n for k in 'abc':\n  o+=d.get(k,())\n  for x in d.get(k,()):q.append((x,()))\n return o,q,(),len(()),()==(),not ()", ({"a": [1], "c": [2, 3]},))
t("def f(xs):\n m={(): 0};t=()\n for x in xs:t+=(x,);m[t]=x\n return t,m[(1,)],m[()]", ([1, 2],))
t("def f(s):\n t=list(s);p=[0]\n def pk():return t[p[0]] if p[0]<len(t) else None\n n=0;k={'+':1};l=['-','*'];u={'/'}\n for i in range(len(t)+1):\n  p[0]=i\n  if pk() in('+','-'):n+=1\n  if pk() in k:n+=10\n  if pk() in l:n+=100\n  if pk() in u:n+=1000\n  if pk() not in '*/' if pk() else pk() not in l:n+=10000\n  if pk() in(None,'*'):n+=5\n return n", ("1+-*/",), ("",))
t("def f(d,k):\n x=d.get(k)\n return x==1,x!=1,x is None,x in[1,2],x not in d.values(),(x or 0)+1,x if x is not None else -1,not x,[y for y in[x,3] if y],str(x),f'{x}',{x:1}.get(1),(x,2)==(1,2)", ({"a": 1}, "a"), ({"a": 1}, "b"))
# Running off the end is None.
t("def f(s):\n t=list(s)\n def nx(o):\n  if t and t[-1] in list(o):return t.pop()\n def go():\n  v=int(t.pop())\n  while o:=nx('+-'):v=v+go() if o=='+' else v-go()\n  return v\n return go(),nx('x'),str(nx('y'))", ("1+2-3",))
t("def f(xs,k):\n def find(k):\n  for i,x in enumerate(xs):\n   if x==k:return i\n def deep(n):\n  while True:\n   n+=1\n   if n>3:return n\n def el(n):\n  for x in xs:\n   if x==n:break\n  else:return 'none'\n  return 'some'\n def tr(n):\n  try:return xs[n]\n  except IndexError:pass\n i=find(k)\n return i,-1 if i is None else i+1,deep(0)+1,el(k),tr(k),[find(x) for x in xs]", ([5, 6], 6), ([5, 6], 7), ([5, 6], 0))
# Functions as arguments, and *rest.
t("def f(n):\n k=5\n def ap(g,x): return g(x)+1\n def dbl(x): return x*2\n return ap(dbl,n),ap(lambda x:x*k,n),ap(abs,-n),ap(len,str(n))", (3,), (40,))
t("def group(xs,key):\n d={}\n for x in xs:d.setdefault(key(x),[]).append(x)\n return d\ndef top(xs,key=None,rev=False):\n if key is None:key2=0\n else:key2=1\n return sorted(xs,key=key,reverse=rev)[0],key2\ndef f(xs):\n return group(xs,len),group(xs,lambda s:s[0]),top(xs),top(xs,len,True),top(xs,key=lambda s:s[-1])", (["ab", "b", "abc", "ba"],))
t("def f(s):\n t=list(s)[::-1]\n def bin(ops,sub):\n  v=sub()\n  while t and t[-1] in ops:\n   o=t.pop();w=sub();v=v+w if o=='+' else v*w\n  return v\n def expr():return bin('+',lambda:bin('*',un))\n def un():\n  c=t.pop()\n  if c=='(':\n   v=expr();t.pop();return v\n  return int(c)\n return expr()", ("1+2*3",), ("(1+2)*3+4",))
t("def f(xs):\n def tot(a,*b,c=1):\n  return a+sum(b)*c,len(b)\n def any_of(c,*o):return c in o\n return tot(1),tot(1,2,3),tot(1,*xs,c=2),any_of('a','b','a'),any_of('a')", ([1, 2],), ([],))
t("def fold(fn,xs,z):\n for x in xs:z=fn(z,x)\n return z\ndef comp(g,h,x):return g(h(x))\ndef twice(g,x):return comp(g,g,x)\ndef f(xs):\n return fold(lambda a,b:a*10+b,xs,0),fold(max,xs,0),twice(lambda v:v+[len(v)],xs),comp(str,len,xs)", ([1, 2, 3],), ([],))
t("def walk(t,fn,d=0):\n r=[fn(t[0],d)]\n for c in t[1]:r+=walk(c,fn,d+1)\n return r\ndef f(n):\n t=('a',[('b',[]),('c',[('d',[])])])\n return walk(t,lambda s,d:' '*d*n+s),walk(t,lambda s,d:s+str(d))", (1,), (2,))
# Tables of functions, itemgetter, renamed imports, small modules, computed widths, look behind.
t("import heapq as h\nfrom collections import deque as dq,Counter\nfrom operator import itemgetter\ndef add(a,b):return a+b\ndef mul(a,b):return a*b\nOPS={'+':add,'*':mul,'-':lambda a,b:a-b}\ndef f(o,a,b):\n g=OPS.get(o)\n if g is None:return 'no '+o,sorted(OPS)\n k=OPS[o]\n q=dq([a,b]);q.rotate(1);x=[a,b,0];h.heapify(x)\n return g(a,b),k(b,a),OPS[o](a,a),list(q),x[0],sorted([(2,'a'),(1,'b')],key=itemgetter(0)),max([(2,'a'),(1,'b')],key=itemgetter(1,0)),o in OPS", ("+", 2, 3), ("*", 4, 5), ("-", 9, 4), ("/", 1, 1))
t("T={'a':len}\ndef go(x):return x+1\nD={'g':go}\ndef f(k):\n try:\n  h=D[k]\n  return h(1)\n except KeyError:return 'none'", ("g",), ("z",))
t("import html,textwrap,re\nfrom textwrap import fill as ff,indent\ndef f(s,n):\n return html.escape(s),textwrap.wrap(s,n),ff(s,width=n),indent(s,'> '),textwrap.shorten(s,n+5),re.split(r'(?<!\\\\)\\|',s),re.findall(r'(?<=[a-z])\\d+',s),f'{n:0{n}d}|{n:>{n}}|{n:0{n//2}}'", ("a <b> & 'c' well-known a1 b22 3|x\\|y", 9), ("one two\nthree", 6))
S = [s for s in S if s]


# Functions as values: closures, decorators, defaults, function tables.
t(r'''def f(c):
 if c>1:
  def t(x):return x+1
 else:
  def t(x):return x*10
 return t(5)''', (1,), (2,))
t(r'''def f(c):
 if c>1:t=lambda x:x+1
 else:t=lambda x:x*10
 return t(5)''', (1,), (2,))
t(r'''def twice(g):
 def h(x):return g(g(x))
 return h
@twice
def inc(x):return x+1
def f(c):
 return inc(c)''', (3,))
t(r'''def compose(*fs):
    def go(x):
        for f in fs: x = f(x)
        return x
    return go
def counter():
    n = 0
    def inc(k=1):
        nonlocal n
        n += k
        return n
    return inc
def f(c):
    a, b = counter(), counter()
    a(); a(5); b()
    fs = [lambda x, i=i: x * i for i in range(4)]
    gs = [lambda x: x * i for i in range(4)]
    hs = []
    for i in range(3):
        hs.append(lambda: i + c)
    ops = {'len': len, 'max': max, 'inc': lambda x: x + 1}
    fact = lambda n: 1 if n < 2 else n * fact(n - 1)
    tot = [0]
    def add(x): tot[0] += x
    for x in range(5): add(x)
    k = compose(ops['inc'], fact, str, len)
    args = [3, 4]
    return a(), b(), [g(2) for g in fs], [g(2) for g in gs], [h() for h in hs], ops['len']('abc'), ops['max'](3, c), ops['max']([1, 9]), fact(5), tot, k(c + 3), sorted([3, 1, 2], key=fs[1]), list(map(ops['inc'], [1, 2])), ops['max'](*args), callable(k), (lambda a, b: a - b)(5, c)''', (4,))
t(r'''def rx(pat, s):
    def lit(c): return lambda i, k: i < len(s) and s[i] == c and k(i + 1)
    def seq(a, b): return lambda i, k: a(i, lambda j: b(j, k))
    def alt(a, b): return lambda i, k: a(i, k) or b(i, k)
    def star(a):
        def m(i, k): return k(i) or a(i, lambda j: j > i and m(j, k))
        return m
    p = lambda i, k: k(i)
    for c in pat:
        p = star(p) if c == '*' else seq(p, lit(c))
    q = alt(p, lit('z'))
    return q(0, lambda i: i == len(s))
def f(c):
    return rx('ab*', 'ababab'), rx('ab', 'abab'), rx('a', 'z'), any(rx(p, 'ab') for p in ['b', 'ab'])''', (1,))
t(r'''import functools
REG = {}
def reg(name):
    def deco(fn):
        REG[name] = fn
        return fn
    return deco
@reg('add')
def add(a, b=2): return a + b
@reg('neg')
def neg(a): return -a
def log(fn):
    @functools.wraps(fn)
    def inner(*args): return ('call', fn(*args), len(args))
    return inner
@log
def mix(a, b, c=3): return a * b + c
def tree(n):
    return {'v': n, 'kids': [tree(k) for k in range(n)], 'show': lambda pre='': pre + str(n)}
def f(c):
    @functools.lru_cache(None)
    def fib(n): return n if n < 2 else fib(n - 1) + fib(n - 2)
    def on(ev, cb=None, *more):
        if cb is None: return ev
        return cb(ev), more
    handlers = {}
    for w in ('a', 'b'):
        def h(x, w=w): return w + x
        handlers.setdefault(w, []).append(h)
    try:
        bad = 5
        bad(1)
    except TypeError: r = 'not callable'
    acc = []
    t = tree(2)
    walk = lambda t, fn: [fn(t)] + [y for k in t['kids'] for y in walk(k, fn)]
    state = {'n': 0}
    def bump(by): state['n'] += by; return state['n']
    g = REG['add']
    return REG['add'](c), REG['neg'](c), mix(1, 2), fib(30), on(1), on(2, bump), on(3, bump, 4, 5), [x('z') for w in handlers for x in handlers[w]], r, walk(t, lambda k: k['v']), t['show'](), t['show']('>'), g(1, 1), sum(map(lambda p: p(c), [abs, bump])), add == g, g is not None, state''', (3,))
t(r'''def f(xs):
 return list(map(lambda x:max([3,1,2],key=lambda x:-x)*x,xs)),[[x for x in range(x)] for x in xs]''', ([1, 2],))
t(r'''def on(ev,cb=None,*more):return ev,cb,more
def f(x):return on(x),on(x,2),on(x,2,3)''', (1,))
t(r'''def f(n):
 s="a\x00b\x1b[0m\033[1m\a\b\f\v\101\n\t\177"
 return s,repr(s),len(s),[s],"%r"%s,f"{s!r}"''', (1,))
t(r'''def full(a, b=5, c=None): return a, b, c
def f(xs):
    def p(a, b=2): return a * b
    r = []
    for x in xs:
        try: r.append(p(*x))
        except TypeError: r.append('args')
    return r, [full(*x) for x in xs], [full(*x[:1], *x[1:]) for x in xs]''', ([(1,), (1, 2), (1, 2, 3)],))
t(r'''import re
_N = r"[a-z]+"
_D = _N + r"\d"
_R = re.compile(r"for +(" + _N + r") in (.+)", re.S)
_Q = re.compile(_D)
_F = re.compile(rf"<({_N})>")
def f(s):
    m = _R.match(s)
    return m and m.groups(), _Q.findall(s), re.sub(_N, "_", s), _F.findall(s)''', ("for ab in x1<q>",))
t(r'''def pick(xs, best):
    v = best(xs)
    return v, "hi" if best is max else "lo", best is not min, best == max
def f(xs):
    return pick(xs, max), pick(xs, min)''', ([1, 5, 3],))
t(r'''def f(ev):
    out = []
    hs = {"a": lambda x, y: x + y, "b": lambda x: -x}
    for i, (k, *args) in enumerate(ev):
        h = hs.get(k)
        out.append((i, h(*args) if h else "KIND"))
    return out''', ([("a", 1, 2), ("b", 3), ("c",)],))
t(r'''def f(ev):
    out = []
    for i, (k, *args) in enumerate(ev):
        out.append((i, k, args))
    return out, [a for k, *a in ev]''', ([("a", 1, 2), ("b", 3), ("c",)],))
t(r'''import re
def f(s):
    pattern = r'(\w+)@(\w+)'
    return re.findall(pattern, s), re.sub(pattern, r'\2 at \1', s)''', ('a@b, cc@dd',))
# Text beyond ASCII.
t("def f(s): return len(s), s[1], s[::-1], s.upper(), [ord(c) for c in s], s.encode(), chr(233) + s, s.center(9, '·'), s.isalpha()", ('é€x',), ('日本語',))

# `is` asks for the same object, and 1 is not True.
t(r'''def f(x, y):
    a = [1]; b = [1]; c = a
    d = {}; e = d
    return x is True, x is not True, x is False, y is True, a is b, a is c, a is not b, d is e, d is {}, x is None, None is None, type(x) is int, type(y) is not bool, [v is True for v in (1, True, 0, False, None, 'x', [])]''', (1, True), (True, 1), (None, 'x'), (False, []))
# Bytes among values with types at run time.
t(r'''def f(s):
    b = s.encode()
    return str(b), str(b[1:3]), str(b[::-1]), repr(b + b), b == s.encode(), b[0], list(b), sum(b), len(b), [x for x in b], b == (1, 2), 'x' if s else 1''', ("é'a\n",), ("x",))
t('def f(x):\n match x:\n  case 1: return 2\n  case _: return 3', (1,), (5,))

# Two types compared, loops over strings that build lists, pops, and lists that grow under a loop.
t('def f(a, b): return type(a) == type(b), type(a) is type(b), type(a) != type(b), type(a) is not type(b), [type(x) == type(a) for x in (1, True, "s", None, [], (), {})]', (1, 2), (1, True), ("a", "b"), (None, None), ([1], (1,)), ({}, []))
t('def f(a: int, b: int): return type(a) == type(b)', (1, 2))
t('''def f(s, k):
 st = []; out = []
 for c in s:
  if c in '([': st.append((c, len(out)))
  elif st and c in ')]': out.append(st.pop())
 q = list(s); a = q.pop(0); b = q.pop(k); q.insert(k, a); q.insert(99, b); r = q[::-1]; q.reverse()
 d = {1: 'a', 2: 'b'}; w = []
 for x in d: w.append(x)
 for x in w:
  if x < 5: w.append(x + 2)
 z = [1, 2, 3]; y = z; y.pop(); z.append(7)
 return st, out, q == r, q, w, y, z, s[k:], q[k:], q[:k], q[1:-1:2], q[::-2]''', ('([a](b))[', 2), ('abcd', 0), ('(((', 1))

# Exceptions with fields, iterators that remember their place, types as values, functions chosen by a condition.
EX=r'''class PErr(Exception):
    """doc"""
    kind = 'p'
    def __init__(self, pos, code="bad"):
        super().__init__(pos, code)
        self.pos: int = pos
        self.code = code
class QErr(PErr):
    kind = 'q'
    def __init__(self, pos):
        super().__init__(pos + 1, "q")
        self.extra = [pos]
class Msg(ValueError):
    def __init__(self, line):
        super().__init__(f"line {line}: bad {{x}}")
        self.line = line
class Txt(Exception):
    def __init__(self, a, b): self.a = a; self.b = b
    def __str__(self): return f"<{self.a}-{self.b + 1:>3}>"
class Plain(Exception): pass
def g(n):
    if n == 0: raise PErr(7)
    if n == 1: raise PErr(8, code="k")
    if n == 2: raise QErr(3)
    if n == 3: raise Msg(4)
    if n == 4: raise Txt('x', 1)
    if n == 5: raise Plain('a', 2)
    if n == 6: raise Plain
    if n == 7: raise Plain("one")
    if n == 8: return int('zz')
    if n == 9: raise KeyError('k')
    return n
def f(n):
    try: return g(n)
    except PErr as e: return ('P', e.pos, e.code, e.kind, str(e), e.args, type(e).__name__, f"{e}")
    except Msg as e: return ('M', e.line, str(e), e.args)
    except Txt as e: return ('T', e.a, str(e), e.args)
    except Plain as e: return ('L', str(e), e.args, len(e.args))
    except (ValueError, KeyError) as e: return type(e).__name__
def h(n):
    try:
        try: g(n)
        except PErr as e:
            if e.pos == 7: raise
            raise Plain(e.code, e.pos) from e
    except Exception as e: return type(e).__name__, e.args
    return 0
'''
t(EX.split('def h(')[0], *[(i,) for i in range(11)])
t(EX.replace('def f(','def f_(').replace('def h(','def f('), (0,), (1,), (2,), (5,), (11,))
IT=r'''A, B, C = "x", "y", 3
P, Q = range(4, 6)
def gen(n):
    for i in range(n):
        if i == 7: return
        yield i * i
def f(xs):
    out = []
    it = iter(xs)
    for x in it:
        if x == 'skip': out.append(('s', next(it, None))); continue
        if x == 'stop': break
        out.append(x)
    out.append(list(it)); out.append(list(it)); out.append(next(it, 'end'))
    return out
def g(n):
    q = gen(n); a = next(q, -1); r = []
    for v in q:
        r.append(v)
        if v > 8: break
    return a, r, list(q), sum(gen(n)), [x for x in gen(3)], sorted(gen(4), reverse=True)
def dfs(graph, root):
    stack = [(root, iter(graph[root]))]; seen = {root}; order = [root]; done = []
    while stack:
        v, ch = stack[-1]
        w = next(ch, None)
        if w is None: stack.pop(); done.append(v)
        elif w not in seen: seen.add(w); order.append(w); stack.append((w, iter(graph[w])))
    return order, done
def ty(vals, t):
    seen = {}
    for v in vals:
        k = (type(v), v)
        if k not in seen: seen[k] = len(seen)
    t = type(vals[0])
    names = [type(v).__name__ for v in vals]
    return list(seen.values()), t is int, t == str, t in (bool, int), t not in (list, dict), t.__name__, names, type(None) == type(vals[-1]), [type(v) is type(None) for v in vals]
def pick(op, xs, key=None):
    fn = min if op == 'min' else max
    a = (min if op == 'min' else max)(xs, key=lambda v: -v, default=None)
    return fn(xs, default=0), a, (sum if op == 's' else len)(xs), fn(xs or [9])
def con(): return A, B, C, P, Q
def stop(n):
    it = iter(range(n))
    try:
        while True: next(it)
    except StopIteration: return 'done'
'''
for name, *calls in [('f', ([1,'skip',2,3,'stop',4,5],), ([],), ('abc',)), ('g', (6,), (0,), (9,)), ('dfs', ({1:[2,3],2:[4],3:[4,1],4:[]},1)), ('ty', ([1,True,'a',1,None],0), (['a',2],1)), ('pick', ('min',[3,1,2]), ('max',[3,1,2]), ('max',[])), ('con', ()), ('stop', (3,))]:
 t(IT if name == 'f' else IT.replace('def f(', 'def unused(') + f'\ndef f(*xs): return {name}(*xs)', *calls)

# Classes: methods, constants, inheritance, properties, names shared with built-in methods.
CL=r'''import re
class Bad(Exception): pass
class Parser:
    """Recursive descent."""
    LIMIT = 3
    def __init__(self, text, start=0):
        self.toks = re.findall(r"\d+|[-+*/()]", text)
        self.i = start; self.refs = []
    def peek(self, k=0):
        j = self.i + k
        return self.toks[j] if j < len(self.toks) else None
    def take(self, *kinds):
        t = self.peek()
        if t in kinds or not kinds:
            self.i += 1
            return t
        return None
    def expr(self):
        v = self.term()
        while self.peek() in ('+', '-'):
            v = v + self.term() if self.take() == '+' else v - self.term()
        return v
    def term(self):
        v = self.atom()
        while self.take('*'): v *= self.atom()
        return v
    def atom(self):
        t = self.take()
        if t is None: raise Bad('end')
        if t == '(':
            v = self.expr()
            if not self.take(')'): raise Bad(f'close at {self.i} of {len(self.toks)}, {self.peek(1)}')
            return v
        if t == '-': return -self.atom()
        self.refs.append(t)
        return int(t)
class Shape:
    kind = 'shape'; sides = 0
    def __init__(self, name): self.name = name; self.log = []
    def area(self): return 0
    def show(self, end='.'): self.log.append(1); return f'{self.name}:{self.kind}:{self.area()}:{self.sides}{end}'
class Sq(Shape):
    kind = 'sq'; sides = 4
    def __init__(self, a, *more):
        super().__init__('S' + str(a))
        self.a = a; self.more = more
    def area(self): return self.a * self.a
    @property
    def half(self): return self.area() // 2
    @staticmethod
    def unit(): return Sq(1)
class Sub(Sq):
    def area(self): return super().area() + 1
class Stack:
    def __init__(self): self.xs = []
    def pop(self): return ('mine', self.xs.pop())
    def append(self, v): self.xs.append(v); return self
    def get(self, k, d=None): return self.xs[k] if k < len(self.xs) else d
class Node:
    def __init__(self, v, next=None): self.v = v; self.next = next
def f(s):
    p = Parser(s)
    try: v = p.expr()
    except Bad as e: return 'bad', str(e), p.i
    return v, p.i, p.refs, p.LIMIT, Parser.LIMIT, Parser("1+2", 2).expr()
def g(n):
    xs = [Shape('x'), Sq(n), Sub(n), Sq.unit(), Sq(1, 2, 3)]
    a = xs[1]; a.a += 1; a.tag = 'new'; b = a
    return ([x.show() for x in xs], xs[1].half, xs[4].more, a is b, a == Sq(n + 1), a.tag,
        [isinstance(x, Sq) for x in xs], [isinstance(x, (Sub, int)) for x in [xs[2], 3, 'a', xs[0]]], len({xs[0], xs[1], b}), xs[0].log, bool(a), Sq.kind)
def h(n):
    s = Stack(); l = [1, 2]; d = {'a': 5}
    s.append(1).append(2)
    r = [s.pop(), l.pop(), s.get(0), s.get(9, 'd'), d.get('a'), d.get('z')]
    head = None
    for i in range(n): head = Node(i, head)
    out = []
    while head: out.append(head.v); head = head.next
    q = Node(1); q.next = Node(2); q.next.next = Node(3)
    return r, out, q.next.next.v, q.next.next.next, sorted([Node(3), Node(1)], key=lambda x: x.v)[0].v
'''
for name, *calls in [('f', ('1+2*(3-1)',), ('(1',), ('--4*2',), ('',)), ('g', (3,)), ('h', (3,))]:
 t(CL if name == 'f' else CL.replace('def f(', 'def unused(') + f'\ndef f(*xs): return {name}(*xs)', *calls)
t(r'''NUM = (int, bool)
NAMES = {int: 'int', str: 'str', bool: 'flag', type(None): 'nil', list: 'l'}
def f(xs):
    out = []
    for x in xs:
        for k, n in ((bool, 'b'), (int, 'i'), (str, 's'), (dict, 'd'), (list, 'l')):
            if isinstance(x, k): out.append(n); break
        out.append(isinstance(x, NUM)); out.append(NAMES.get(type(x), '?')); out.append(isinstance(x, (str, list)))
    return out, list(map(int, '123')), sorted([10, 9, 1], key=str)
''', ([1,True,'a',None,{},[1]],))

def module(items):
    out = ["!brief m" + " dynamic" * FORCE]
    for i, (src, args) in items:
        ns = {}; exec(src, ns)
        import copy
        body = src.replace("def f(", f"def f{i}(")
        out.append(body)
        for j, a in enumerate(args):
            out.append(f"test t{i}_{j}:f{i}({','.join(map(lit, a))})=={lit(ns['f'](*copy.deepcopy(a)))}")
    return "\n".join(out) + "\n"


def run(it):
    with tempfile.TemporaryDirectory() as d:
        f = pathlib.Path(d) / "s.bfc"; o = f.with_suffix(".bf"); f.write_text(module([it]))
        env = {**os.environ, "BAIFAI_COMPILER": str(ROOT / "target/baifai/rebuilt.bf")}
        p = subprocess.run([BAIFAI, "--json", "--ai-brief", "assemble", str(f), str(o)], capture_output=True, text=True, env=env)
        if p.returncode: return [f"assemble: {(p.stdout + p.stderr)[:500]}"]
        try: p = subprocess.run([BAIFAI, "--json", "--ai-brief", "run", str(o), "--no-cache", "--max-steps", "5000000", "--max-depth", "4000"], capture_output=True, text=True, env=env, timeout=20)
        except subprocess.TimeoutExpired: return ["timeout"]
        try: r = json.loads(p.stdout)
        except ValueError: return ["run: " + (p.stdout + p.stderr)[:500]]
        if "tests" not in r: return ["run: " + p.stdout[:600]]
        return [f"{t['name']}: {json.dumps(t.get('diagnostic'))[:200]}" for t in r["tests"] if t["status"] != "passed"]


if __name__ == "__main__":
    # `same.py dynamic` forces the runtime that the compiler otherwise uses only when static types fail.
    from concurrent.futures import ThreadPoolExecutor
    FORCE = "dynamic" in sys.argv; items = list(enumerate(S)); bad = 0
    with ThreadPoolExecutor(6) as ex:
        for it, e in zip(items, ex.map(run, items)):
            if e: bad += 1; print(f"--- {it[0]}\n{it[1][0]}\n  => " + "\n  => ".join(e))
    print(f"{len(items) - bad}/{len(items)} snippets agree with Python ({sum(len(s[1]) for s in S)} calls)")
    sys.exit(bool(bad))
