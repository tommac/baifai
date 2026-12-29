#!/usr/bin/env python3
"""Kernel-check and audit the standalone proofs for toolchain/cc.bfc."""
from pathlib import Path
import os
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent.parent
PROOF = ROOT / "verification" / "CCompiler.lean"
EXPECTED = {
    "record_layout_sound",
    "field_at_sound",
    "nonpublicField_matches_findField",
    "findFunc_first",
    "findFunc_skip",
    "findFunc_sound",
    "findFunc_complete",
    "resolve_sound",
    "namespace_priority",
    "resolve_complete",
}
ALLOWED = {"propext", "Classical.choice", "Quot.sound"}


def main():
    lean = os.environ.get("LEAN") or shutil.which("lean") or str(Path.home() / ".elan" / "bin" / "lean")
    result = subprocess.run([lean, str(PROOF)], cwd=ROOT, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
    print(result.stdout, end="")
    if result.returncode:
        raise SystemExit(result.returncode)
    pattern = r"^'BAIFAIProver\.CCompiler\.([^']+)' (?:depends on axioms: \[([^\]]*)\]|does not depend on any axioms)$"
    audited = re.findall(pattern, result.stdout, re.MULTILINE)
    names = [name for name, _ in audited]
    if len(names) != len(EXPECTED) or set(names) != EXPECTED:
        raise SystemExit(f"proof audit mismatch: expected {sorted(EXPECTED)}, got {names}")
    for name, dependencies in audited:
        actual = set(filter(None, (dependencies or "").split(", ")))
        if not actual <= ALLOWED:
            raise SystemExit(f"unexpected axioms in {name}: {sorted(actual)}")
    if "sorry" in result.stdout:
        raise SystemExit("proof output mentions sorry")
    print(f"PASS {len(names)} Lean theorems; no sorryAx or nonstandard axioms")


if __name__ == "__main__":
    main()
