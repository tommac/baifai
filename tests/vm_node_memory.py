"""Paired, BAIFAI-only macOS RSS regression. Run with the two standalone CLIs.

Use the same guest and identical, pinned workload bytes in every child.
RSS is a process high-water mark. Boundary differences are estimates.
"""
import hashlib
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
import time

from guarantees import digest, require
from vm_registers import COMPILER

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench/os"))
import replay

PROGRAMS = {"astra": "102e13e7cc222764d6a213ffaaa9f0eef8c458832cc1c86bf76ffa6b8ba2f392",
            "sol": "7d136db1782097f6a9193dbb0f38679f84557853e8f9a934a23b7bc74f8c2e42"}


def sample(cli, command, path, args):
    with tempfile.TemporaryFile() as out:
        start = time.perf_counter_ns()
        proc = subprocess.Popen([cli,command,path,*args,"--no-cache","--full","--json"],
                                stdout=out, stdin=subprocess.DEVNULL)
        _,status,usage = os.wait4(proc.pid,0)
        elapsed = time.perf_counter_ns()-start
        proc.returncode = os.waitstatus_to_exitcode(status)
        out.seek(0)
        return (proc.returncode,out.read()), (elapsed,usage.ru_maxrss)


def pair(clis, path, error=None, command="run"):
    args = ["--max-steps","10000000"] if command=="run" and not error else []
    rows = [[],[]]
    ref = None
    for i in range(22):
        for j in (i%2, 1-i%2):
            result, stats = sample(clis[j],command,path,args)
            if ref is None:
                ref = result
                r = json.loads(ref[1])
                require(ref[0]==int(bool(error)) and r["success"] is (not error) and not r.get("omitted"),ref)
                if error:
                    require([d["code"] for d in r["diagnostics"]]==[error],ref)
                elif command=="run":
                    require(len(r["tests"])==6 and all(t["status"]=="passed" for t in r["tests"])
                            and {t["name"] for t in r["tests"]}=={"check_"+x for x in replay.VECTORS},ref)
            require(ref==result,"exit status or output changed")
            if i:
                rows[j].append(stats)
    return [dict(ns=median(x[0] for x in s),rss=median(x[1] for x in s),samples=s) for s in rows]


def test(clis, root):
    require(sys.platform=="darwin" and len(clis)==2 and digest(replay.GUEST)==COMPILER,
            "expected two standalone CLIs on macOS and the pinned guest compiler")
    replay.CLI = clis[1]
    pins = list(map(digest,clis))
    require(pins[0]!=pins[1], "same tool twice")
    results = {}
    for name,sha in PROGRAMS.items():
        source = (replay.HERE/name/"answer.bfc").read_text().removesuffix("\n")
        replay.build(root,"baifai",source)
        file = root/"output.bf"
        require(digest(file)==sha, "benchmark bytes changed")
        if name=="astra":
            data = file.read_bytes()
            tmp = root/"boundary.bf"
            payload = data[48:]+b"\0"
            tmp.write_bytes(data[:12]+len(payload).to_bytes(4,"little")+hashlib.sha256(payload).digest()+payload)
            results["tables"] = pair(clis,tmp,"E_MODULE_DECODE")
            tmp.write_bytes(data[:8]+bytes([data[8]^1])+data[9:])
            results["nodes"] = pair(clis,tmp,"E_MODULE_DECODE")
            results["check"] = pair(clis,file,command="check")
        results[name] = pair(clis,file)
    require(pins==list(map(digest,clis)) and digest(replay.GUEST)==COMPILER,"changed tools")
    growth = [n["rss"]-t["rss"] for t,n in zip(results["tables"],results["nodes"])]
    print(json.dumps(dict(cli=pins,guest=COMPILER,programs=PROGRAMS,peak_growth_bytes=growth,
                          units=["wall_ns","peak_rss_bytes"],results=results),sort_keys=True))
    require(growth[1]<growth[0] and results["nodes"][1]["rss"]<results["nodes"][0]["rss"],
            "no reduction at the node boundary")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        test([Path(p).resolve() for p in sys.argv[1:]], Path(tmp))
