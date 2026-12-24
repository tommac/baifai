#!/usr/bin/env python3
"""Keeps what an agent happened to see of this computer out of the stored runs. Used before a run is written.

  private.py FILE [FILE ...]     clean stored runs in place; usage, programs and results of BAIFAI stay as they are"""
import json, pathlib, re, sys
HOME, NAME = str(pathlib.Path.home()), pathlib.Path.home().name
PROCESS = re.compile(r"^\S+ +\d+ +\d+\.\d +\d+\.\d +\d+ +\d+ .*$", re.M)       # a line of `ps aux`
PATH = re.compile(re.escape(HOME) + r"(/[^\s\"'`:;,)\\]*)?")
def path(m):
    p = m[1] or ""
    return "~" + p if not p or p.startswith("/code/baifai") and ".." not in p else "~/(other path)"
def clean(x):
    if isinstance(x, str): return PATH.sub(path, PROCESS.sub("(process)", x)).replace(NAME, "USER")
    if isinstance(x, list): return [clean(y) for y in x]
    if isinstance(x, dict): return {k: clean(v) for k, v in x.items()}
    return x
if __name__ == "__main__":
    n = 0
    for f in map(pathlib.Path, sys.argv[1:]):
        t = f.read_text(); r = json.loads(t); new = json.dumps(clean(r), indent=1, ensure_ascii=False) + "\n"
        if clean(r) != r: f.write_text(new); n += 1
    print(n, "files cleaned")
