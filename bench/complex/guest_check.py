#!/usr/bin/env python3
"""Every program that the agents of a trial left behind, built by the self-hosted compiler and compared byte for byte with the host's build.

  guest_check.py DIR [DIR ...]      directories below runs/"""
import concurrent.futures as cf, json, os, pathlib, subprocess, sys, tempfile
sys.dont_write_bytecode = True
from run import BAIFAI, HERE, ROOT
GUEST = str(ROOT / "target/baifai/rebuilt.bf")
def one(f):
    r = json.loads(f.read_text())
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d); (d / "m.bfc").write_text(r["final"])
        go = lambda *a: subprocess.run([BAIFAI, "--json", *map(str, a)], capture_output=True, text=True, timeout=300, env={**os.environ, "BAIFAI_COMPILER": GUEST})
        p = go("assemble", d / "m.bfc", d / "a.bf")
        if p.returncode: return f.name, "assemble: " + p.stdout[:200], 0
        p = go("self-build", d / "m.bfc", d / "b.bf", "--compiler", GUEST, "--cross-check")
        if p.returncode: return f.name, "self-build: " + (p.stdout + p.stderr)[:300], 0
        j = json.loads(p.stdout); same = (d / "a.bf").read_bytes() == (d / "b.bf").read_bytes()
        return f.name, "" if same and j.get("cross_checked") is True else f"differs: {p.stdout[:200]}", j.get("compile_steps") or 0
if __name__ == "__main__":
    fs = [f for d in sys.argv[1:] for f in sorted((HERE / "runs" / d).glob("*-brief-*.json")) if json.loads(f.read_text()).get("final")]
    with cf.ThreadPoolExecutor(4) as ex: rs = list(ex.map(one, fs))
    for n, e, _ in rs:
        if e: print(n, e)
    print(f"{sum(not e for _, e, _ in rs)} of {len(rs)} programs: guest and host builds are identical; largest {max(s for *_, s in rs):,} compile steps")
    sys.exit(any(e for _, e, _ in rs))
