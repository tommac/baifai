"""Reconcile signed requests and exercise features with a specific rebuilt guest."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "target/release/baifai"
OUT = ROOT / "target/baifai/features"
GUEST = OUT.parent / "rebuilt.bf"


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def run(*args):
    proc = subprocess.run([CLI, *args, "--json"], cwd=OUT, text=True, stdout=subprocess.PIPE,
                          env=dict(os.environ, BAIFAI_COMPILER=str(GUEST)))
    if proc.returncode:
        raise RuntimeError(proc.stdout)
    return json.loads(proc.stdout)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    guest = hashlib.sha256(GUEST.read_bytes()).hexdigest()
    audit = json.loads(subprocess.check_output([CLI, "evolve", "quarantine", "--json"], cwd=ROOT))
    receipts = [json.loads(p.read_text()) for p in sorted(
        (ROOT / "evolution/epochs").glob("*/receipts/*.receipt.json"))]
    require(audit["passed"] and audit["manifest_signature_verified"] and
            audit["verified_epoch_receipts"] == len(receipts) > 0, "receipt audit failed")
    (OUT / "signed.json").write_text(json.dumps(receipts))
    cluster = run("evolve", "cluster", "--population", ROOT / "evolution/population.json",
                  "--genes-dir", ROOT / "genes", "--receipts", "signed.json")
    expected = json.loads((ROOT / "evolution/feedback_backlog.json").read_text())
    require(not cluster["rejected_by_population"] and cluster["backlog"] == expected["items"],
            "unreconciled signed requests, review the evolution backlog")
    population = json.loads((ROOT / "evolution/population.json").read_text())
    for row in cluster["backlog"]:
        if row["lifecycle_status"] == "active_gene":
            slug = row["proposed_gene_name"]
            require(slug in audit["validated_genes"] and
                    population["genes"][slug]["gene_id"] == row["resolved_by"], slug)

    modules = {}
    for source in ("examples/total_showcase.bfc", "examples/ultra_total.bfc", "evolution/features.bfc"):
        binary = Path(source).stem + ".bf"
        proof = run("build-total", ROOT / source, binary, "--no-cache")
        result = run("run", binary, "--no-cache", "--max-steps", "10000000")
        require(proof["total_proven"] and proof["guest"]["cross_checked"] and
                proof["guest"]["compiler_sha256"] == guest and
                proof["guest"]["program_id"] == proof["program_id"] == result["program_id"] and
                result["tests"] and all(t["status"] == "passed" for t in result["tests"]), source)
        modules[source] = dict(program=proof["program_id"], proven=len(proof["verification"]),
                               passed=len(result["tests"]))
    report = dict(compiler_sha256=guest, modules=modules, audited_genes=audit["validated_genes"],
                  signed_requests=cluster["backlog"], receipts=len(receipts))
    (OUT / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Reconciled {len(cluster['backlog'])} requests from {len(receipts)} signed receipts")
    print(json.dumps(modules))


if __name__ == "__main__":
    main()
