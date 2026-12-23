"""Rebuild the proof checker, audit recordings and check each guest region in Lean."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "target/semantics"
PROVER = Path(os.environ.get("BAIFAI_PROVER", ROOT.parent / "BAIFAIProver")).resolve()
sys.path.insert(0, str(PROVER / "tools"))
import correspondence as bf
import driver
import passcheck
import witness

GUEST = ROOT / "target/baifai/rebuilt.bf"
COMPILER = ROOT / "compiler/compiler.bf2.json"
HOST = ROOT / "target/release/baifai"
PROVER_TARGET = Path(os.environ.get("BAIFAI_PROVER_TARGET", OUT / "prover")).resolve()
P = PROVER_TARGET / "release/baifaiprover"
TOOLCHAIN = (PROVER / "formal/lean-toolchain").read_text().strip()
CASES = {"core": "examples/core.wire.json", "io": "examples/io.wire.json",
         "pi3": "experiments/pi3/kernel.bfc", "raytracer": "examples/raytracer.wire.json",
         "renamed": "verification/renamed.json", "scc": "verification/scc.json",
         "compiler": "compiler/compiler.bf2.json"}


def run(*args):
    return subprocess.check_output(args, cwd=ROOT, env=dict(os.environ, LEAN_PATH=str(OUT),
                                   PYTHONDONTWRITEBYTECODE="1"))


def digest(b):
    return hashlib.sha256(b).hexdigest()


def load(file):
    return json.loads(file.read_bytes(), object_pairs_hook=bf.obj)


def lean(src, count=None, output=None):
    cmd = ["lean", "+" + TOOLCHAIN, "-R", src.parent if not output else output[0]]
    if output:
        cmd.extend(["-o", output[1]])
    p = subprocess.run([*cmd, src], env=dict(os.environ, LEAN_PATH=str(OUT)),
                       text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (src.parent if count is not None else OUT).joinpath(src.stem + ".log").write_text(p.stdout)
    if p.returncode:
        raise ValueError(p.stdout[:2500])
    claims = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                        p.stdout, re.M)
    for name, deps in claims:
        bf.require(set(deps.split(", ")) <= {"", "propext", "Classical.choice", "Quot.sound"},
                   f"unapproved dependencies for {name}: {deps}")
    if count is not None:
        bf.require({n for n, _ in claims} == {"program", *(f"region{i}" for i in range(count))},
                   "incomplete Lean proof inventory")
    return claims


def prepare():
    dest = OUT / "BAIFAIProver"
    dest.mkdir(parents=True, exist_ok=True)
    run("cargo", "build", "--locked", "--offline", "--release", "--example", "capture")
    run("cargo", "build", "--locked", "--offline", "--release", "--manifest-path",
        PROVER / "Cargo.toml", "--target-dir", PROVER_TARGET)
    formal = PROVER / "formal"
    for name in ["Trace", "Rename", "Pipeline"]:
        lean(formal / f"BAIFAIProver/{name}.lean", output=(formal, dest / f"{name}.olean"))
    claims = lean(ROOT / "verification/Preservation.lean",
                  output=(ROOT / "verification", OUT / "Preservation.olean"))
    bf.require(len(claims) == 4, "incomplete proof inventory")
    # The audited Pipeline.exact_current is for the maintained compiler only.
    os.environ["BAIFAIPROVER"] = str(P)
    driver.bind_pilot(formal)
    bf.require(GUEST.read_bytes() == bf.encode((PROVER / "fixtures/current.bf2.json").read_bytes()),
               "guest outside the pinned BAIFAIProver entry proof")


def verify(name, path):
    folder = OUT / name
    folder.mkdir(exist_ok=True)
    receipt = folder / "verified.json"
    receipt.unlink(missing_ok=True)
    published = folder / "verified.bf"
    published.unlink(missing_ok=True)
    input_hash = digest(path.read_bytes())
    run(ROOT / "target/release/examples/capture", GUEST, path, folder)
    source = (folder / "source.json").read_bytes()
    binary = (folder / "output.bf").read_bytes()
    build = load(folder / "build.json")
    bf.require(input_hash == build.get("source_sha256", build["wire_sha256"]), "source changed")
    bf.require(build["compiler_sha256"] == digest(GUEST.read_bytes())
               and build["wire_sha256"] == digest(source) and build["sha256"] == digest(binary),
               "source, compiler or guest bytes changed")
    parsed, linked, checked = [load(folder / f"{s}.json") for s in ["parsed", "linked", "checked"]]
    result = passcheck.validate(source, parsed, linked, checked, binary)
    decoded = run(HOST, "inspect", folder / "output.bf", "--source", "--no-cache")
    (folder / "decoded.json").write_bytes(decoded)
    count = witness.emit(folder, source, parsed, linked, checked, binary, decoded)
    bf.require(count == result["regions"] > 0, "missing region proof")
    lean(folder / "Witness.lean", count)
    record = folder / "record"
    if record.exists() and ((record / "input").read_bytes() != source or
                            (record / "compiler.bf").read_bytes() != GUEST.read_bytes()):
        record = folder / ("record-" + digest(source + GUEST.read_bytes()))
    if not record.exists():
        run(P, "record", GUEST, folder / "source.json", "--out", record, "--compress")
    bf.require((record / "input").read_bytes() == source and
               (record / "compiler.bf").read_bytes() == GUEST.read_bytes(),
               "record input mismatch")
    (folder / "audit.log").write_bytes(run(P, "audit", record, "--compiler-source", COMPILER))
    trace = load(record / "result.json")
    bf.require(trace["status"] == "returned" and (record / "output.bf").read_bytes() == binary
               and trace["steps"] == build["compile_steps"]
               and trace["contract_steps"] == build["contract_steps"], "replay mismatch")
    (folder / "passes.txt").write_bytes(run(P, "passes", record))
    result.update(case=name, source_sha256=input_hash, replay_rows=trace["rows"],
                  compiler_sha256=build["compiler_sha256"], library_theorem="program",
                  lean_toolchain=TOOLCHAIN, labels_sha256=digest((folder / "labels.json").read_bytes()),
                  wire_sha256=digest(source), output_sha256=digest(binary), lean_regions=count,
                  witness_sha256=digest((folder / "Witness.lean").read_bytes()))
    receipt.write_text(json.dumps(result, indent=2) + "\n")
    (folder / "verified.tmp").write_bytes(binary)
    (folder / "verified.tmp").replace(published)
    print(f"{name}: {count} region proofs, {trace['rows']:,} rows replayed, {len(binary):,} guest bytes",
          flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", nargs="*", help="case names or additional .json/.bfc paths")
    args = parser.parse_args()
    if not args.cases:
        (OUT / "results.json").unlink(missing_ok=True)
    prepare()
    results = []
    for case in args.cases or CASES:
        if case in CASES:
            name, path = case, ROOT / CASES[case]
        else:
            path = Path(case).resolve(strict=True)
            name = "extra-" + digest(path.read_bytes())
        results.append(verify(name, path))
    if not args.cases:
        (OUT / "results.json").write_text(json.dumps(results, indent=2) + "\n")
