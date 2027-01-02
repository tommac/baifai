"""Conditional Lean check for the independently reviewed collector model.

Run python3 -B tests/retention_alias.py. The correspondence between source
and model is a manual review, bound here to the reviewed bytes. Raw memory,
GC traversal, native code and the validity of roots remain assumptions.
"""
import json
from pathlib import Path
import re
import subprocess
import tempfile

from guarantees import digest, require
from self_proof_lean import VERSION

PROOF = Path(__file__).resolve().with_suffix(".lean")
ROOT = PROOF.parents[1]
FRAGMENTS = ROOT / "compiler/successors/retention"
REVIEW = {
    PROOF: "2e1412b962f798cfe37515f65bc804603f8a95fd08f67e244fbd7651cea40f6f",
    ROOT / "toolchain/native_rt.bfc": "7891d96856b1382ee881595a9a1136cf52c4ea92d3309d499fa492501c88ef83",
    FRAGMENTS / "gc.bfc.inc": "0276ac76f6b9cbc168f151ff249e67e1df2286194f560845059dcf32ed29dfa0",
    FRAGMENTS / "gco.bfc.inc": "e88a0a1be7e4f24d6b8f56bcf6b894156bca071b39ca37975fe703df798b245b",
    FRAGMENTS / "gct.bfc.inc": "18e8dc723cb39a7aa5ab249564e5b52779d0c64bf26c869b50db633b04805cc4",
}
CLAIMS = ["bounds", "allPrefixes", "slotBound", "exactHit", "forwarding", "controls"]


def inputs():
    return [Path(__file__).resolve(), PROOF]


def check(folder):
    paths = [Path(__file__).resolve(), *REVIEW]
    before = list(map(digest, paths))
    require(before[1:] == list(REVIEW.values()), "unreviewed collector or model")
    result = subprocess.run(["lean", "+" + VERSION, "-j1", PROOF], cwd=folder,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            timeout=120, text=True)
    claims = re.findall(r"'Retention\.(\w+)' (?:does not depend on any axioms|depends on axioms: \[([^]]*)\])$",
                        result.stdout, re.M)
    require(result.returncode == 0 and "sorry" not in result.stdout
            and [name for name, _ in claims] == CLAIMS and claims[-1][1] == ""
            and all(set(deps.split(", ")) <= {"", "propext", "Classical.choice", "Quot.sound"}
                    for _, deps in claims), result.stdout[:1200])
    require(before == list(map(digest, paths)), "collector model inputs changed")
    return dict(scope="conditional owned buffer and same-type tuple forwarding",
                reviewed={p.name: pin for p, pin in REVIEW.items()}, axioms=dict(claims),
                rejected=7, native_refinement="unproven")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        print(json.dumps(check(folder)))
