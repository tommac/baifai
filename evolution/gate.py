"""Mandatory promotion pipeline. The release CLI passes the canonical candidate on stdin."""
import datetime
import fcntl
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile

from check_build import CLI, GUEST, ROOT, require
from metrics import OUTPUT, sha

HERE = ROOT / "evolution"
OUT = ROOT / "target/promotion"
PIN = (HERE / "prover.lock").read_text().strip()
LOCAL = ROOT / "target/BAIFAIProver"
PROVER = Path(os.environ.get("BAIFAI_PROVER", LOCAL if (LOCAL / ".git").exists()
                             else ROOT.parent / "BAIFAIProver")).resolve()


def git(folder, *args):
    return subprocess.check_output(["git", "-C", folder, *args], text=True).strip()


def command(*cmd):
    print("gate>", *cmd, file=sys.stderr, flush=True)
    subprocess.run(cmd, cwd=ROOT, stdout=sys.stderr, check=True)


def validate(candidate, live):
    require(candidate["require_signed_receipts"] is True, "unsigned voting is forbidden")
    require(candidate["manifest_sha256"] == live["manifest_sha256"] or
            (candidate["prev_manifest_sha256"] == live["manifest_sha256"]
             and candidate["epoch"] >= live["epoch"]), "proposal is not based on the current population")
    require(candidate["repository"] == live["repository"], "repository changed")
    require(candidate["trusted_root_pubkeys"] == live["trusted_root_pubkeys"],
            "root rotation requires separate governance review")
    require(candidate["genes"] == live["genes"], "add and test new gene profiles before promotion")
    champs = [s for s, row in candidate["strains"].items() if row["status"] == "champion"]
    require(champs == [candidate["champion_strain_id"]], "need exactly one champion")
    for sid, row in candidate["strains"].items():
        genes = row["genes"]
        require(row["strain_id"] == sid and len(set(genes)) == len(genes)
                and set(genes) <= candidate["genes"].keys(), "invalid strain")


def validate_parent(live):
    # A checked-in candidate must descend from the base ledger, even if it
    # carries a self-consistent signature under a different set of roots.
    base = os.environ.get("BAIFAI_BASE_REVISION")
    if not base:
        return
    require(re.fullmatch(r"[0-9a-f]{40}", base), "invalid parent revision")
    previous = json.loads(git(ROOT, "show", base + ":evolution/population.json"))
    validate(live, previous)


def pinned_prover(work):
    require(PROVER.is_dir() and git(PROVER, "rev-parse", "HEAD") == PIN
            and git(PROVER, "rev-parse", "HEAD^{tree}") == "f28d344a9043b2065dbf770e1c952e4b5a1267cc"
            and not git(PROVER, "status", "--porcelain", "--untracked-files=all"),
            "missing, modified or unreviewed BAIFAIProver checkout")
    # Execute only files from the immutable tree, excluding ignored Python,
    # Cargo and Lean artifacts left in the independent checkout.
    # Prover embeds CARGO_MANIFEST_DIR to locate its audit driver. Reusing
    # the previous Cargo target could execute a driver from an older tree.
    source = work / "prover-source"
    source.mkdir()
    archive = subprocess.check_output(["git", "-C", PROVER, "archive", PIN])
    subprocess.run(["tar", "-x", "-C", source], input=archive, check=True)
    build = work / "prover-target"
    os.environ["BAIFAI_PROVER"] = str(source)
    os.environ["BAIFAI_PROVER_TARGET"] = str(build)
    command(sys.executable, "-B", "verification/run.py", "pi3", "examples/packed.bfc", "compiler")
    return build / "release/baifaiprover"


def probe(folder, genes, digest):
    # Same calculation with each exact combination of candidate extensions.
    # Use the same input on all profiles, including the baseline without genes.
    aliases = "wire.type_aliases" in genes
    unpack = "wire.tuple_unpack" in genes
    pair = {"tuple": ["i64", "i64"]}
    body = [[[0, 1], "unp", "$0"]] if unpack else [[0, "proj", 0, "$0"], [1, "proj", 1, "$0"]]
    if "prelude.fixed_point" in genes:
        body.append([2, "call", "@fp.mul_q12", "%0", "%1"])
    else:
        body.append([2, "shr", "%0", 1])
    if "prelude.math_ext" in genes:
        body.append([3, "call", "@std.abs_clamped", "%2"])
    else:
        body.append([3, "wsub", 0, "%2"])
    source = {"ir_version": 2, "name": "probe", "declarations": [
        {"k": "fn", "bind": "magnitude", "in": ["&Pair" if aliases else pair],
         "out": "i64", "eff": [], "body": {"b": [{"p": [], "i": body, "t": ["ret", "%3"]}]}},
        {"k": "test", "bind": "check", "in": [], "out": "unit", "eff": [],
         "body": {"b": [{"p": [], "i": [[0, "tup", -4096, 2048], [1, "call", "@magnitude", "%0"],
                                         [2, "eq", "%1", 2048], [3, "assert", "%2"]], "t": ["ret", None]}]}}]}
    if aliases:
        source["types"] = {"Pair": pair}
    path, binary = folder / "probe.json", folder / "probe.bf"
    path.write_text(json.dumps(source, separators=(",", ":")))
    def cli(*args):
        return subprocess.check_output([CLI, *args, "--no-cache", "--json"], cwd=folder)
    flags = ["--genes-dir", ROOT / "genes", *(arg for slug in genes for arg in ("--gene", slug))]
    build = json.loads(cli("assemble", path, binary, *flags))
    tests = json.loads(cli("run", binary))
    require(build["guest"]["cross_checked"] and build["guest"]["compiler_sha256"] == digest
            and tests["program_id"] == build["program_id"] and tests["success"]
            and [t["status"] for t in tests["tests"]] == ["passed"], "strain probe failed")
    if any(g.startswith("tactic.") for g in genes):
        reports = json.loads(cli("verify", GUEST.parent / "features/ray.bf", "--max-cases", "32", *flags))["reports"]
        require(reports and all(r["certificate"]["status"] in ("proven", "bounded_pass")
                                for r in reports), "verification regression")
    lowered = folder / "lowered.json"
    lowered.write_bytes(cli("inspect", binary, "--source").strip())
    require(sha(lowered.read_bytes()) == build["guest"]["wire_sha256"], "wire drift")
    return dict(wire_sha256=sha(lowered.read_bytes()), binary_sha256=sha(binary.read_bytes()))


