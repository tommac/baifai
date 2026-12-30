#!/usr/bin/env python3
# toolchain/cc.bfc against Clang on programs it was not written for. Test harness only.
# Each case must give Clang's exit code, or be refused with a message where that is a fair answer: Clang refuses the program too, or UNSUPPORTED
# names it. Any other refusal is a fault, so a compiler that refuses everything fails. An exit code holds 8 bits: compare a larger value inside the program.
# tests/cc.py builds the compiler; CC_BAIFAI names another build of it. --self-test judges four stand-ins for the compiler whose verdicts are known.
# The rows, the compiler's hash, the platform and Clang's version go to target/cc/compare/result.json. The cases were picked because they fail or
# failed once: a count of faults here is no failure rate. The installed Clang is what they are compared with, whatever version it is.
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CC = os.environ.get("CC_BAIFAI", str(ROOT / "target/cc/cc"))
OUT = ROOT / "target/cc/compare"
CASES = {
    # A negative int, short or char is loaded without its sign.
    "neg_less.c": "int main(){int a=-7;if(a<0)return 1;return 2;}",
    "neg_div.c": "int main(){int a=-7;return (a/2)+10;}",
    "neg_mod.c": "int main(){int a=-7;return (a%2)+10;}",
    "neg_char.c": "int main(){char c=-1;if(c<0)return 1;return 2;}",
    "neg_short.c": "int main(){short c=-1;if(c<0)return 1;return 2;}",
    "neg_arg.c": "int f(int a){if(a<0)return 1;return 2;}int main(){return f(-3);}",
    "neg_global.c": "int g=-4;int main(){if(g<0)return 1;return 2;}",
    "neg_equal.c": "int main(){int a=-1;if(a==-1)return 1;return 2;}",
    "neg_to_long.c": "int main(){int a=-4;long b=a;if(b<0)return 1;return 2;}",
    "neg_shift.c": "int main(){int a=-16;if((a>>2)==-4)return 1;return 2;}",
    "neg_index.c": "int main(){int a[4];a[1]=30;int*p=&a[3];int i=-2;return p[i];}",
    "countdown.c": "int main(){int n=0;for(int i=5;i>=0;i--)n++;return n;}",
    "count_from_neg.c": "int main(){int n=0;for(int i=-3;i<3;i++)n++;return n;}",
    "neg_call.c": "int atoi(char*s);int main(){if(atoi(\"-5\")<0)return 1;return 2;}",
    "neg_record.c": "struct P{int x;char c;};int main(){struct P p;p.x=-5;p.c=-1;return (p.x<0)*2+(p.c<0);}",
    # The type of an expression is that of its left side, and a literal is always an int.
    "type_int_long.cpp": "int f(int a){return 1;}int f(long a){return 2;}int main(){int a=1;long b=2;return f(a+b)*10+f(b+a);}",
    "type_minus_long.cpp": "int f(int a){return 1;}int f(long a){return 2;}int main(){long b=2;return f(-b);}",
    "type_literal.cpp": "int f(int a){return 1;}int f(long a){return 2;}int main(){return f(5000000000)*10+f(1L);}",
    "type_assign.c": "int main(){char c;int x=(c=300);return x==44;}",
    "minus_long.c": "int main(){long b=5000000000;return -b==-5000000000;}",
    "mixed_long.c": "int main(){int a=2;long b=5000000000;return (a*b==10000000000)*2+(a+b==5000000002);}",
    # Unsigned arithmetic is done in 64 bits, and unsigned long as if it were signed.
    "ulong_div.c": "int main(){unsigned long a=0;a=a-1;return a/1000000000000000000;}",
    "ulong_less.c": "int main(){unsigned long a=0;a=a-1;if(a>5)return 1;return 2;}",
    "ulong_shift.c": "int main(){unsigned long a=0;a=a-1;return a>>60;}",
    "unsigned_not.c": "int main(){unsigned a=0;return ~a==4294967295;}",
    "unsigned_wrap.c": "int main(){unsigned a=4000000000;if(a+a==3705032704)return 1;return 2;}",
    "unsigned_neg.c": "int main(){unsigned a=1;if(-a>5)return 1;return 2;}",
    # A step of a pointer is one byte in ++ and +=, and a difference counts bytes.
    "ptr_inc.c": "int main(){int a[4];a[1]=30;int*p=a;p++;return *p;}",
    "ptr_add_assign.c": "int main(){int a[4];a[2]=30;int*p=a;p+=2;return *p;}",
    "ptr_diff.c": "int main(){int a[4];int*p=&a[3];int*q=&a[1];return p-q;}",
    "ptr_dec.c": "int main(){int a[4];a[1]=30;int*p=&a[2];p--;return *p;}",
    "ptr_first_inc.c": "int main(){int a[4];a[1]=30;int*p=a;return *++p;}",
    "ptr_sub_assign.c": "int main(){int a[4];a[1]=30;int*p=&a[3];p-=2;return *p;}",
    "ptr_int_plus.c": "int main(){int a[4];a[2]=30;int*p=a;p=2+p;return *p;}",
    # An array has the type of its element, so it is no pointer in an expression.
    "array_plus.c": "int main(){int a[4];a[2]=30;return *(a+2);}",
    "array_of_ptr.c": "int main(){int x=1;int y=2;int z=3;int*a[3];a[0]=&x;a[1]=&y;a[2]=&z;return *a[0]*100+*a[1]*10+*a[2];}",
    "array_element_ptr.c": "int main(){int a[4];a[2]=30;return *(&a[1]+1);}",
    "array_argument.c": "int f(int*a){return a[2];}int main(){int a[3];a[2]=8;return f(a);}",
    # Records, storage and types.
    "record_array.c": "struct P{int a[4];int b;};int main(){struct P p;p.a[3]=5;return p.a[3];}",
    "record_self.c": "struct N{int v;struct N*next;};int main(){struct N a;a.v=5;return a.v;}",
    "static_local.c": "int f(){static int n=0;n++;return n;}int main(){f();f();return f();}",
    "bool.c": "int main(){_Bool b=2;return b;}",
    "frame.c": "int main(){int a[1100];a[1099]=3;return a[1099];}",
    "unsigned_long.c": "int main(){unsigned long a=18446744073709551615;return a%10;}",
    "frame_member.c": "struct P{long a[600];int b;};int main(){struct P p;p.b=3;return p.b;}",
    "record_ptr_size.c": "struct A{long a;long b;};int main(){struct A x;x.b=7;struct A*a[2];a[0]=&x;a[1]=&x;return a[1]->b;}",
    # Clang refuses these.
    "suffix.c": "int main(){return 1u2;}",
    "too_big.c": "int main(){long a=99999999999999999999;return a>0;}",
    "twice.c": "int f(){return 1;}int f(){return 2;}int main(){return 0;}",
    "twice_local.c": "int main(){int a=1;int a=2;return a;}",
    "private.cpp": "class P{int x;};int main(){class P p;p.x=5;return p.x;}",
    # These agree at dafc292 and have to stay so.
    "fib.c": "int fib(int n){if(n<2)return n;return fib(n-1)+fib(n-2);}int main(){return fib(12);}",
    "sieve.c": "int main(){int a[100];int i;int j;int n=0;for(i=0;i<100;i++)a[i]=1;"
               "for(i=2;i<100;i++){if(a[i]){n++;for(j=i+i;j<100;j+=i)a[j]=0;}}return n;}",
    "record_mixed.c": "struct P{char c;int x;char d;long y;};int main(){struct P a[3];a[1].c=1;a[1].x=20;"
                      "a[1].d=3;a[1].y=40;a[0].y=99;a[2].c=88;return a[1].c+a[1].x+a[1].d+a[1].y;}",
    "precedence.c": "int main(){return (1+2*3-4/2)|(8>>1&7)^3;}",
    "unsigned_ops.c": "int main(){unsigned a=0;a=a-2;return a/1000000000+(a>>28)+(a>5);}",
    "ptr_plus.c": "int main(){int a[4];a[2]=30;int*p=a;p=p+2;return *p;}",
    "ptr_record.c": "struct P{int x;int y;};int f(struct P*p){p->y=7;return p->x;}int main(){struct P a;a.x=3;return f(&a)*10+a.y;}",
    "ptr_to_ptr.c": "int main(){int x=5;int*p=&x;int**q=&p;**q=9;return x;}",
    "text.c": "int main(){char*s=\"hello\";int n=0;while(*s){n++;s++;}return n;}",
    "loops.c": "int main(){int n=0;for(int i=0;i<4;i++){for(int j=0;j<4;j++){if(j==2)break;if(i==1)continue;n++;}}return n;}",
    "shadow.c": "int main(){int x=1;{int x=5;x++;}{int y=7;x=x+y;}return x;}",
    "namespaces.cpp": "namespace a{namespace b{int f(){return 6;}}}namespace c{int f(){return 2;}}"
                      "int main(){return a::b::f()*10+c::f();}",
    "overload.cpp": "int f(int*a){return 1;}int f(int a){return 2;}int main(){int x=0;return f(&x)*10+f(x);}",
}


