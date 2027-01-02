"""Reproduce the pinned strict *failure* and investigate every reported clock.

This is a regression test, never an attestation of VM safety or a substitute
for a strict check. No witness is removed from the diagnostics.
"""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from guarantee_loaded import VERSION, VM_NODE
from guarantees import LOW, HIGH, digest, require
from vm_registers import COMPILER

CLOCK = Path(__file__).with_name("tail_clock.lean")
REPORT = "4743ed38c4c8c496cd389f202ddbedf4694c77c8fc9e38f265f7e8262f5fee21"
CLOCK_SHA = "2af00cd3cbe238ea481662a86d05d40dfaf1d1f6d188285419a8414b92ae3758"


def project(raw):
    require(hashlib.sha256(raw).hexdigest() == REPORT, "review the changed strict report")
    data = json.loads(raw)
    require(data["success"] is False and not data.get("omitted"), "expected a complete failure")
    rows = data["diagnostics"]
    require(Counter(d["code"] for d in rows) == {"E_COUNTEREXAMPLE":19, "E_TOTAL_UNPROVEN":46},
            "diagnostics changed")
    clocks, traps = [], []
    for d in rows:
        if d["code"] == "E_TOTAL_UNPROVEN":
            continue
        stack = d["witness"]["call_stack"]
        require(d["alias"] == stack[-1]["alias"] and d["details"]["verification"] == "refuted",
                "wrong failing frame")
        start = stack[0]["alias"]
        if d["alias"] == "walk_ended":
            require(d["details"]["underlying_code"] == "E_DIV_ZERO", "missing exhaustion trap")
            traps.append(start)
            continue
        require(d["alias"] == "vm_eval_region_loop" and d["coord"] == dict(region="body", block=1)
                and d["details"]["underlying_code"] == "E_DEC_NOT_DECREASING"
                and d["message"] == "loop variant at b1 did not decrease (0 -> 0)", "unreviewed failure")
        args = stack[-1]["args"]
        cfg = args[2]["tuple"][1]["tuple"][4]
        s, c = args[1]["tuple"][3:5]
        require(all(type(x) is int and LOW <= x <= HIGH for x in (cfg,s,c)), "not signed words")
        clocks.append((start,cfg,s,c))
    require(len(traps) == 13 and len(clocks) == 6, "missing witness")
    return clocks, traps


def kernel(root, clocks):
    # Discharge non-membership using the existing signed clock proof.
    src = CLOCK.read_text() + """
namespace Replay
theorem excluded (cfg s c : Int64) (h : Clock.remTicks cfg s c = 0) :
    ¬ Clock.Bounded cfg s c := by
  intro bounded
  have b := (Clock.remBounds cfg s c bounded).1
  rw [h] at b
  exact (by decide +kernel : ¬ (4 ≤ (0 : Int64).toInt)) b
"""
    def run(recs):
        text = src
        for i, (_,cfg,s,c) in enumerate(recs):
            vals = f"({cfg}) ({s}) ({c})"
            text += f"""theorem case{i} : ¬ Clock.Bounded {vals} :=
  excluded {vals} (by decide +kernel)
#print axioms case{i}
"""
        path = root / "Witness.lean"
        path.write_text(text + "end Replay\n")
        pin = digest(path)
        result = subprocess.run(["lean","+"+VERSION,"-j1","-R",root,path], cwd=root,
                                env=dict(os.environ,LEAN_PATH=str(root)), timeout=120,
                                text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        require(pin == digest(path), "changed witness proof")
        return result
    good = run(clocks)
    require(good.returncode == 0 and "sorry" not in good.stdout, good.stdout[-900:])
    axs = re.findall(r"^'Replay.case(\d+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                     good.stdout, re.M)
    require([n for n,_ in axs] == [str(i) for i in range(len(clocks))]
            and all(set(a.split(", ")) <= {"","propext","Quot.sound","Classical.choice"} for _,a in axs),
            "missing proof or extra axioms")
    bad = run([("valid",0,0,0)])
    require(bad.returncode != 0 and "decide" in bad.stdout and "false" in bad.stdout, bad.stdout[-500:])


def guest_replay(root, cli, guest, vm, clocks):
    # Replay the three actual clock inputs. Other state fields are not read.
    src = """!bf2 vm_clock_witnesses
!use "vm_host.bf" (@vm_rem_ticks)
type Slot = (* I I I I S Bytes [I] [(* I I)])
type Frame = (* Bytes [I] S I I)
"""
    for i,(_,cfg,s,c) in enumerate(clocks + [("valid",0,0,0)]):
        expected = 0 if i < len(clocks) else 500004
        src += f"""
test clock{i}:
  (let ((cfg (tup false false false false {cfg} 0 false 0))
        (st (tup (list Slot) (list (* I [I])) (map_new Bytes I) {s} {c} 0 ""
                 (tup 0 0 (map_new S (+ U Bytes))) (list Frame)
                 (tup (list S) (map_new S I) 0 false))))
    (assert (== (@vm_rem_ticks cfg st) {expected})))
"""
    source, image = root/"clock.bfc", root/"clock.bf"
    source.write_text(src)
    (root/"vm_host.bf").write_bytes(vm.read_bytes())
    require(digest(root/"vm_host.bf") == VM_NODE["original"], "wrong interpreter")
    def command(*args):
        r = subprocess.run([cli,*args,"--json","--full"],cwd=root,capture_output=True,timeout=120)
        require(r.returncode == 0, (r.stdout[:400],r.stderr[:400]))
        d = json.loads(r.stdout)
        require(d["success"] is True and not d.get("omitted"), "incomplete replay")
        return d
    info = command("self-build",source,image,"--compiler",guest,"--cross-check")
    require(info["cross_checked"] and not info["partial"] and info["compiler_sha256"] == COMPILER
            and info["source_sha256"] == digest(source) and info["sha256"] == digest(image), "guest mismatch")
    command("check",image,"--strict-total","--no-cache")
    rows = command("run",image,"--no-cache")["tests"]
    require(len(rows)==7 and {r["name"] for r in rows if r["status"]=="passed"}==
            {"clock"+str(i) for i in range(7)}, "missing clock control")
    return digest(image)


def test(cli, guest, vm, root, recorded=None):
    paths = (cli,guest,vm,CLOCK,Path(__file__))
    pins = list(map(digest,paths))
    require(pins[1:4] == [COMPILER,VM_NODE["original"],CLOCK_SHA], "unreviewed input")
    if recorded is None:
        r = subprocess.run([cli,"check",vm,"--strict-total","--full","--json","--no-cache"],
                           capture_output=True)
        require(r.returncode == 1, "expected strict rejection")
        raw = r.stdout
    else:
        raw = recorded.read_bytes()
    clocks, traps = project(raw)
    img = guest_replay(root,cli,guest,vm,clocks)
    kernel(root,clocks)
    require(pins == list(map(digest,paths)), "changed during replay")
    return dict(strict_total=False, recorded=recorded is not None, vm=pins[2], cli=pins[0],
                report=REPORT, unproven=46, counterexamples=19, walk_ended=traps,
                outside_clock_bounds=clocks, clock_tests=img, vm_refinement="unproven")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        require(len(sys.argv)==4, "expected CLI COMPILER VM")
        print(json.dumps(test(*(Path(p).resolve() for p in sys.argv[1:]),Path(tmp)),sort_keys=True))