def independent(profiles, digest, work):
    binary = pinned_prover(work)
    semantics = ROOT / "target/semantics"
    rows = regions = 0
    subjects = [("compiler", "compiler/compiler.bf2.json"), ("pi3", "experiments/pi3/kernel.bfc"),
                ("extra-" + sha((ROOT / "examples/packed.bfc").read_bytes()), "examples/packed.bfc")]
    for name, source in subjects:
        proof = json.loads((semantics / name / "verified.json").read_text())
        require(proof["compiler_sha256"] == digest and proof["source_sha256"] == sha((ROOT / source).read_bytes())
                and proof["regions"] == proof["lean_regions"] > 0 and proof["replay_rows"] > 0
                and (name != "compiler" or proof["output_sha256"] == digest), "wrong prover subject")
        rows += proof["replay_rows"]
        regions += proof["lean_regions"]
    # The independent interpreter can replay anonymous prelude nodes too.
    # The named-source Lean translation does not cover these additional probes.
    for folder, profile in profiles.items():
        record = folder / "record"
        command(binary, "record", GUEST, folder / "lowered.json", "--out", record, "--compress")
        command(binary, "check", record)
        trace = json.loads((record / "result.json").read_text())
        require(trace["status"] == "returned" and trace["rows"] > 0 and
                sha((record / "output.bf").read_bytes()) == profile["binary_sha256"] and
                sha((record / "compiler.bf").read_bytes()) == digest and
                sha((record / "input").read_bytes()) == profile["wire_sha256"], "profile replay mismatch")
        profile["replay_rows"] = trace["rows"]
        rows += trace["rows"]
    return rows, regions


def revision():
    require(not git(ROOT, "status", "--porcelain", "--untracked-files=all"),
            "commit the proposed changes before checking eligibility")
    return git(ROOT, "rev-parse", "HEAD")


def check(candidate, work):
    commit = revision()
    live = json.loads((HERE / "population.json").read_text())
    validate_parent(live)
    validate(candidate, live)
    host = sha(CLI.read_bytes())
    os.environ["BAIFAI_COMPILER"] = str(GUEST)
    command("make", "rebuild", f"PYTHON={sys.executable}")
    digest = sha(GUEST.read_bytes())
    require(digest == sha((GUEST.parent / "next.bf").read_bytes()), "self-compile mismatch")
    command(sys.executable, "-B", "os/verify.py")
    profiles = {}
    for sid, row in candidate["strains"].items():
        if row["status"] not in ("active", "champion"):
            continue
        folder = work / str(len(profiles))
        folder.mkdir()
        profiles[folder] = dict(strain=sid, **probe(folder, row["genes"], digest))
    command(sys.executable, "-B", "evolution/metrics.py")
    command(sys.executable, "-B", "evolution/test_forms.py")
    command(sys.executable, "-B", "bench/without_rust.py", "bench/os/packed.py")  # a recorded script, which names the former Rust command
    require(json.loads((ROOT / "target/bench/os/packed.json").read_text()) ==
            json.loads((ROOT / "bench/os/packed-results.json").read_text()), "packed benchmark drift")
    metrics = json.loads(OUTPUT.read_text())
    forms = json.loads((ROOT / "target/bench/forms.json").read_text())
    metrics["dictionary"] = {k: forms["followup"][k] for k in ("original", "shared", "standalone")}
    require(metrics["dictionary"]["shared"] < metrics["dictionary"]["original"],
            "no shared dictionary benefit on follow-up")
    require(metrics["guest_sha256"] == digest, "metrics from different guest")
    rows, regions = independent(profiles, digest, work)
    require(revision() == commit and sha(CLI.read_bytes()) == host and sha(GUEST.read_bytes()) == digest,
            "source or executable changed during verification")
    gate = dict(manifest_sha256=candidate["manifest_sha256"], rows=rows, regions=regions,
                profiles=list(profiles.values()), eligible=True)
    return dict(date=datetime.date.today().isoformat(), revision=commit, prover_revision=PIN,
                gate=gate, **metrics)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "lock").open("a") as lock, tempfile.TemporaryDirectory(dir=OUT) as d:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        receipt = OUT / "latest.json"
        receipt.unlink(missing_ok=True)
        result = check(json.load(sys.stdin), Path(d))
        tmp = Path(d) / "receipt.json"
        tmp.write_text(json.dumps(result, indent=2) + "\n")
        tmp.replace(receipt)
        print(json.dumps(result))
