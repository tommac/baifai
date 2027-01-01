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
import capture
import correspondence as bf
import passcheck
import witness

GUEST = ROOT / "target/baifai/rebuilt.bf"
COMPILER = ROOT / "compiler/compiler.bf2.json"
HOST = ROOT / "target/cli/baifai"
FULL = ["--full"]  # without it the command only counts what is proven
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


def lean(src, names, output=None):
    """Compile one file and require exactly these audited theorems, without extra axioms."""
    cmd = ["lean", "+" + TOOLCHAIN, "-j1", "-R", src.parent if not output else output[0]]
    if output:
        cmd.extend(["-o", output[1]])
    p = subprocess.run([*cmd, src], env=dict(os.environ, LEAN_PATH=str(OUT)),
                       text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (OUT if output else src.parent).joinpath(src.stem + ".log").write_text(p.stdout)
    if p.returncode:
        raise ValueError(p.stdout[:2500])
    claims = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                        p.stdout, re.M)
    for name, deps in claims:
        bf.require(set(deps.split(", ")) <= {"", "propext", "Classical.choice", "Quot.sound"},
                   f"unapproved dependencies for {name}: {deps}")
    bf.require(sorted(n for n, _ in claims) == sorted(names), "incomplete Lean proof inventory")


def libraries():
    """Compile the pinned proof libraries that every certificate imports."""
    dest = OUT / "BAIFAIProver"
    dest.mkdir(parents=True, exist_ok=True)
    formal = PROVER / "formal"
    for name in ["Trace", "Rename", "Pipeline"]:
        src = formal / f"BAIFAIProver/{name}.lean"
        claims = re.findall(r"^#print axioms (\S+)$", src.read_text(), re.M)
        lean(src, [f"BAIFAIProver.{name}." + c for c in claims], output=(formal, dest / f"{name}.olean"))
    lean(ROOT / "verification/Preservation.lean",
         ["BAIFAIProver.Validated." + c for c in ("library_correct", "record_pinned", "all_prefixes", "returns_iff", "pipeline")],
         output=(ROOT / "verification", OUT / "Preservation.olean"))


def prove_entry(folder, source, image):
    """Prove that this compiler's entry makes the four calls of the pipeline model, in order."""
    (folder / "Entry.lean").write_text(witness.entry(source, image))
    lean(folder / "Entry.lean", ["entry"])


def register_inputs(folder):
    return {name: digest(path.read_bytes()) for name, path in (
        ("witness", folder / "Witness.lean"), ("labels", folder / "labels.json"),
        ("proof", ROOT / "tests/vm_registers.lean"), ("combined", folder / "ListRegisters.lean"))}


def prove_registers(folder, count):
    """Attach the slot simulation to this build's program in the same kernel run.

    Keep the original generated witness unchanged for lineage comparisons.
    No cached Witness.olean or prior compiler result is an input.
    """
    original = (folder / "Witness.lean").read_bytes()
    labels = (folder / "labels.json").read_bytes()
    template = (ROOT / "tests/vm_registers.lean").read_bytes()
    proof = template.decode()
    bf.require(proof.startswith("import Witness\n"), "register proof must consume the fresh witness")
    combined = folder / "ListRegisters.lean"
    data = original + b"\n" + template.split(b"\n", 1)[1]
    combined.write_bytes(data)
    expected = dict(witness=digest(original), labels=digest(labels), proof=digest(template), combined=digest(data))
    bf.require(register_inputs(folder) == expected, "inconsistent proof inputs")
    names = ("descent", "padding", "writeSlot", "correctRead", "reads", "edge", "instruction",
             "prefixes", "observed", "compiler", "missingRead")
    lean(combined, ["program", *(f"region{i}" for i in range(count)),
                    *("VMRegisters." + name for name in names)])
    bf.require(register_inputs(folder) == expected, "proof inputs changed during kernel check")
    return expected


