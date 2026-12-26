"""Check or extend the record of every BAIFAI compiler version. See lineage/README.md.

This is a test harness. It never produces a compiler: `add` stores the source and the
guest-built binary that `make rebuild` left behind, and only after all checks pass.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LEDGER = HERE / "lineage.json"
HOST = next((p for p in (ROOT / "target/cli/baifai",) if p.exists()), ROOT / "target/release/baifai")
OUT = ROOT / "target/lineage"
WORK = None
SOURCE = ROOT / "compiler/compiler.bf2.json"
REBUILT = ROOT / "target/baifai/rebuilt.bf"
FILES = {"source": "compiler.json", "binary": "compiler.bf"}
PROOFS = ("Witness.lean", "Entry.lean", "labels.json")
FIELDS = {"version", "date", "summary", "previous", "source_sha256", "binary_sha256", "program_id",
          "expand_types", "functions", "tests", "safety"}
CHECKS = {
    "record": "the files match their digests, and the list of changed functions is right",
    "source": "an encoder that shares no code with BAIFAI turns the source into this exact binary",
    "rebuild": "the previous version compiles the source to this exact binary, and so does this one",
    "proof": "Lean accepts that the binary's instructions are the source's instructions",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def strict(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON key")
    return result


def entry_id(entry):
    """The digest that the next entry stores. It covers every field."""
    return sha(json.dumps(entry, sort_keys=True, separators=(",", ":")).encode())


def folder(entry):
    return HERE / f"v{entry['version']}"


def read(entry, part):
    data = (folder(entry) / FILES[part]).read_bytes()
    require(sha(data) == entry[part + "_sha256"],
            f"version {entry['version']}: {FILES[part]} does not match its digest")
    return data


def parse(text):
    """Every entry in order. Each one must name the digest of the one before."""
    ledger = json.loads(text, object_pairs_hook=strict)
    require(ledger.keys() == {"schema", "prover", "versions"} and ledger["schema"] == 1,
            "unknown ledger format")
    require(ledger["versions"], "empty ledger")
    previous = None
    for number, entry in enumerate(ledger["versions"], 1):
        require(entry.keys() == FIELDS, f"version {number}: wrong fields")
        require(type(entry["version"]) is int and entry["version"] == number,
                f"version {number} is missing or out of order")
        require(entry["previous"] == previous, f"version {number} does not follow version {number - 1}")
        require(isinstance(entry["summary"], str) and entry["summary"].strip(), f"version {number}: no summary")
        # Nothing here can check a safety proof yet, so no entry may claim one.
        require(entry["safety"] == "not proven", f"version {number}: unchecked safety claim")
        previous = entry_id(entry)
    return ledger


def prover():
    """The independent encoder and proof library, at the exact reviewed bytes."""
    default = ROOT / "target/BAIFAIProver"
    path = Path(os.environ.get("BAIFAI_PROVER") or
                (default if default.exists() else ROOT.parent / "BAIFAIProver")).resolve()
    for name, reviewed in parse(LEDGER.read_bytes())["prover"].items():
        require((path / name).is_file(),
                f"no BAIFAIProver at {path}. Clone https://github.com/tommac/BAIFAIProver there or set BAIFAI_PROVER")
        require(sha((path / name).read_bytes()) in reviewed, f"{path / name} is not a reviewed file")
    os.environ["BAIFAI_PROVER"] = str(path)
    for extra in (path / "tools", ROOT / "verification"):
        if str(extra) not in sys.path:
            sys.path.insert(0, str(extra))
    import correspondence
    return correspondence


def difference(old, new, kind):
    """Compare content IDs. An ID covers the function's body, contract, types and everything it calls."""
    ids = [{n: m.ids[n].hex() for n, d in m.nodes.items() if d["k"] == kind} if m else {} for m in (old, new)]
    both = ids[0].keys() & ids[1].keys()
    return {"total": len(ids[1]), "unchanged": sum(ids[0][n] == ids[1][n] for n in both),
            "changed": sorted(n for n in both if ids[0][n] != ids[1][n]),
            "added": sorted(ids[1].keys() - ids[0].keys()), "removed": sorted(ids[0].keys() - ids[1].keys())}