# Valid C that the compiler may refuse, until it can do it: static locals, _Bool and frames above 4 KB.
UNSUPPORTED = {"static_local.c", "bool.c", "frame.c", "frame_member.c"}
# Clang refuses exactly these. If it refuses another one or takes one of them, the comparison itself is broken.
INVALID = {"suffix.c", "too_big.c", "twice.c", "twice_local.c", "private.cpp"}
FAIR = ("match", "allowed refusal")
KINDS = (*FAIR, "unexpected refusal", "wrong answer", "accepted, but invalid", "bad assembly", "crash", "timeout", "oracle failure")


def sh(args):
    """The exit code, negative for a signal, or None after 5 seconds; and what was printed."""
    try:
        p = subprocess.run([str(a) for a in args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=5)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return None, "no end after 5 seconds"
    except OSError as e:
        return 127, str(e)


def one(case, cc, out):
    """(name, kind, what came out, what Clang gives)"""
    name, text = case
    cpp = name.endswith(".cpp")
    source = out / name
    source.write_text(text + "\n")
    ref, asm, mine = (out / (name + end) for end in (".ref", ".s", ".mine"))
    for old in (ref, asm, mine):
        old.unlink(missing_ok=True)
    language = ["-x", "c++", "-std=c++17"] if cpp else ["-x", "c", "-std=gnu99"]
    code, said = sh(["clang", "-w", *language, source, "-o", ref])
    if (code != 0) != (name in INVALID) or (code != 0 and "error:" not in said):
        return name, "oracle failure", f"clang: exit {code}: {said[:300]}", None
    want = "refused"
    if code == 0:
        want, said = sh([ref])
        if want is None or want < 0:
            return name, "oracle failure", f"Clang's program: {want}: {said[:300]}", want
    code, said = sh([cc, *(["--c++"] if cpp else []), source, asm])
    if code is None:
        return name, "timeout", "the compiler doesn't end", want
    if code != 0:
        # A refusal is the compiler's own message, not a crash of the compiler.
        if code < 0 or not said.startswith("cc: "):
            return name, "crash", f"the compiler: exit {code}: {said[:300]}", want
        kind = "match" if want == "refused" else "allowed refusal" if name in UNSUPPORTED else "unexpected refusal"
        return name, kind, said.strip()[:300], want
    if want == "refused":
        return name, "accepted, but invalid", "compiled without a message", want
    code, said = sh(["clang", asm, "-o", mine])
    if code != 0:
        return name, "bad assembly", said[:300], want
    got, _ = sh([mine])
    if got is None:
        return name, "timeout", "the program doesn't end", want
    if got < 0:
        return name, "crash", f"the program: signal {-got}", want
    return name, "match" if got == want else "wrong answer", got, want


def compare(cc, out):
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(lambda case: one(case, cc, out), CASES.items()))


