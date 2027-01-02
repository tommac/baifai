"""Regression tests for the self-built compiler, verifier and independent proof rules.

Run with the guest CLI and rebuilt compiler, optionally --lean. Only fresh results
count. Keep bounded tests, strict proofs and externally checked results separate.
"""
from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from guarantees import calls, digest, require, scope
from guarded_review import check_review
from result_member import check_member
from result_reach import check_reach
from result_compare import check_result_compare
import result_decimal
from self_proof_constants import check_constants
from self_proof_bytes import check_bytes
from self_proof_closure import check_closure
from self_proof_loops import check_loops
from self_proof_progress import check_progress
from self_proof_quotients import check_quotients
from self_proof_list_walk import check_list_walk
from self_proof_cursors import check_cursors
from self_proof_equivalence import check_equivalence
from self_proof_successor import check_successor
from self_proof_guarded import check_guarded
from self_proof_visited import check_visited
from self_proof_padded import check_padded
from self_proof_dispatch import check_dispatch
from self_proof_traversals import check_traversals
from self_proof_modules import check_modules
from self_proof_assembly import check_assembly
from self_proof_sections import check_sections
from self_proof_region import check_region
from self_proof_binary import check_binary
from self_proof_type_parser import check_type_parser
from self_proof_checker_results import check_checker_results
from self_proof_tarjan import check_tarjan
from self_proof_integrate import check_integrate
from self_proof_scanner import check_scanner
from self_proof_wire_results import check_wire_results
from self_proof_json_values import check_json_values
from self_proof_invoke import check_invoke
from self_proof_region_reader import check_region_reader
from self_proof_components import check_components
from self_proof_compare import check_compare
from self_proof_module_checks import check_module_checks
from self_proof_compiler_types import check_compiler_types
from self_proof_decimal import check_decimal
from self_proof_maps import check_maps
from self_proof_graphs import check_graphs
from self_proof_words import check_words
from self_proof_sleb import check_sleb
from self_proof_conversions import check_conversions
from self_proof_pipeline import check_pipeline
from self_proof_formats import check_formats
from self_proof_filesystem import check_filesystem
from self_proof_decoding import check_decoding
from self_proof_signed import check_signed
from self_proof_widths import check_widths
from self_proof_refusals import check_refusals
from self_proof_remap import check_remap
from self_proof_results import check_results

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "compiler/compiler.bf2.json"
RULE = ROOT / "verification/lookup.bfc"
# Enroll by identity and name. A different function cannot pay for a lost proof.
BASELINE = ROOT / "tests/guarantees/self-proof.json"
# This rule has one function. Its id covers the original signature, body and exact postcondition.
RULE_ID = "afa120ff806128e1d535d607aabf3af8f41290a58a71dc9d80eba19a9b4afa64"
# Independent v2 requirements. Each lookup uses inputs 0 and 1, in that order.
READ = {"byte_at": 70, "list_get": 84, "map_get": 88}
LOOKUPS = {
    "bin.byte_u": (["bytes", "i64"], 70, 0),
    "sha256.word_u": ([{"list": "i64"}, "i64"], 84, 0),
    **{f"ir.map_{key}_i64_get": ([{"map": [key, "i64"]}, key], 88, -1)
       for key in ("bytes", "str", "i64")},
}


def same(a, b):
    # JSON true and 1 are different operands.
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def lookup_args(fn):
    """Project only an unconditional pure read, match and two direct returns."""
    signature, wanted, fallback = LOOKUPS[fn["bind"]]
    read, missing, found = fn["body"]["b"]
    op = read["i"][0][1]
    absent, present = missing["t"][1], found["t"][1]
    require(type(absent) is int and (present == "^0" or type(present) is int), fn["bind"])
    blocks = [
        dict(p=[], i=[[0, op, "$0", "$1"]], t=["match", "%0", [[1], [2]]]),
        dict(p=["unit"], i=[], t=["ret", absent]),
        dict(p=["i64"], i=[], t=["ret", present]),
    ]
    require(same(fn, dict(bind=fn["bind"], node_id=fn["node_id"], k="fn", eff=[],
                          **{"in": signature}, out="i64", body={"b": blocks})),
            (fn["bind"], "outside the three-block lookup profile"))
    return [READ[op], wanted, absent, fallback, *([1, 0] if present == "^0" else [0, present])]