def check_record(entry, before):
    wire = prover()
    new = wire.Reconstruction(read(entry, "source"))
    old = wire.Reconstruction(read(before, "source")) if before else None
    read(entry, "binary")
    if before:
        read(before, "binary")
    require(new.program_id == entry["program_id"], "the source has another program ID")
    for field, kind in (("functions", "fn"), ("tests", "test")):
        found = difference(old, new, kind)
        require(found == entry[field], f"the recorded {field} are not the ones that differ. Found {json.dumps(found)}")
    f = entry["functions"]
    return (f"{f['total']} functions: {f['unchanged']} unchanged, {len(f['changed'])} changed, "
            f"{len(f['added'])} added, {len(f['removed'])} removed")


def check_source(entry, _):
    binary = read(entry, "binary")
    prover().verify(read(entry, "source"), binary)
    return f"{len(binary):,} bytes match"


def host(*args):
    require(HOST.exists(), "no BAIFAI command. Run make rebuild")
    done = subprocess.run([HOST, *args, "--json"], cwd=ROOT, capture_output=True, text=True)
    require(done.returncode == 0, (done.stdout + done.stderr)[-1500:])


def compile_with(entry, compiler, expand):
    """Compile an entry's source with another entry's binary. Return the guest's bytes."""
    read(entry, "source"), read(compiler, "binary")
    source, image = folder(entry) / FILES["source"], folder(compiler) / FILES["binary"]
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUT) as temp:
        built = Path(temp) / "built.bf"
        if expand:
            # The older compiler can't read a type pool. The host writes the types out in full first.
            host("bootstrap", "--wire", source, "--seed", image, "--output-stage2", built)
        else:
            host("self-build", source, built, "--compiler", image, "--cross-check")
        return built.read_bytes()


def check_rebuild(entry, before):
    binary = read(entry, "binary")
    require(compile_with(entry, entry, False) == binary, "it does not reproduce itself")
    if not before:
        return "it reproduces itself. No earlier version exists"
    require(compile_with(entry, before, entry["expand_types"]) == binary,
            f"version {before['version']} builds something else")
    return f"version {before['version']} builds it, and it reproduces itself"


def check_proof(entry, _):
    published = [(folder(entry) / name).read_bytes() for name in PROOFS]
    regions, fresh = certify(entry)
    for name, old, new in zip(PROOFS, published, fresh):
        require(old == new, f"the published {name} is not the one this source and binary give")
    return f"{regions} code regions and the compiler entry"


def semantics():
    """The certificate tools, in a folder of this run's own. Two runs at once must not share files."""
    global WORK
    prover()
    import run
    if WORK is None:
        OUT.mkdir(parents=True, exist_ok=True)
        WORK = tempfile.TemporaryDirectory(prefix="proof-", dir=OUT)
        run.OUT = Path(WORK.name)
    return run


def certify(entry):
    """Make the certificate again from the source and binary, and check it in Lean."""
    run = semantics()
    work = Path(tempfile.mkdtemp(prefix=f"v{entry['version']}-", dir=run.OUT))
    source, image = folder(entry) / FILES["source"], folder(entry) / FILES["binary"]
    result, _, binary = run.certify(work, image, source)
    require(binary == read(entry, "binary"), "the certificate is about another binary")
    run.prove_entry(work, source.read_bytes(), binary)
    return result["regions"], [(work / name).read_bytes() for name in PROOFS]


def check(entries, wanted, names):
    """Run the named checks of each wanted version at the same time. Report every result."""
    if "proof" in names:
        capture = ROOT / "target/release/examples/capture"
        require(shutil.which("lean"), "no Lean. Install elan from https://github.com/leanprover/elan")
        require(capture.exists(), "no capture tool. Run make lineage, or cargo build --release --example capture")
        semantics().libraries()
    failed = False
    with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        jobs = {(n, name): pool.submit(globals()["check_" + name], entries[n - 1], entries[n - 2] if n > 1 else None)
                for n in wanted for name in names}
        for n in wanted:
            entry = entries[n - 1]
            print(f"Version {n}  {entry['date']}  {entry['binary_sha256'][:16]}  {entry['summary']}")
            for name in CHECKS:
                if name not in names:
                    print(f"  {name:8} NOT RUN")
                    continue
                try:
                    print(f"  {name:8} pass     {jobs[n, name].result()}", flush=True)
                except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
                    failed = True
                    print(f"  {name:8} FAIL     {error}", flush=True)
            print("  safety   NONE     no proof here that these functions are safe, or correct for every input")
    return not failed


