#!/usr/bin/env python3
"""Text beyond ASCII in `!brief` against this Python: every character of the tables, then random strings."""
import concurrent.futures as cf, pathlib, random, subprocess, sys, tempfile
sys.dont_write_bytecode = True
from run import BAIFAI
from unicode_tables import HI, runs
ONE = ["isalpha()", "isalnum()", "isdigit()", "isupper()", "islower()", "isprintable()", "upper()", "lower()", "title()", "swapcase()", "capitalize()"]
SRC = "def one(c,k):\n try:\n" + "".join(f"  if k=={i}: return str(c.{m})\n" for i, m in enumerate(ONE)) + "  return c\n except ValueError: return '!'\ndef many(s): return [[one(c,k) for k in range(%d)] for c in s]\n" % len(ONE)
OPS = r'''
import re
def ops(s,t,i,j,n):
 r=[len(s),s[i:j],s[::-1],s[-3:],list(s)[:4],s.find(t),s.rfind(t),s.count(t),s.split(t),s.replace(t,'-'),s.ljust(n,'·')+'|',s.center(n)+'|',f'{s[:5]:>{n}}|{s[:3]:é^9}',sorted(set(s)),[(k,c) for k,c in enumerate(s)][-2:],ord(s[0]),chr(ord(s[-1])),max(s),s<t,t in s,s.partition(t),s.strip(s[0]),s.startswith(t),''.join(reversed(s)),{c:s.count(c) for c in s},s.encode()[:9]==t.encode()[:9],s[i]if i<len(s)else None,repr(s)]
 r+=[re.findall(r'\w+',s),re.sub(r'\W','_',s),[m.start() for m in re.finditer('[a-zé-ü]',s)],re.split('[^a-zß-ÿ]+',s),re.findall('(?<=é).',s),re.findall('.$',s),bool(re.search('É',s,re.I)),re.findall('[^é]',s)[:3]]
 a,b=s[:2]
 for c in s: b+=c
 return r,a,b,s.zfill(n),s.index(s[2]),s.isascii(),s.removeprefix(s[:2]),s.expandtabs(4)
'''
def tryit(src, calls):
    with tempfile.TemporaryDirectory() as d:
        f = pathlib.Path(d) / "u.bfc"; f.write_text("!brief u\n" + src)
        p = subprocess.run([BAIFAI, "try", str(f)], input="".join(f">>> {c}\n" for c in calls), capture_output=True, text=True, timeout=300)
        return p.stdout.splitlines(), p.stderr
NO = "error: this value or character is not supported here"
def table(cs):
    """All at once; around refused characters one by one, then one method at a time."""
    g = {}; exec(SRC, g); out, e = tryit(SRC, [f"many({cs!r})"]); want = g["many"](cs)
    if out and not out[0].startswith("error"): got = eval(out[0])
    else:
        out, e = tryit(SRC, [f"many({c!r})" for c in cs]); got = []
        for c, x in zip(cs, out):
            if x == NO: got.append([None if y == NO else eval(y) if y[0] in "\"'" else y for y in tryit(SRC, [f"one({c!r},{k})" for k in range(len(ONE))])[0]])
            else: got.append(eval(x)[0] if x[0] == "[" else [x] * len(ONE))
    bad = [(hex(ord(c)), ONE[k], x, y) for c, a, b in zip(cs, got, want) for k, (x, y) in enumerate(zip(a, b)) if x != y and x is not None]
    return len(cs) * len(ONE), sum(x is None for a in got for x in a), bad + [("missing", len(got), len(cs), "")] * (len(got) != len(cs))
def strings(seed):
    rnd = random.Random(seed); g = {}; exec(OPS, g); A = "aébc é·ñÜz\tßд日本😀É,1"; calls = []
    for _ in range(12):
        s = "".join(rnd.choice(A) for _ in range(rnd.randint(3, 14))); i, j = rnd.randint(0, 9), rnd.randint(-4, 14)
        calls.append(f"ops({s!r},{''.join(rnd.choice(A) for _ in range(rnd.randint(1, 2)))!r},{i},{j},{rnd.randint(0, 18)})")
    out, e = tryit(OPS, calls); want = [repr(eval(c, g)) for c in calls]
    return len(calls), 0, [(c, next((f"{x} != {y}" for x, y in zip(a.split(", "), b.split(", ")) if x != y), a[:200])) for c, a, b in zip(calls, out + [e[:200]] * 99, want) if a != b]
if __name__ == "__main__":
    rnd = random.Random(1); cs = [chr(c) for c in range(0xA1, HI)] + [chr(c) for a, b, _ in runs() for c in {a, b, *(rnd.randint(a, b) for _ in range(1))} if not chr(c).isspace() and not 0xD800 <= c < 0xE000]
    rnd.shuffle(cs); cs = cs[:3000]; cs.sort(key=lambda c: (chr(ord(c)).upper() != c or c.lower() != c or c.isnumeric()) and ord(c) >= HI); parts = ["".join(cs[i:i + 20]) for i in range(0, len(cs), 20)]
    with cf.ThreadPoolExecutor(8) as ex: a, b = list(ex.map(table, parts)), list(ex.map(strings, range(10)))
    for what, rs in (("characters", a), ("strings", b)):
        bad = [x for r in rs for x in r[2]]; print(f"{what}: {sum(r[0] for r in rs)} results, {sum(r[1] for r in rs)} refused with an error, {len(bad)} wrong"); [print("  ", *x) for x in bad[:6]]