def certify(folder, guest, path, *, evidence=None):
    """Compile `path` with `guest`, compare every pass and prove each region in Lean."""
    wire = path
    if path.suffix != ".json":
        wire = folder / "lowered.json"
        run(HOST, "self-build", path, folder / "lowered.bf", "--compiler", GUEST, "--cross-check", "--json")
        wire.write_bytes(run(HOST, "inspect", folder / "lowered.bf", "--source", "--no-cache").strip())
    binary = capture.passes(guest, wire, folder)
    source = (folder / "source.json").read_bytes()
    parsed, linked, checked = [load(folder / f"{s}.json") for s in ["parsed", "linked", "checked"]]
    result = passcheck.validate(source, parsed, linked, checked, binary)
    decoded = run(HOST, "inspect", folder / "output.bf", "--source", "--no-cache")
    (folder / "decoded.json").write_bytes(decoded)
    count = witness.emit(folder, source, parsed, linked, checked, binary, decoded)
    bf.require(count == result["regions"] > 0, "missing region proof")
    checked_inputs = prove_registers(folder, count)
    if evidence is not None:
        evidence.update(checked_inputs)
    return result, source, binary


def prepare():
    # Some revisions of the Prover are Rust programs and some are C programs.
    if (PROVER / "Cargo.toml").exists():
        run("cargo", "build", "--locked", "--offline", "--release", "--manifest-path",
            PROVER / "Cargo.toml", "--target-dir", PROVER_TARGET)
    else:
        run("make", "-C", PROVER, "build", f"TARGET_DIR={PROVER_TARGET}")
    libraries()
    import driver
    import passes
    os.environ["BAIFAIPROVER"] = str(P)
    driver.bind_pilot(PROVER / "formal")
    # The audited Pipeline.exact_latest is for this compiler only. Another one needs a
    # reviewed Prover revision first, also when its entry has the same shape.
    bf.require(GUEST.read_bytes() == bf.encode((PROVER / "fixtures/latest.bf2.json").read_bytes()),
               "guest outside the pinned BAIFAIProver entry proof")
    # Prove the entry again with the model here, then let the pass index accept it.
    folder = OUT / "guest"
    folder.mkdir(exist_ok=True)
    prove_entry(folder, COMPILER.read_bytes(), GUEST.read_bytes())
    passes.COMPILERS.add(digest(GUEST.read_bytes()))


def verify(name, path):
    folder = OUT / name
    folder.mkdir(exist_ok=True)
    receipt = folder / "verified.json"
    receipt.unlink(missing_ok=True)
    published = folder / "verified.bf"
    published.unlink(missing_ok=True)
    input_hash = digest(path.read_bytes())
    evidence = {}
    compiler = digest(GUEST.read_bytes())
    result, source, binary = certify(folder, GUEST, path, evidence=evidence)
    # The same input through the whole command, which has to give the bytes that the passes gave one by one.
    build = json.loads(run(HOST, "self-build", path, folder / "built.bf", "--compiler", GUEST, "--cross-check", "--json"))
    bf.require(build["success"] is True and build["cross_checked"] is True and build["partial"] is False
               and build["program_id"] == result["program_id"] and (folder / "built.bf").read_bytes() == binary,
               "incomplete guest build or output mismatch")
    bf.require(input_hash == build.get("source_sha256", build["wire_sha256"]), "source changed")
    bf.require(build["compiler_sha256"] == digest(GUEST.read_bytes())
               and build["wire_sha256"] == digest(source) and build["sha256"] == digest(binary),
               "source, compiler or guest bytes changed")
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
    bf.require(trace["status"] == "returned" and (record / "output.bf").read_bytes() == binary, "replay mismatch")
    import passes
    calls = passes.index(record)
    bf.require(calls, "missing pass index")
    (folder / "passes.txt").write_text(calls)
    bf.require(register_inputs(folder) == evidence and digest(path.read_bytes()) == input_hash
               and compiler == digest(GUEST.read_bytes()), "proof inputs changed before publication")
    result.update(case=name, source_sha256=input_hash, replay_rows=trace["rows"],
                  compiler_sha256=build["compiler_sha256"], library_theorem="program",
                  lean_toolchain=TOOLCHAIN, labels_sha256=evidence["labels"],
                  wire_sha256=digest(source), output_sha256=digest(binary), lean_regions=result["regions"],
                  witness_sha256=evidence["witness"])
    receipt.write_text(json.dumps(result, indent=2) + "\n")
    (folder / "verified.tmp").write_bytes(binary)
    (folder / "verified.tmp").replace(published)
    print(f"{name}: {result['regions']} region proofs, {trace['rows']:,} rows replayed, {len(binary):,} guest bytes",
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