def agrees_with_git(entries):
    """Published entries are final. Compare with the ledger in the last commit and on the main branch."""
    for ref in ("HEAD", "origin/main"):
        old = subprocess.run(["git", "show", f"{ref}:lineage/lineage.json"], cwd=ROOT, capture_output=True)
        if old.returncode:
            continue  # No Git, no such branch, or no ledger there yet.
        committed = parse(old.stdout)["versions"]
        shared = min(len(committed), len(entries))
        require(committed[:shared] == entries[:shared], f"an entry already in {ref} was changed")
        require(ref != "HEAD" or len(committed) <= len(entries), "an entry already in HEAD was removed")


def tip(binary, source=SOURCE):
    """The build rule. The compiler that was just built must be the newest recorded version."""
    entries = parse(LEDGER.read_bytes())["versions"]
    agrees_with_git(entries)
    for entry in entries:
        for part in FILES:
            read(entry, part)
        for name in PROOFS:
            require((folder(entry) / name).is_file(), f"version {entry['version']}: {name} is missing")
    last = entries[-1]
    if (sha(source.read_bytes()), sha(binary.read_bytes())) != (last["source_sha256"], last["binary_sha256"]):
        raise ValueError(f"the compiler differs from version {last['version']}, the newest one recorded. "
                         'If the change is meant to stay, run: make lineage-add NOTE="what changed and why"')
    print(f"lineage: this is version {last['version']}, tip {entry_id(last)[:16]}")


def add(summary):
    """Record the compiler that `make rebuild` just built. Write nothing unless all checks pass."""
    ledger = parse(LEDGER.read_bytes())
    entries = ledger["versions"]
    agrees_with_git(entries)
    wire = prover()
    last, source, binary = entries[-1], SOURCE.read_bytes(), REBUILT.read_bytes()
    require(sha(source) != last["source_sha256"], f"version {last['version']} already records this source")
    require(wire.encode(source) == binary, "rebuilt.bf is not built from this source. Run make rebuild first")
    new = wire.Reconstruction(source)
    old = wire.Reconstruction(read(last, "source"))
    entry = {"version": last["version"] + 1, "date": datetime.date.today().isoformat(), "summary": summary.strip(),
             "previous": entry_id(last), "source_sha256": sha(source), "binary_sha256": sha(binary),
             "program_id": new.program_id, "expand_types": False,
             "functions": difference(old, new, "fn"), "tests": difference(old, new, "test"), "safety": "not proven"}
    text = json.dumps({**ledger, "versions": [*entries, entry]}, indent=1) + "\n"
    parse(text)
    target = folder(entry)
    target.mkdir()
    try:
        (target / FILES["source"]).write_bytes(source)
        (target / FILES["binary"]).write_bytes(binary)
        semantics().libraries()
        for name, data in zip(PROOFS, certify(entry)[1]):
            (target / name).write_bytes(data)
        require(check([*entries, entry], [entry["version"]], list(CHECKS)), "not recorded")
    except BaseException:
        shutil.rmtree(target)
        raise
    draft = LEDGER.with_suffix(".tmp")
    draft.write_text(text)
    draft.replace(LEDGER)
    print(f"Recorded version {entry['version']}, tip {entry_id(entry)}. Commit lineage/ with the compiler change.")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("check", help="check every version, or only the ones named")
    one.add_argument("versions", nargs="*", type=int)
    one.add_argument("--only", nargs="+", choices=CHECKS, help="run some checks and report the others as not run")
    commands.add_parser("tip", help="require a built compiler to be the newest version").add_argument("binary", type=Path)
    commands.add_parser("add", help="record a new version").add_argument("summary")
    args = parser.parse_args()
    if args.command == "tip":
        return tip(args.binary)
    if args.command == "add":
        return add(args.summary)
    entries = parse(LEDGER.read_bytes())["versions"]
    wanted = sorted(set(args.versions)) or list(range(1, len(entries) + 1))
    require(all(1 <= n <= len(entries) for n in wanted), f"versions run from 1 to {len(entries)}")
    names = args.only or list(CHECKS)
    passed = check(entries, wanted, names)
    print(f"Tip {entry_id(entries[-1])}")
    require(passed, "FAILED")
    print(f"{len(wanted)} of {len(entries)} versions passed {', '.join(n for n in CHECKS if n in names)}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
        sys.exit(f"lineage: {error}")
