"""Exercise optional features without enabling them in the stable strain."""
import json
import sys

sys.dont_write_bytecode = True
from check_build import GUEST, OUT, ROOT, require, run


def main():
    audit = json.loads((OUT / "report.json").read_text())
    population = json.loads((ROOT / "evolution/population.json").read_text())
    pins = {slug: gene["gene_id"] for slug, gene in population["genes"].items()}
    require(set(pins) == set(audit["audited_genes"]), "catalog drift")
    # Compile one linked v2 graph that needs both prelude capsules, aliases and tuple unpack.
    # An input of -1.0 Q12 times 0.5 must produce an absolute value of 0.5.
    source = {
        "ir_version": 2, "name": "prelude_probe", "types": {"Pair": {"tuple": ["i64", "i64"]}},
        "declarations": [
            {"k": "fn", "bind": "magnitude", "in": ["&Pair"], "out": "i64", "eff": [],
             "body": {"b": [{"p": [], "i": [
                 [[0, 1], "unp", "$0"], [2, "call", "@fp.mul_q12", "%0", "%1"],
                 [3, "call", "@std.abs_clamped", "%2"]], "t": ["ret", "%3"]}]}},
            {"k": "test", "bind": "mixed", "in": [], "out": "unit", "eff": [],
             "body": {"b": [{"p": [], "i": [
                 [0, "tup", -4096, 2048], [1, "call", "@magnitude", "%0"],
                 [2, "eq", "%1", 2048], [3, "assert", "%2"]], "t": ["ret", None]}]}},
        ]}
    (OUT / "mixed.json").write_text(json.dumps(source))
    common = ["--genes-dir", ROOT / "genes", "--no-cache"]
    built = run("assemble", "mixed.json", "mixed.bf", *common, "--gene", "prelude.math_ext",
                "--gene", "prelude.fixed_point", "--gene", "wire.type_aliases", "--gene", "wire.tuple_unpack")
    executed = run("run", "mixed.bf", "--no-cache")
    require(built["guest"]["compiler_sha256"] == audit["compiler_sha256"] and
            built["guest"]["cross_checked"] and built["program_id"] == executed["program_id"]
            and [t["status"] for t in executed["tests"]] == ["passed"], "prelude/extension failure")
    observed = set(built["genes_exercised"])

    # Check actual proof lift and nonempty bounded coverage, including tactics
    # which help the adversary but produce no deductive proof certificate.
    ray = run("self-build", ROOT / "examples/raytracer.wire.json", "ray.bf",
              "--compiler", GUEST, "--cross-check")
    require(ray["compiler_sha256"] == audit["compiler_sha256"] and
            (OUT / "ray.bf").read_bytes() == (ROOT / "examples/raytracer.bf").read_bytes(),
            "ray tracer differs from the reference")
    opts = ["verify", "ray.bf", *common, "--max-cases", "32"]
    base = run(*opts)["reports"]
    trial = run(*opts, "--gene", "tactic.tuple_scalarize", "--gene", "tactic.tuple_bound_sampling")
    certs = [r["certificate"] for r in trial["reports"]]
    proven = [c for c in certs if c["status"] == "proven"]
    bounded = [c for c in certs if c["status"] == "bounded_pass"]
    require(len(proven) >= 10 and len(proven) > sum(r["certificate"]["status"] == "proven" for r in base)
            and len(proven)+len(bounded) == len(certs) == len(base) and bounded
            and all(c["cases_tested"] > 0 for c in bounded), "proof or sampling regression")
    for slug, evidence in (("tactic.tuple_scalarize", proven), ("tactic.tuple_bound_sampling", bounded)):
        require(any(slug in c["solver"] for c in evidence), f"inactive tactic {slug}")
        observed.add(pins[slug])
    require(observed == set(pins.values()), "an optional feature needs an executable probe")
    audit["optional_profile"] = dict(covered=pins, mixed_program=built["program_id"],
                                     ray_program=ray["program_id"], proven=len(proven),
                                     bounded=len(bounded), minimum_cases=min(c["cases_tested"] for c in bounded))
    # Keep development evidence separate from the signed request set.
    records = []
    for line in (ROOT / "evolution/OS_ITERATIONS.md").read_text().splitlines():
        if not line.startswith("| ") or line.startswith("| Iteration |"):
            continue
        fields = [c.strip() for c in line.strip("|").split("|")]
        require(len(fields) == 4 and all(fields), "invalid OS iteration feedback")
        records.append(dict(zip(("iteration", "evidence", "proposal_and_test", "status"), fields)))
    proposals = json.loads((ROOT / "evolution/os_feedback.json").read_text())
    require(proposals and {r["name"] for r in proposals} ==
            {r["status"].removeprefix("proposed in ") for r in records
             if r["status"].startswith("proposed in ")}, "OS feedback ledger mismatch")
    audit["os_iterations"] = records
    (OUT / "report.json").write_text(json.dumps(audit, indent=2)+"\n")
    print(f"Exercised {len(observed)} pinned genes across independent build profiles")


if __name__ == "__main__":
    main()
