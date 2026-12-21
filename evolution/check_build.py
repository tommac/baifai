"""Reconcile signed requests, active genes, and local iteration proposals with a rebuilt guest."""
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


def env():
    return dict(os.environ, BAIFAI_COMPILER=str(GUEST))


def run(*args):
    proc = subprocess.run([CLI, *args, "--json"], cwd=OUT, text=True, stdout=subprocess.PIPE,
                          env=env())
    if proc.returncode:
        raise RuntimeError(proc.stdout)
    return json.loads(proc.stdout)


def run_expect_fail(*args):
    proc = subprocess.run([CLI, *args, "--json"], cwd=OUT, text=True, stdout=subprocess.PIPE,
                          env=env())
    require(proc.returncode != 0, f"expected failure for {args}")
    return json.loads(proc.stdout)


def parse_iterations():
    lines = [line.strip() for line in (ROOT / "evolution/ITERATIONS.md").read_text().splitlines()
             if line.strip().startswith("|")]
    require(len(lines) >= 3, "ITERATIONS.md table is missing entries")
    rows = []
    for line in lines[2:]:
        cells = [c.strip() for c in line.strip("|").split("|")]
        require(len(cells) == 4 and all(cells), f"malformed ITERATIONS.md row: {line}")
        rows.append(dict(iteration=cells[0], evidence=cells[1],
                         proposal_and_test=cells[2], status=cells[3]))
    return rows


def check_active_genes_on_guest(guest_sha):
    gene_wire = {
        "ir_version": 2,
        "name": "gene_exercise",
        "types": {"Vec2": {"tuple": ["i64", "i64"]}},
        "declarations": [
            {
                "k": "fn",
                "bind": "dot_q12",
                "in": ["&Vec2"],
                "out": "i64",
                "eff": [],
                "pre": {
                    "b": [{
                        "p": [],
                        "i": [
                            [[0, 1], "unp", "$0"],
                            [2, "ge", "%0", -4096],
                            [3, "le", "%0", 4096],
                            [4, "ge", "%1", -4096],
                            [5, "le", "%1", 4096],
                            [6, "and", "%2", "%3"],
                            [7, "and", "%4", "%5"],
                            [8, "and", "%6", "%7"],
                        ],
                        "t": ["ret", "%8"],
                    }]
                },
                "body": {
                    "b": [{
                        "p": [],
                        "i": [
                            [[0, 1], "unp", "$0"],
                            [2, "call", "@fp.mul_q12", "%0", "%1"],
                        ],
                        "t": ["ret", "%2"],
                    }]
                },
            },
            {
                "k": "test",
                "bind": "check_dot_q12",
                "in": [],
                "out": "unit",
                "eff": [],
                "body": {
                    "b": [{
                        "p": [],
                        "i": [
                            [0, "tup", 4096, 2048],
                            [1, "call", "@dot_q12", "%0"],
                            [2, "eq", "%1", 2048],
                            [3, "assert", "%2"],
                        ],
                        "t": ["ret", None],
                    }]
                },
            },
        ],
    }
    (OUT / "gene_exercise.wire.json").write_text(json.dumps(gene_wire))
    assembled = run(
        "assemble", "gene_exercise.wire.json", "gene_exercise.bf", "--verify", "--no-cache",
        "--genes-dir", ROOT / "genes",
        "--gene", "wire.type_aliases",
        "--gene", "wire.tuple_unpack",
        "--gene", "prelude.fixed_point",
        "--gene", "tactic.tuple_scalarize",
        "--gene", "tactic.tuple_bound_sampling",
    )
    require(assembled["success"] and assembled["guest"]["cross_checked"]
            and assembled["guest"]["compiler_sha256"] == guest_sha, "gene guest compile failed")
    certs = {r["alias"]: r["certificate"]["status"]
             for r in assembled["verification"] if "alias" in r}
    require(certs.get("dot_q12") == "proven", f"expected dot_q12 proven via genes, got {certs}")
    tested = run("run", "gene_exercise.bf", "--no-cache")
    require(tested["success"] and tested["tests"][0]["status"] == "passed", "gene test failed")
    return sorted(assembled.get("genes_exercised", []))