def inventory(module, verdict, tip, baseline):
    require(verdict["success"] is True and not verdict["diagnostics"] and not verdict.get("omitted")
            and not module.get("omitted") and module["partial"] is False
            and module["program_id"] == verdict["program_id"] == tip["program_id"], "stale compiler results")
    functions = {n["node_id"]: n for n in module["declarations"] if n["k"] == "fn"}
    reports = {r["node_id"]: r for r in verdict["reports"]}
    require(len(functions) == sum(n["k"] == "fn" for n in module["declarations"])
            and len(functions) == tip["functions"]["total"] == len(verdict["reports"])
            and functions.keys() == reports.keys(), "missing or duplicate compiler verdicts")
    proven, results = set(), set()
    statuses = Counter()
    for key, fn in functions.items():
        report = reports[key]
        name = fn["bind"]
        cert = report["certificate"]
        require(module["aliases"][name] == "#" + key and report["alias"] == name
                and not fn["eff"] and "cert" not in fn and "pre" not in fn,
                (name, "wrong, restricted or pre-certified compiler function"))
        status = cert["status"]
        statuses[status] += 1
        if status == "proven":
            proven.add(name)
            if "post" in fn:
                results.add(name)
        else:
            require(status == "bounded_pass" and cert["cases_tested"] >= 256,
                    (name, "refuted, missing or reduced compiler evidence", cert))
    required = set(baseline["required_safety"])
    require(required <= proven, ("lost compiler proofs", sorted(required - proven)))
    # An improvement needs a matching entry in the floor before it can be counted.
    require(proven == required and results == set(baseline["required_results"]),
            ("enroll new proofs and their required contracts", sorted(proven - required), sorted(results)))
    return dict(functions=len(functions), status=statuses, safety_proofs=sorted(proven),
                declared_results=sum("post" in fn for fn in functions.values()),
                proven_declared_results=sorted(results))


def control(test, label):
    try:
        test()
    except AssertionError:
        return
    raise AssertionError(("accepted invalid evidence", label))


def results_by_node(original, guarded, closure, external, rechecked):
    """Account for every function. Never transfer an equation to an edited dependency."""
    table = {}
    strict = set(closure["proved_functions"])
    covered = set(external["covered"])
    old = {f["bind"]: f["node_id"] for f in original["declarations"] if f["k"] == "fn"}
    current = guarded["proved_functions"]
    for label, ids, posts in [("pinned", old, set()), ("guarded", current, set(guarded["declared_results"]))]:
        require(posts <= ids.keys() and len(set(ids.values())) == len(ids), "inconsistent result inventory")
        rows = {}
        for name, node in sorted(ids.items()):
            safety = label == "guarded" or name in strict
            projected = name in covered and old.get(name) == node
            if label == "guarded" and rechecked.get(name) == node:
                projected = True
            rows[name] = dict(node_id=node, strict=safety, external_equation=projected,
                              declared_result_proven=name in posts)
        missing = [name for name, row in rows.items()
                   if not (row["external_equation"] or row["declared_result_proven"])]
        table[label] = dict(functions=rows, no_result_evidence=missing,
                            missing_declared_result=sorted(ids.keys() - posts))
    require(len(table["pinned"]["functions"]) == 181 and len(table["guarded"]["functions"]) == 182
            and table["pinned"]["no_result_evidence"] == external["remaining"],
            "incomplete result ledger")
    return table


def complete_results(ledger, guarded):
    """Even an existing native postcondition cannot replace a missing result equation."""
    candidate = ledger["guarded"]
    ids = guarded["proved_functions"]
    proved = {name: row["node_id"] for name, row in candidate["functions"].items()
              if row["strict"] and row["external_equation"]}
    require(len(proved) == 182 and proved == ids and not candidate["no_result_evidence"],
            ("lost guarded result", sorted(ids.keys() - proved.keys())))
    return True


