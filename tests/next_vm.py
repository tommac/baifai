"""Kernel regression for the caller body of the pinned send/echo guest."""
import os
from pathlib import Path
import re
import subprocess

from guarantee_loaded import VERSION, digest, require
import result_forward

PROOF = Path(__file__).with_suffix(".lean")
PRELUDE = "5f0502227ff45a0b30b92c9a3cce64617be4e5159970d4dadc35dc97d22d3d82"
CLAIMS = """site paidReturn oneBlock onlyLap region bodyResult noSuspension
denied shallow minimum tooShort changedReturn""".split()


def inputs():
    return [Path(__file__), PROOF]


def check(root, linked):
    parent, guest = root / "LoadedForward.lean", root / "send.bf"
    paths = [*inputs(), parent, guest]
    before = list(map(digest, paths))
    require(before[2] == linked["kernel_sha256"] == PRELUDE
            and before[3] == linked["artifact_sha256"] == result_forward.BINARY
            and linked["program_id"] == result_forward.PROGRAM and linked["strict"] is True,
            "different forwarding proof or image")
    # Recheck the linked interpreter, loaded fixture and caller in one module.
    # The earlier forwarding test cannot supply a precompiled theorem.
    names = ["NextVM." + n for n in CLAIMS]
    script = root / "NextVM.lean"
    script.write_text(parent.read_text() + "\n" + PROOF.read_text()
                      + "".join("#print axioms " + n + "\n" for n in names))
    sha = digest(script)
    proc = subprocess.run(["lean", "+" + VERSION, "-j1", "-R", root, script], cwd=root,
                          env=dict(os.environ, LEAN_PATH=str(root)), text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, timeout=120)
    require(proc.returncode == 0 and "sorry" not in proc.stdout,
            [s for s in proc.stdout.splitlines() if "error" in s or "sorry" in s][:10])
    all_rows = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                          proc.stdout, re.M)
    rows = [(n, v) for n, v in all_rows if n.startswith("NextVM.")]
    require([n for n, _ in rows] == names and
            all(set(v.split(", ")) <= {"", "propext", "Quot.sound", "Classical.choice"}
                for _, v in all_rows), "missing or unsupported caller theorem")
    require(list(map(digest, paths)) == before and digest(script) == sha, "changed caller evidence")
    return dict(kernel_sha256=sha, prelude_sha256=PRELUDE, axioms=dict(rows),
                proof_sha256=before[1], harness_sha256=before[0], artifact_sha256=before[3],
                program_id=result_forward.PROGRAM,
                scope="successful projected send body through RET, linked child and three local ticks, "
                      "body and return ports fixed by layout, resolution and display abstract",
                complete_vm_refinement="unproven")
