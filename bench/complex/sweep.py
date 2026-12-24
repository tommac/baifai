#!/usr/bin/env python3
"""Every everyday built-in and method, once with static types and once dynamically, against Python. No model calls."""
import concurrent.futures as cf, sys
sys.dont_write_bytecode = True
import same
S = ["s." + x for x in """capitalize() casefold() center(9) center(9,'*') count('a') count('l',2) endswith('lo') endswith(('x','lo')) expandtabs() find('l') find('l',3) find('zz')
index('l') isalnum() isalpha() isascii() isdecimal() isdigit() isidentifier() islower() isnumeric() isprintable() isspace() istitle() isupper() join(['a','b']) ljust(9) ljust(9,'.') lower() lstrip() lstrip('He')
partition('l') removeprefix('He') removesuffix('lo') replace('l','L') replace('l','L',1) rfind('l') rindex('l') rjust(9) rjust(9,'0') rpartition('l') rsplit('l') rsplit('l',1) rstrip() rstrip('o') split() split('l') split('l',1)
splitlines() startswith('He') startswith(('x','He')) startswith('l',2) strip() strip('Ho') swapcase() title() upper() zfill(9) encode()[0]""".split()]
L = """len(l) l.index(2) l.index(2,1) l.count(2) l.copy() l[::-1] l[-1] l[1:] l+[1] l*2 sum(l) sum(l,5) min(l) max(l) sorted(l) sorted(l,reverse=True) list(reversed(l)) any(l) all(l) set(l)=={1,2,3} tuple(l) list(enumerate(l)) list(enumerate(l,1))
list(zip(l,s)) list(map(str,l)) list(filter(None,l)) 2in(l) l==[3,1,2] l<[4] l!=[1] str(l) repr(l) list(range(3)) list(range(5,0,-2)) range(3)[1] len(range(2,9,3)) 3in(range(4)) dict(enumerate(l))
[*l,4] sorted(s) sorted(s,key=str.lower) ''.join(sorted(s)) ''.join(reversed(s)) list(s) set(s)==set('Helo') max(s) min(s) l[0:2] l[:-1] l[5:] l[-2:]""".split()
D = """d.get('a') d.get('z') d.get('z',9) list(d) list(d.keys()) list(d.values()) list(d.items()) len(d) 'a'in(d) 'z'not(in)d d=={'a':1,'b':2} dict(d) d.copy() {**d,'c':3} d|{'c':3} dict(d,c=3) sorted(d) sorted(d.items(),key=lambda(kv):-kv[1])
max(d,key=d.get) min(d.values()) sum(d.values()) dict(zip(l,s)) {v:k(for)k,v(in)d.items()} dict([('x',1)]) dict(x=1) dict.fromkeys(l) dict.fromkeys(l,0) list(reversed(d)) next(iter(d)) next(iter(d.values())) str(d) d.keys()&{'a'}=={'a'} any(d.values()) list(d.items())[0]""".replace("not(in)d", "not in d").replace("lambda(kv)", "lambda kv").replace("k(for)k", "k for k").replace("v(in)d", "v in d").split("\n")
D = [x for x in " ".join(D).replace("not in d", "not§in§d").replace("lambda kv", "lambda§kv").replace("k for k", "k§for§k").replace("v in d.i", "v§in§d.i").split()]; D = [x.replace("§", " ") for x in D]
E = """len(e) 1in(e) e|{9}=={1,2,9} e&{1}=={1} e-{1}=={2} e^{1,3}=={2,3} e<={1,2,3} e<{1,2} e>={1} e=={2,1} e.union([5])=={1,2,5} e.union({5},[6])=={1,2,5,6} e.intersection([1])=={1} e.difference([1])=={2} e.symmetric_difference([1])=={2} e.issubset([1,2,3])
e.issuperset([1]) e.isdisjoint([5]) sorted(e) sum(e) max(e) e.copy()=={1,2} frozenset(l)==frozenset([1,2,3]) len(frozenset(l)) bool(e) not(e) set()==set([])""".split()
N = """abs(-n) divmod(n,3) divmod(-n,3) -n//3 -n%3 n**2 n<<2 n>>1 n&3 n|8 n^1 ~n int('12') int('-7') int('ff',16) int('0b11',2) int('11',2) int('z',36) str(n) bin(n) hex(n) oct(n) chr(n+60) ord('a') bool(n) int(True) True+1 pow(n,2) pow(n,2,5) pow(3,-1,7) n==7(and)1 min(n,3) max(n,3,9)
f'{n:>4}' f'{n:<4}|' f'{n:^5}' f'{n:04}' f'{n:04d}' f'{n:+}' f'{n:,}' f'{n:b}' f'{n:x}' f'{n!r}' f'{s!r:>8}' f'{s:>8}' f'{s:.3}' f'{s:>8.3}' f'{n=}' '%s:%d'%(s,n) '%5s|%-5s'%(s,n) '%03d'%n '%x'%n '%r'%s '{}-{}'.format(s,n) '{1}{0}'.format(s,n) '{a}'.format(a=n) '{:>5}'.format(n) isinstance(n,int) isinstance(s,(str,int)) type(n)==int
type(n).__name__ n.bit_length() n.bit_count() round(n) math.gcd(n,21) math.lcm(4,6) math.isqrt(50) math.factorial(5) math.comb(5,2) math.perm(5,2) math.prod(l) sum(x*x(for)x(in)l)""".replace("n==7(and)1", "n==7").replace("x*x(for)x(in)l", "x*x§for§x§in§l").split()
N = [x.replace("§", " ") for x in N] + ["int(' 12 ')", "list(map(lambda x:x+1,l))", "list(filter(lambda x:x>1,l))", "max(l,key=lambda x:-x)", "min(l,key=lambda x:-x)", "sorted(l,key=lambda x:-x)", "'%(a)s-%(b)03d'%d", "'%+d'%n", "'%c'%s[0]", "f'{n=:>5}'", "f'{s=!s}'", "1if n else 2", "n>1or 0", "1e3>n", "'a\\tb'.expandtabs(4)", "s.count('l',1,3)", "s.replace('','-',3)", "type(l).__name__+type(d).__name__+type(n>1).__name__"]
M = ["l.append(9)", "l.extend([8,9])", "l.extend('ab')", "l.insert(1,7)", "l.insert(-1,7)", "l.pop()", "l.pop(0)", "l.pop(-2)", "l.remove(1)", "l.reverse()", "l.sort()", "l.sort(reverse=True)", "l.sort(key=lambda x:-x)", "l.clear()", "l[0]=5", "l[1:2]=[7,8]", "l[:0]=[0]", "del l[0]", "del l[1:]", "l+=[4]", "l*=2", "l[0],l[1]=l[1],l[0]",
     "d['c']=3", "d.pop('a')", "d.pop('z',0)", "d.pop('z',None)", "d.update({'q':5})", "d.update(q=5)", "d.update([('q',5)])", "d.setdefault('a',9)", "d.setdefault('w',9)", "del d['a']", "d.clear()", "d.popitem()", "d['a']+=5", "d|={'n':1}", "e.add(5)", "e.discard(1)", "e.discard(77)", "e.remove(1)", "e.update([7,8])", "e.update({7},{8})", "e|={4}", "e&={1}", "e-={1}", "e^={1,9}", "e.clear()", "e.pop()"]
HEAD = "def f(s,n):\n l=[3,1,2];d={'a':1,'b':2};e={1,2}\n"
def main():
    items = [(x, HEAD + f" import math\n return {x}\n") for x in S + L + D + E + N] + [(x, HEAD + f" {x}\n return l,d,sorted(e)\n") for x in M] + [("r=" + x, HEAD + f" r={x}\n return r,l,d\n") for x in M if "pop" in x or "setdefault" in x]
    good = []
    for x, src in items:
        ns = {}
        try: exec(src, ns); ns["f"]("Hello", 7); good.append((x, src))
        except Exception as ex: print("not valid here:", x, type(ex).__name__)
    bad = 0
    for mode in (False, True):
        same.FORCE = mode
        with cf.ThreadPoolExecutor(6) as ex:
            for (x, _), e in zip(good, ex.map(same.run, [(i, (src, [("Hello", 7)])) for i, (_, src) in enumerate(good)])):
                if e:
                    bad += 1; m = e[0]; i = m.find('"message"'); print("dynamic" if mode else "default", x, "=>", m[i + 11:i + 130] if i > 0 else m[:120])
    print(f"{2 * len(good) - bad}/{2 * len(good)} built-in forms agree with Python")
if __name__ == "__main__": main()