def exercise(cli, guest, root, lean):
    def run(*args, refuse=False):
        done = subprocess.run([cli, *args, "--json", "--full"], text=True, stdout=subprocess.PIPE,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest)), timeout=120)
        reply = json.loads(done.stdout)
        require(done.returncode == int(refuse) and not reply.get("omitted"), (args, str(reply)[:500]))
        return reply

    tracked = [cli, guest, SOURCE, RULE, Path(__file__), BASELINE]
    baseline = json.loads(BASELINE.read_bytes())
    hashes = [digest(p) for p in tracked]
    tip = json.loads((ROOT / "lineage/lineage.json").read_bytes())["versions"][-1]
    require(tip["source_sha256"] == digest(SOURCE) and tip["binary_sha256"] == digest(guest),
            "rebuild and check the compiler lineage")
    # Even a standalone test must relate this source to the exact compiler being checked.
    copy = root / "again.bf"
    built = run("self-build", SOURCE, copy, "--compiler", guest, "--cross-check")
    require(built["success"] and built["cross_checked"] and built["wire_sha256"] == digest(SOURCE)
            and built["compiler_sha256"] == built["sha256"] == digest(copy) == digest(guest)
            and built["program_id"] == tip["program_id"], "compiler did not reproduce itself")
    module = run("inspect", guest)
    verdict = run("verify", guest, "--max-cases", "256")
    counts = inventory(module, verdict, tip, baseline)
    tests = run("run", guest, "--max-steps", "50000000", "--no-cache")
    require(tests["success"] and tests["program_id"] == tip["program_id"]
            and len(tests["tests"]) == tip["tests"]["total"] > 0
            and all(t["status"] == "passed" for t in tests["tests"]), "compiler self-tests failed")
    counts["tests_passed"] = len(tests["tests"])
    for change in ("stale", "missing", "substitution"):
        bad = deepcopy(verdict)
        if change == "stale":
            bad["program_id"] = "0" * 64
        elif change == "missing":
            bad["reports"].pop()
        else:
            lost, added = (next(r for r in bad["reports"] if r["certificate"]["status"] == status)
                           for status in ("proven", "bounded_pass"))
            lost["certificate"], added["certificate"] = added["certificate"], lost["certificate"]
        control(lambda: inventory(module, bad, tip, baseline), change)

    # Try the entire unchanged compiler. Track every outstanding obligation
    # separately from ordinary verify, which uses a different set of tactics.
    whole = root / "compiler.bf"
    outstanding = baseline["strict_open"]
    strict = run("build-total", SOURCE, whole, refuse=bool(outstanding))
    if outstanding:
        require(strict["success"] is False and not whole.exists() and "proof_scope" not in strict
                and not strict.get("total_proven"), "unexpected strict compiler claim")
        errors = strict["diagnostics"]
        observed = {d["alias"]: d["details"]["obligation"] for d in errors}
        require(all(d["code"] == "E_TOTAL_UNPROVEN" and "overruled_proof" not in d["details"] for d in errors)
                and len(observed) == len(errors) and observed == outstanding,
                ("review new or discharged compiler obligations", sorted(observed.items() - outstanding.items()),
                 sorted(outstanding.items() - observed.items())))
        counts.update(strict="unproven", strict_blockers=Counter(observed.values()))
    else:
        require(strict["success"] and strict["total_proven"] and strict["proof_scope"] == scope(whole, guest)
                and strict["guest"]["sha256"] == digest(guest), "missing strict compiler evidence")
        counts.update(strict="proven", strict_blockers={})

    # A suppressed diagnostic may mean a blocked call. Demand the complete
    # named proof set, original node identities and fresh certificates.
    loop_rules = check_loops(cli, guest, root, module, lean)
    padded = check_padded(cli, guest, root, module, lean)
    visited = check_visited(cli, guest, root, module, lean)
    extra = {"sha256.digest": ("1", padded["node_id"]),
             "check.can_reach_dag": ("8", visited["node_ids"]["check.can_reach_dag"]),
             "check.compute_dominators": ("14", visited["node_ids"]["check.compute_dominators"])}
    for name, (header, node) in extra.items():
        require(module["aliases"][name] == "#" + node and
                [i for i, verdict in loop_rules["headers"][name].items() if verdict == "open"] == [header],
                ("unreviewed loop proof", name))
    loop_rules.update(padded=padded, visited=visited, additional_headers=extra)
    closure = check_closure(cli, guest, root, module, lean, baseline)
    require(closure["proved_functions"] == baseline["required_strict_closure"]
            and set(closure["loops_proven"]) <= (set(loop_rules["closed_local"]) | extra.keys()),
            "lost compiler safety proof or missing independent progress evidence")
    progress = check_progress(cli, guest, root, baseline, lean)
    equivalence = check_equivalence(cli, guest, root)
    quotients = check_quotients(cli, guest, root, module, lean)
    list_walk = check_list_walk(cli, guest, root, module, lean)
    cursors = check_cursors(cli, guest, root, module, lean)
    successor = check_successor(cli, guest, root, module, baseline, lean)
    signed = check_signed(cli, guest, root, module, lean)
    guarded = check_guarded(cli, guest, root, module, lean)
    widths = check_widths(cli, guest, root, module, lean, guarded)
    refused = check_refusals(cli, guest, root, module, lean)
    require(refused["function"] in outstanding, "strict proof contradicts a live VM refutation")
    image = root / "rule.bf"
    built = run("build-total", RULE, image)
    require(built["success"] and built["total_proven"] and not built["diagnostics"]
            and built["proof_scope"] == scope(image, guest) and built["guest"]["cross_checked"]
            and built["guest"]["compiler_sha256"] == digest(guest), "missing fresh rule proof")
    report, = built["verification"]
    checker = run("inspect", image)
    rule, = [n for n in checker["declarations"] if n["k"] == "fn"]
    require(checker["program_id"] == built["program_id"] == built["guest"]["program_id"]
            and not checker["partial"] and report["alias"] == rule["bind"] == "check_lookup"
            and checker["aliases"]["check_lookup"] == "#" + RULE_ID
            and rule["node_id"] == report["node_id"] == RULE_ID
            and "post" in rule and "pre" not in rule and report["certificate"]["status"] == "proven",
            "missing or altered lookup proof")
    fns = {n["bind"]: n for n in module["declarations"] if n["k"] == "fn"}
    selected = {name: lookup_args(fns[name]) for name in LOOKUPS}
    cases = [("check_lookup", args, 1) for args in selected.values()]
    for args in selected.values():
        for pos in (0, 2, 4, 5):
            wrong = args.copy()
            wrong[pos] = 0 if pos == 4 else wrong[pos] + 1
            cases.append(("check_lookup", wrong, 0))
    calls(cli, image, cases, checker["program_id"], certified=True)
    for change in ("swap", "guard", "operand"):
        bad = deepcopy(fns["bin.byte_u"])
        entry = bad["body"]["b"][0]
        if change == "swap":
            entry["t"][2].reverse()
        elif change == "guard":
            bad["pre"] = {"b": [dict(i=[], p=[], t=["ret", False])]}
        else:
            entry["i"][0][3] = 0
        control(lambda: lookup_args(bad), change)
    # A checker that accepts a wrong default must itself fail the unchanged result contract.
    mutant = root / "bad.bfc"
    mutated = root / "bad.bf"
    mutant.write_text(RULE.read_text().replace("(br %1 (b5) (b2))", "(br %1 (b4) (b2))"))
    error = run("build-total", mutant, mutated, refuse=True)
    diag = error["diagnostics"][0]
    require(not mutated.exists() and not error["success"] and "proof_scope" not in error
            and diag["code"] == "E_COUNTEREXAMPLE" and diag["details"]["underlying_code"] == "E_POSTCONDITION"
            and "overruled_proof" not in diag["details"], error)
    witness = diag["details"]["counterexample"]
    require(witness[0] == witness[1] and witness[2] != witness[3] and diag["details"]["result"] == 1,
            "wrong counterexample for the broken proof rule")
    run("self-build", mutant, mutated, "--compiler", guest, "--cross-check")
    calls(cli, mutated, [("check_lookup", witness, "E_POSTCONDITION")])
    evidence = None
    if lean:
        from self_proof_lean import kernel_test
        broken, = [n for n in run("inspect", mutated)["declarations"] if n["k"] == "fn"]
        evidence = kernel_test(root, rule["body"], selected.values(), broken["body"])
    constants = check_constants(cli, guest, root, module)
    remap = check_remap(cli, guest, root, module, lean)
    structural = check_results(cli, guest, root, module, lean)
    encoders = check_bytes(cli, guest, root, module, lean)
    dispatch = check_dispatch(cli, guest, root, module, lean)
    traversals = check_traversals(cli, guest, root, module, lean)
    formats = check_formats(cli, guest, root, module, lean)
    filesystem = check_filesystem(cli, guest, root, module, lean)
    decoding = check_decoding(cli, guest, root, module, lean)
    pipeline = check_pipeline(cli, guest, root, module, lean, closure)
    entry_dir = root / "guarded-entries"
    entry_dir.mkdir()
    entries = check_pipeline(cli, guest, entry_dir, None, lean, guarded, successor=root / "guarded/progress.bf")
    modules = check_modules(cli, guest, root, module, lean, closure)
    assembly = check_assembly(cli, guest, root, module, lean, closure)
    sections = check_sections(cli, guest, root, module, lean, closure)
    conversions = check_conversions(cli, guest, root, module, lean, closure)
    sleb = check_sleb(cli, guest, root, module, lean, closure)
    words = check_words(cli, guest, root, module, lean, closure)
    graphs = check_graphs(cli, guest, root, module, lean)
    maps = check_maps(cli, guest, root, lean, guarded)
    decimal = check_decimal(cli, guest, root, module, lean, guarded)
    compiler_types = check_compiler_types(cli, guest, root, module, lean, closure)
    module_checks = check_module_checks(cli, guest, root, module, lean, closure)
    compare = check_compare(cli, guest, root, lean, guarded)
    components = check_components(cli, guest, root, module, lean, closure)
    region_reader = check_region_reader(cli, guest, root, module, lean, closure)
    invoke = check_invoke(cli, guest, root, lean, guarded)
    json_values = check_json_values(cli, guest, root, module, lean, guarded)
    wire_results = check_wire_results(cli, guest, root, module, lean, guarded)
    scanner = check_scanner(cli, guest, root, module, lean, closure)
    integrate = check_integrate(cli, guest, root, module, lean, closure)
    tarjan = check_tarjan(cli, guest, root, module, lean, closure)
    checker_results = check_checker_results(cli, guest, root, module, lean, closure)
    region = check_region(cli, guest, root, lean, guarded)
    type_parser = check_type_parser(cli, guest, root, module, lean, guarded)
    binary = check_binary(cli, guest, root, module, lean, guarded)
    projected = (encoders, dispatch, traversals, formats, filesystem, decoding, pipeline, modules,
                 assembly, sections, conversions, sleb, words, graphs, compiler_types, module_checks,
                 components, region_reader, scanner, integrate, tarjan, checker_results)
    candidate_checks = dict(maps=maps, decimal=decimal, compare=compare, invoke=invoke,
                            json_values=json_values, wire_results=wire_results, region=region,
                            type_parser=type_parser, binary=binary)
    evidence_names = set(constants["entries"]) | set(selected) | set(remap["closure"]) | set(structural["linked_safety"])
    for suite in projected:
        evidence_names.update(suite["covered"])
    require(sorted(evidence_names) == baseline["external_results"]
            and evidence_names <= set(closure["proved_functions"]), "lost external result evidence")
    if lean:
        kernels = (*projected, *candidate_checks.values(), entries, widths, padded, visited,
                   loop_rules, remap, structural, signed, guarded)
        require(evidence and all(suite["kernel"] for suite in kernels), "missing independent result theorem")
    external = dict(covered=sorted(evidence_names if lean else constants["entries"]),
                    remaining=sorted(fns.keys() - (evidence_names if lean else constants["entries"].keys())),
                    kernel_replayed=lean, contracts_in_compiler=counts["declared_results"])
    require(hashes == [digest(p) for p in tracked], "inputs changed during the check")
    rechecked = {}
    if lean:
        for claims in (entries["node_ids"], widths["covered"], *(c["covered"] for c in candidate_checks.values())):
            require(claims and rechecked.keys().isdisjoint(claims), "empty or duplicate successor proof")
            rechecked.update(claims)
    require(all(guarded["proved_functions"].get(n) == node for n, node in rechecked.items()),
            "independent equations for a different candidate")
    ledger = results_by_node(module, guarded, closure, external, rechecked)
    review = check_review(cli, root, guarded, ledger, lean)
    semantics = dict(reach=check_reach(root, module, graphs, lean, guarded),
                     compare=check_result_compare(cli, guest, root, compare, lean),
                     decimal=result_decimal.check(root / "decimal", decimal["kernel"], cli, guest) if lean else None)
    member = check_member(cli, guest, root, guarded, ledger, lean)
    if lean:
        complete_results(ledger, guarded)
        for name, field, value in [("vm.invoke_fn", "node_id", "0" * 64),
                                   ("wire.parse_type", "external_equation", False),
                                   ("sha256.digest", "strict", False)]:
            damaged = deepcopy(ledger)
            damaged["guarded"]["functions"][name][field] = value
            control(lambda: complete_results(damaged, guarded), "lost guarded evidence " + name)
    for fault in ("stale", "missing"):
        bad = deepcopy(guarded)
        if fault == "stale":
            # A changed node may still be safe, but it cannot inherit this projection.
            name = external["covered"][0]
            bad["proved_functions"][name] = "0" * 64
            revised = results_by_node(module, bad, closure, external, rechecked)
            require(not revised["guarded"]["functions"][name]["external_equation"], "stale result credit")
        else:
            bad["proved_functions"].pop("vm.val_cmp")
            control(lambda: results_by_node(module, bad, closure, external, rechecked), "lost compiler result row")
    return dict(semantic_results=semantics, member_checked=member,
                result_ledger=ledger, required_result_review=review, **candidate_checks, guarded_entries=entries, widths=widths,
                cli_sha256=hashes[0], compiler_sha256=hashes[1], source_sha256=hashes[2],
                rule_sha256=hashes[3], harness_sha256=hashes[4], baseline_sha256=hashes[5], compiler=counts,
                closure=closure, successor=successor, guarded=guarded, quotients=quotients, list_walk=list_walk, cursors=cursors,
                loop_rules=loop_rules, equivalence=equivalence, progress=progress, refutation=refused,
                modules=modules, assembly=assembly, sections=sections, pipeline=pipeline,
                checker_results=checker_results,
                tarjan=tarjan,
                integrate=integrate,
                scanner=scanner,
                region_reader=region_reader,
                components=components,
                module_checks=module_checks,
                compiler_types=compiler_types,
                graphs=graphs,
                words=words,
                sleb=sleb,
                conversions=conversions, filesystem=filesystem, decoding=decoding, signed=signed,
                dispatch=dispatch, traversals=traversals, formats=formats,
                remap=remap, structural=structural, encoders=encoders, external_results=external,
                constants=constants, lookup=dict(node_id=RULE_ID, proof_scope=built["proof_scope"],
                cases=selected, refused=len(cases)-len(selected), broken_rule_witness=witness, kernel=evidence),
                compiler_correctness="unproven", general_checker_soundness="unproven",
                vm_refinement="unproven", native_refinement="unproven")


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[3:] not in ([], ["--lean"]):
        sys.exit(__doc__)
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(exercise(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(),
                                  Path(tmp).resolve(), len(sys.argv) == 4), sort_keys=True))
