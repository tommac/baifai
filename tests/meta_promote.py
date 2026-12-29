"""What `baifai evolve meta promote` refuses, run for real in a copy of the files it reads.

python3 -B tests/meta_promote.py COMMAND COMPILER

The language has more core opcodes than Tier-0 allows (65 against 62), and the gate's other two numbers, the safety floor
and the discovery tokens, are measured, not handed over. So the real command has to refuse with opcode_cap_exceeded and
name both counts, with or without a measurement, and write nothing. Tier-0 can't be raised in the manifest either."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
COMMAND, COMPILER = (Path(p).resolve() for p in sys.argv[1:3])
wrong = []


def promote(tree, *extra):
    done = subprocess.run([COMMAND, "evolve", "meta", "promote", "tax_and_triage", "cand.bfc", "--plan", "plan.json",
                           "--results", "results.json", "--json", *extra], cwd=tree, capture_output=True, text=True,
                          env={"BAIFAI_COMPILER": str(COMPILER), "PATH": "/usr/bin:/bin"}, timeout=600)
    return done.returncode, done.stdout + done.stderr


def check(label, tree, want, *extra):
    before = {p.relative_to(tree): p.read_bytes() for p in tree.rglob("*") if p.is_file()}
    code, reply = promote(tree, *extra)
    after = {p.relative_to(tree): p.read_bytes() for p in tree.rglob("*") if p.is_file()}
    if code == 0 or not all(w in reply for w in want):
        wrong.append(label)
        print(f"WRONG {label}: exit {code}, {reply[:400]}")
    if after != before:
        wrong.append(label + " wrote")
        print(f"WRONG {label}: it changed {sorted(set(after) ^ set(before) | {k for k in before if after.get(k) != before[k]})}")


with tempfile.TemporaryDirectory(dir=ROOT / "target") as temp:
    tree = Path(temp)
    (tree / "evolution").mkdir()
    for name in ("meta_manifest.json", "population.json"):
        shutil.copy(ROOT / "evolution" / name, tree / "evolution" / name)
    shutil.copy(ROOT / "evolution/policies/tax_and_triage.bfc", tree / "cand.bfc")
    (tree / "plan.json").write_text("{}\n")
    (tree / "results.json").write_text("{}\n")
    cap = ["E_META_PROMOTE_REJECTED", "opcode_cap_exceeded", "the language has 65 core opcodes", "max_core_opcodes is 62"]
    check("no measurement", tree, cap)
    (tree / "target/baifai").mkdir(parents=True)
    (tree / "target/baifai/metrics.json").write_text(json.dumps({"discovery": 495, "instructions": 65}) + "\n")
    check("measured", tree, cap)
    check("measured, written elsewhere", tree, cap, "--out", "out.json")
    manifest = json.loads((tree / "evolution/meta_manifest.json").read_text())
    manifest["tier0_constitution"]["max_core_opcodes"] = 65
    (tree / "evolution/meta_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    check("cap raised in the manifest", tree, ["E_META_PROMOTE_REJECTED", "E_META_CONSTITUTION_VIOLATION"])

if wrong:
    sys.exit(f"meta promote: {len(wrong)} wrong")
print("evolve meta promote refuses 65 core opcodes against Tier-0's 62, measured or not, writes nothing, and the cap can't be raised in the manifest")
