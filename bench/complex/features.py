#!/usr/bin/env python3
"""Which brief shortcuts do stored answers use, and what do the answers cost in visible tokens? No model calls.
  features.py runs/d2 [runs/...]"""
import collections, glob, json, os, pathlib, re, sys
sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(HERE.parents[1] / "target/tokenizer-cache"))
import tiktoken
ENC = tiktoken.get_encoding("o200k_base")
def valid(code):
    try: compile(code, "a", "exec"); return True
    except SyntaxError: return False
def main():
    rows = collections.defaultdict(list)
    for d in sys.argv[1:]:
        for f in sorted(glob.glob(str(HERE / d / "write-*.json"))):
            r = json.loads(open(f).read()); s = re.sub(r"^```\w*\n|```\s*$", "", r["turns"][0]["answer"])
            defs = len(re.findall(r"^\s*def ", s, re.M)); bare = len(re.findall(r"^\s*(?!def |if |elif |while |for |return |else|try|except|with |assert )[A-Za-z_]\w*\([^()]*\)\s*:", s, re.M))
            rows[r["model"], r["arm"]].append([len(ENC.encode(s)), r["turns"][0]["usage"]["thinking"] or 0, defs, bare, len(re.findall(r"\breturn\b", s)), len(re.findall(r"\bnonlocal\b", s)), len(re.findall(r"^\s*(?:import|from) ", s, re.M)), s.count("??"), int(valid(s))])
    print(f"{'model arm':16}  n  visible thinking   def no-def return nonlocal import ?? valid-Python")
    for k, v in sorted(rows.items()):
        m = [sum(x[i] for x in v) / len(v) for i in range(9)]
        print(f"{' '.join(k):16} {len(v):2} {m[0]:8.1f} {m[1]:8.1f} " + " ".join(f"{x:6.2f}" for x in m[2:]))
main()