def check_iteration_evidence(guest_sha, iterations):
    by_name = {row["iteration"]: row for row in iterations}
    for required in ("Compiler rebuild", "Token pilot", "Pi scheduler",
                     "OS trial design", "Evolution feature audit"):
        require(required in by_name, f"missing iteration entry: {required}")

    # 1. Token pilot: derived guide is schema-backed and shorter than frozen brief guide.
    guide = run("schema", "--guide", "int")
    prompts = json.loads((ROOT / "bench/prompts.json").read_text())
    frozen_brief = prompts["guides"]["baifai-brief"]
    require(guide["derived_from_schema"] and guide["bytes"] < len(frozen_brief),
            "derived int guide is not shorter than frozen baifai-brief guide")

    # 2. Pi scheduler: out-of-range bit fields are rejected, and kernel.bfc has no raw >=256 masks.
    for bad_name, bad_expr in (("bad_hi.bfc", "(bits $0 63 2)"),
                               ("bad_zero.bfc", "(bits $0 0 0)"),
                               ("bad_put.bfc", "(putbits $0 64 1 1)")):
        (OUT / bad_name).write_text(f"!bf2 bad\nfn f 1:{bad_expr}\n")
        err = run_expect_fail("self-build", bad_name, "bad.bf", "--compiler", GUEST)
        require(err["diagnostics"][0]["code"] == "E_COMPACT_SYNTAX", bad_name)
    kernel_src = (ROOT / "experiments/pi3/kernel.bfc").read_text()
    require("bits" in kernel_src and "putbits" in kernel_src and "7936" not in kernel_src,
            "Pi kernel.bfc must use checked bits/putbits fields instead of raw decimal masks")

    # 3. OS trial design: short homogeneous signature produces byte-identical guest binary in fewer bytes.
    long_src = "!bf2 sig\nfn f(I I I I)->I:(+ (+ $0 $1) (+ $2 $3))\n"
    short_src = "!bf2 sig\nfn f 4:(+ (+ $0 $1) (+ $2 $3))\n"
    (OUT / "sig_long.bfc").write_text(long_src)
    (OUT / "sig_short.bfc").write_text(short_src)
    b_long = run("self-build", "sig_long.bfc", "sig_long.bf", "--compiler", GUEST, "--cross-check")
    b_short = run("self-build", "sig_short.bfc", "sig_short.bf", "--compiler", GUEST, "--cross-check")
    require(len(short_src) < len(long_src)
            and b_long["compiler_sha256"] == b_short["compiler_sha256"] == guest_sha
            and (OUT / "sig_long.bf").read_bytes() == (OUT / "sig_short.bf").read_bytes(),
            "short homogeneous signature failed byte-identity check")

    return dict(
        derived_int_guide_bytes=guide["bytes"],
        frozen_brief_guide_bytes=len(frozen_brief),
        short_sig_byte_identical=True,
    )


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

    exercised_genes = check_active_genes_on_guest(guest)

    modules = {}
    for source, has_tests in (
        ("examples/total_showcase.bfc", True),
        ("examples/ultra_total.bfc", True),
        ("evolution/features.bfc", True),
        ("examples/packed.bfc", True),
        ("experiments/pi3/kernel.bfc", False),
    ):
        binary = Path(source).stem + ".bf"
        proof = run("build-total", ROOT / source, binary, "--no-cache")
        require(proof["total_proven"] and proof["guest"]["cross_checked"] and
                proof["guest"]["compiler_sha256"] == guest and
                proof["guest"]["program_id"] == proof["program_id"], source)
        passed_tests = 0
        if has_tests:
            result = run("run", binary, "--no-cache", "--max-steps", "10000000")
            require(proof["program_id"] == result["program_id"] and
                    result["tests"] and all(t["status"] == "passed" for t in result["tests"]), source)
            passed_tests = len(result["tests"])
        modules[source] = dict(program=proof["program_id"], proven=len(proof["verification"]),
                               passed=passed_tests)

    iterations = parse_iterations()
    iteration_checks = check_iteration_evidence(guest, iterations)

    report = dict(
        compiler_sha256=guest,
        modules=modules,
        audited_genes=audit["validated_genes"],
        exercised_genes_on_guest=exercised_genes,
        signed_requests=cluster["backlog"],
        receipts=len(receipts),
        local_iterations=iterations,
        iteration_checks=iteration_checks,
    )
    (OUT / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Reconciled {len(cluster['backlog'])} signed requests ({len(receipts)} receipts) "
          f"and {len(iterations)} local iteration entries on guest {guest[:12]}")
    print(json.dumps(modules))


if __name__ == "__main__":
    main()