def count(rows):
    return {kind: n for kind in KINDS if (n := sum(r[1] == kind for r in rows))}


def self_test():
    """Four stand-ins for the compiler: Clang itself, one that refuses all, one whose programs all return 77, and one that dies."""
    clang = 'x=c; s=gnu99; if [ "$1" = --c++ ]; then x=c++; s=c++17; shift; fi\nclang -w -x $x -std=$s -S "$1" -o "$2" 2>/dev/null || { echo "cc: refused"; exit 1; }'
    valid = len(CASES) - len(INVALID)
    known = {
        "clang": (clang, {"match": len(CASES)}),
        "refuses all": ('echo "cc: not supported"; exit 1',
                        {"match": len(INVALID), "allowed refusal": len(UNSUPPORTED), "unexpected refusal": valid - len(UNSUPPORTED)}),
        "always 77": ('[ "$1" = --c++ ] && shift\necho "int main(){return 77;}" | clang -x c -S - -o "$2"',
                      {"wrong answer": valid, "accepted, but invalid": len(INVALID)}),
        "dies": ("kill -SEGV $$", {"crash": len(CASES)}),
    }
    wrong = 0
    with tempfile.TemporaryDirectory() as place:
        for name, (script, want) in known.items():
            cc = Path(place) / name.replace(" ", "-")
            cc.write_text("#!/bin/sh\n" + script + "\n")
            cc.chmod(0o755)
            got = count(compare(cc, Path(place) / (cc.name + ".out")))
            wrong += got != want
            print(f"{'ok   ' if got == want else 'WRONG'} stand-in '{name}': {got}" + ("" if got == want else f", expected {want}"))
    return 1 if wrong else 0


def main():
    if sys.argv[1:] == ["--self-test"]:
        return self_test()
    rows = compare(CC, OUT)
    version = sh(["clang", "--version"])[1].splitlines()
    about = {"compiler": str(CC), "compiler_sha256": hashlib.sha256(Path(CC).read_bytes()).hexdigest() if Path(CC).is_file() else None,
             "platform": platform.platform(), "clang": version[:2]}
    (OUT / "result.json").write_text(json.dumps({**about, "count": count(rows), "rows": rows}, indent=1) + "\n")
    for name, kind, got, want in rows:
        if kind not in FAIR:
            print(f"FAULT {name}: {kind}: {got}; Clang {want}")
    print("; ".join(f"{kind}: {n}" for kind, n in count(rows).items()))
    print(f"compiler {str(about['compiler_sha256'])[:16]}, {about['platform']}, {version[0] if version else 'no Clang'}")
    faults = sum(kind not in FAIR for _, kind, _, _ in rows)
    print(f"{len(rows) - faults} of {len(rows)} agree with Clang or are fairly refused, {faults} faults")
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main())
