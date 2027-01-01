"""Reconcile signed requests, active genes, and local iteration proposals with a rebuilt guest."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True
from native.standalone.compact import lower as standalone_lower
from evolution.check_code_library_feedback import (
    iteration_rows, self_test as self_test_code_library_feedback,
    validate as validate_code_library_feedback)

CLI = ROOT / "target/cli/baifai"
FULL = ["--full"]  # without it the command only counts what is proven
OUT = ROOT / "target/baifai/features"
GUEST = OUT.parent / "rebuilt.bf"


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def check_beacon_certificates(proof, image):
    """Catch a search-order change before the standalone VM compares the two builds."""
    pins = json.loads((ROOT / "native/standalone/beacon.json").read_bytes())
    require(proof["program_id"] == pins["program"] and proof["guest"]["sha256"] == pins["guest_sha256"],
            "Beacon program or uncertified guest differs from standalone")
    expected = pins["certificates"]
    rows = proof["verification"]
    require(len(rows) == len(expected) == 11 and {r["node_id"] for r in rows} == set(expected),
            "Beacon certificate coverage differs from standalone")
    for row in rows:
        prior, current = expected[row["node_id"]], row["certificate"]
        require(current == prior and current["status"] == "proven",
                f"Beacon certificate changed for {row['alias']} from {prior} to {current}")
    require(hashlib.sha256(image).hexdigest() == pins["certified_sha256"],
            "Beacon certified image differs from standalone")


def env():
    return dict(os.environ, BAIFAI_COMPILER=str(GUEST))


def run(*args):
    proc = subprocess.run([CLI, *args, *FULL, "--json"], cwd=OUT, text=True, stdout=subprocess.PIPE,
                          env=env())
    if proc.returncode:
        raise RuntimeError(proc.stdout)
    return json.loads(proc.stdout)


def run_expect_fail(*args):
    proc = subprocess.run([CLI, *args, *FULL, "--json"], cwd=OUT, text=True, stdout=subprocess.PIPE,
                          env=env())
    require(proc.returncode != 0, f"expected failure for {args}")
    return json.loads(proc.stdout)


def parse_iterations():
    return iteration_rows(ROOT)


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


def proof_controls(guest):
    """The strict gate must refuse programs known to trap or claim nothing, and keep sound proofs."""
    controls = json.loads((ROOT / "evolution/proof_controls.json").read_text())
    refuse, accept = controls["refuse"], controls["accept"]
    require(refuse and accept, "proof controls are missing")
    verdicts = {}
    for case, sound in [(c, False) for c in refuse] + [(c, True) for c in accept]:
        name = f"control_{'accept' if sound else 'refuse'}_{case['name']}"
        require(name not in verdicts, f"duplicate proof control: {name}")
        path = OUT / (name + ".bfc")
        path.write_text("!bf2 control\n" + case["source"] + "\n")
        # A program that doesn't compile says nothing about the gate.
        built = run("self-build", path, path.with_suffix(".bf"), "--compiler", GUEST, "--cross-check")
        require(built["compiler_sha256"] == guest and built["cross_checked"], name)
        allowed = [f"--guard={effect}={node}" for effect, node in case.get("guard", {}).items()]
        if sound:
            proof = run("build-total", path, path.with_suffix(".bf"), "--no-cache", *allowed)
            require(proof["total_proven"], f"sound proof lost: {name}")
            verdicts[name] = "total_proven"
        else:
            err = run_expect_fail("build-total", path, "rejected.bf", "--no-cache", *allowed)
            verdicts[name] = err["diagnostics"][0]["code"]
            require(verdicts[name] in case["expect"], (name, verdicts[name]))
            # The samples that follow every proof can hide a false one. It is still false.
            require(not any("overruled_proof" in (d.get("details") or {}) for d in err["diagnostics"]),
                    f"a false proof that only the samples caught: {name}")
    return verdicts


def search(lower, upper):
    """A binary search with the given new ends in its two recursive calls."""
    top = 2**62 - 1
    return (f"fn f([I] I I I)->I ? (& (& (>= $1 0) (<= $1 {top})) (& (>= $2 0) (<= $2 {top}))) ~ (ssub $2 $1):"
            "(if (>= $1 $2) $1 (let ((m (+ $1 (/ (- $2 $1) 2)))) (if (< (get_or $0 m 0) $3) "
            f"(@f $0 {lower} $2 $3) (@f $0 $1 {upper} $3))))")


# The library's integer square root as Kimi first wrote it, kept in its prevention suite. The interval
# includes both ends, so this measure is 0 for one element and still 0 after the ends have crossed.
CROSSOVER = """fn loop(I I I)->I ~ (clamp (ssub $2 $1) 0 1000000):
 (if (> $1 $2) $2 (let ((m (sadd $1 (sdiv_or (ssub $2 $1) 2 0)))) (if (<= m (sdiv_or $0 m 9223372036854775807)) (@loop $0 (+ m 1) $2) (@loop $0 $1 (- m 1)))))
fn integer_square_root(I)->I:(if (<= $0 0) 0 (@loop $0 1 $0))"""


def library_evidence(rows, results, guest):
    """Code library proposals that are implemented: named passing tests, and programs to refuse."""
    checks = {
        "core.checked_utf8": dict(
            source="evolution/utf8.bfc",
            tests={"empty", "ascii", "two_bytes", "three_bytes", "four_bytes", "last_code_point", "isolated_ff",
                   "ff_inside", "lone_continuation", "truncated_two", "truncated_three", "truncated_four",
                   "overlong", "surrogate", "above_last", "slice_whole_char", "slice_splits_char"},
            refuse={"returned": ("fn f(Bytes)->S:(bytes_to_str $0)", "E_RETURN"),
                    "joined": ('fn f(Bytes)->S:(str_concat "a" $0)', "E_TYPE")}),
        "tactic.interval_decrease_measure": dict(
            source="evolution/interval_search.bfc",
            tests={"empty", "singleton", "crossover_below", "crossover_above", "crossover_between",
                   "every_position", "roots", "powers"},
            refuse={},
            stands_still={"left_equal": search("m", "m"), "right_equal": search("(+ m 1)", "$2"),
                          "left_grows": search("(- $1 1)", "m"), "right_grows": search("(+ m 1)", "(+ $2 1)"),
                          "crossover": CROSSOVER}),
        "wire.byte_fold": dict(
            source="evolution/byte_folds.bfc",
            tests={"empty", "three_bytes", "every_value", "past_the_end", "transforms"},
            refuse={form: (f"fn m(I)->I:$0\nfn p(I)->B:true\nfn s(I I)->I:$0\nfn f(S)->{result}:({form} $0 {rest})",
                           "E_COMPACT_SYNTAX")
                    for form, result, rest in (("map", "[I]", "@m"), ("filter", "[I]", "@p"),
                                               ("fold", "I", "0 @s"), ("scan", "[I]", "0 @s"))}),
        "wire.indexed_list_fold": dict(
            source="evolution/indexed_folds.bfc",
            tests={"empty", "singleton", "duplicates", "positions", "same_as_a_range"},
            refuse={"unused_position": ("fn s(I I I)->I:(sadd $0 $2)\nfn f([I])->I:(foldi $0 0 @s)", "E_COMPACT_SYNTAX"),
                    "unused_element": ("fn s(I I I)->I:(sadd $0 $1)\nfn f([I])->I:(foldi $0 0 @s)", "E_COMPACT_SYNTAX"),
                    "text": ("fn s(I I I)->I:(sadd $1 $2)\nfn f(S)->I:(foldi $0 0 @s)", "E_COMPACT_SYNTAX"),
                    "fold_step": ("fn s(I I)->I:(sadd $0 $1)\nfn f([I])->I:(foldi $0 0 @s)", "E_ARITY")}),
    }
    registry = {p["proposal_id"]: p for p in
                json.loads((ROOT / "evolution/code_library_feedback.json").read_text())["proposals"]}
    status = {r["iteration"]: r["status"] for r in rows}
    report = {}
    for proposal, check in checks.items():
        entry = registry[proposal]
        require("implemented" in entry["implementation_status"] and
                "implemented" in status[entry["ledger_iteration"]], f"{proposal} is not marked implemented")
        names = {t["name"] for t in results[check["source"]]["tests"]}
        require(names == check["tests"], f"{proposal}: tests changed: {sorted(names ^ check['tests'])}")
        refused = {}
        for name, (source, code) in check["refuse"].items():
            path = OUT / f"library_{proposal.replace('.', '_')}_{name}.bfc"
            path.write_text(f"!bf2 refused\n{source}\n")
            failure = run_expect_fail("self-build", path, "rejected.bf", "--compiler", GUEST, "--cross-check")
            refused[name] = failure["diagnostics"][0]["code"]
            require(refused[name] == code, (proposal, name, refused[name]))
        for name, source in check.get("stands_still", {}).items():
            path = OUT / f"library_{proposal.replace('.', '_')}_{name}.bfc"
            path.write_text(f"!bf2 refused\n{source}\n")
            found = run_expect_fail("build-total", path, "rejected.bf", "--no-cache")["diagnostics"][0]
            detail, calls = found["details"], found["witness"]["call_stack"]
            before, after = detail["prev_dec"], detail["curr_dec"]
            require((found["code"], detail["underlying_code"]) == ("E_COUNTEREXAMPLE", "E_DEC_NOT_DECREASING")
                    and after >= before, (proposal, name, found))
            # The frame below the failing one is the call whose measure stands still.
            refused[name] = dict(block=calls[-2]["block"], reg=calls[-2]["reg"], before=before, after=after)
        if "stands_still" in check:
            block = {name: r["block"] for name, r in refused.items()}
            require(block["left_equal"] == block["left_grows"] != block["right_equal"] == block["right_grows"],
                    (proposal, "the diagnostics don't tell the branches apart", block))
        report[proposal] = dict(guest_sha256=guest, tests=sorted(names), refused=refused)
    return report


def web_evidence(rows, result, guest):
    """Reconcile local proposals with today's guest execution, without issuing votes."""
    proposals = json.loads((ROOT / "evolution/web_feedback.json").read_text())
    ledger = {row["iteration"]: row for row in rows if row["iteration"].startswith("Web ")}
    require(set(ledger) == {p["iteration"] for p in proposals}
            and len(proposals) == len(ledger), "web feedback and ledger diverged")
    tests = {test["name"] for test in result["tests"] if test["status"] == "passed"}
    required = {"catalog", "isolation", "defaults", "validators", "listener", "delivery", "discovery", "headers"}
    require(required <= tests, f"missing web policy tests: {sorted(required - tests)}")
    contexts = run("schema")["beacon_operator_contexts"]
    require(contexts == json.loads((ROOT / "native/standalone/operators.json").read_text())
            and contexts["assert"] == ["test"] and contexts["case"] == ["fn", "test"],
            "standalone operator contexts differ from the language schema")
    wire = subprocess.check_output([CLI, "inspect", "server.bf", "--source", "--no-cache"],
                                   cwd=OUT, env=env()).rstrip(b"\n")
    source = (ROOT / "baifaiWbServer/server.bfc").read_bytes()
    independent = standalone_lower(source.decode())
    require(wire == json.dumps(independent, sort_keys=True, separators=(",", ":")).encode(),
            "Beacon compact frontends produced different wire documents")
    invalid = {
        "duplicate": 'fn f(S)->I:(case $0 ("a" 1) ("a" 2) (_ 0))',
        "duplicate_number": "fn f 1:(case $0 (1 1) (01 2) (_ 0))",
        "key_type": 'fn f 1:(case $0 ("a" 1) (_ 0))',
        "missing_default": "fn f 1:(case $0 (1 1) (2 2))",
        "short_arm": "fn f 1:(case $0 (1) (_ 0))",
        "arm_type": "fn f 1:(case $0 (1 1) (_ false))",
        "group_overlap": 'fn f(S)->I:(case $0 (("a" "b") 1) ("b" 2) (_ 0))',
        "group_number": "fn f 1:(case $0 ((1 -0) 1) ((0 2) 2) (_ 0))",
        "group_mixed": 'fn f 1:(case $0 ((1 "2") 1) (_ 0))',
        "group_empty": "fn f 1:(case $0 (() 1) (_ 0))",
        "group_single": "fn f 1:(case $0 ((1) 1) (_ 0))",
        "group_nested": "fn f 1:(case $0 ((1 (2 3)) 1) (_ 0))",
        "group_default": "fn f 1:(case $0 ((1 _) 1) (_ 0))",
        "group_no_default": "fn f 1:(case $0 ((1 2) 1) (3 0))",
        "assert_in_fn": "fn f()->I:(do (assert true) 1)",
        "map_key": "fn f 1:(get_or (map_new S I) $0 1)",
        "list_index": "fn f 1:(get_or (list I 1) true 0)",
        "wrong_collection": "fn f 1:(get_or $0 0 1)",
        "invalid_fallback": "fn f 1:(get_or (list I 0) $0 false)",
    }
    unsafe = {
        "unsafe_hit": 'fn f(S)->I:(case $0 ("hit" (/ 1 0)) (_ 0))',
        "unsafe_miss": 'fn f(S)->I:(case $0 ("hit" 0) (_ (/ 1 0)))',
        "unsafe_bytes": 'fn f(bytes)->I:(if (== $0 b"01") (/ 1 0) 0)',
        "unsafe_pre": 'fn f(S)->I ? (== $0 "hit") = (/ 1 0)',
    }
    failures = {}
    # Keep the additional calls outside the certified image. Exercise every
    # production key and the default against the actual representation function.
    gzip = ["text/html", "text/css", "text/plain", "application/json",
            "application/javascript", "image/svg+xml"]
    probes = ['test grouped_delivery:(do']
    for mime in [*gzip, "application/pdf"]:
        expected = "gzip" if mime in gzip else "identity"
        probes.append(f'  (assert (== (@representation 200 "{mime}" 256 true false) "{expected}"))')
    probes.append('  (assert (== (case 2 ((1 2) (w+ 5 6)) (_ (/ 1 0))) 11)))')
    (OUT / "grouped.bfc").write_bytes(source + b"\n" + "\n".join(probes).encode() + b"\n")
    grouped = run("self-build", "grouped.bfc", "grouped.bf", "--compiler", GUEST, "--cross-check")
    trial = run("run", "grouped.bf", "--no-cache")
    require(grouped["compiler_sha256"] == guest and grouped["cross_checked"]
            and trial["program_id"] == grouped["program_id"] and trial["success"]
            and {t["name"] for t in trial["tests"] if t["status"] == "passed"} ==
            tests | {"grouped_delivery"}, "grouped delivery failure")
    # Exercise the actual router as well as the frozen historical failure.
    last_arm = b"(_ (tup 405 -1 false)))"
    require(source.count(last_arm) == 1, "update the static_reply error probe")
    at = source.index(last_arm) + len(last_arm)
    broken = source[:at] + b")" + source[at:]
    (OUT / "extra_dispatch_paren.bfc").write_bytes(broken)
    failure = run_expect_fail("self-build", "extra_dispatch_paren.bfc", "rejected.bf",
                              "--compiler", GUEST, "--cross-check")
    diag, = failure["diagnostics"]
    details = diag["details"]
    repair_byte = at - 1
    while broken[repair_byte - 1:repair_byte] == b")":
        repair_byte -= 1
    repair_byte += 1
    require(diag["code"] == "E_COMPACT_SYNTAX" and diag["alias"] == "static_reply"
            and details["body_open"]["byte"] == source.index(b"(case $0", source.index(b"fn static_reply"))
            and details["unexpected"]["byte"] == at
            and details["repair"] == dict(source_sha256=hashlib.sha256(broken).hexdigest(),
                                          byte=repair_byte, delete=")"), "unexpected delimiter repair")
    failures["extra_dispatch_paren"] = diag["code"]
    for name, source in {**invalid, **unsafe}.items():
        path = OUT / (name + ".bfc")
        path.write_text("!bf2 rejected\n" + source + "\n")
        if name in unsafe:
            # A parse failure must never count as proof rejection.
            built = run("self-build", path, path.with_suffix(".bf"), "--compiler", GUEST, "--cross-check")
            require(built["compiler_sha256"] == guest and built["cross_checked"], name)
        err = run_expect_fail("build-total", path, "rejected.bf", "--no-cache")
        failures[name] = err["diagnostics"][0]["code"]
        if name in invalid:
            typed = {"invalid_fallback", "arm_type", "map_key", "list_index"}
            expected = "E_TYPE" if name in typed else "E_COMPACT_SYNTAX"
            if name == "assert_in_fn":
                expected = "E_ASSERT_CONTEXT"
            require(failures[name] == expected, (name, failures[name]))
        if name in unsafe:
            require(failures[name] in ("E_COUNTEREXAMPLE", "E_TOTAL_UNPROVEN"),
                    (name, failures[name]))
    # These traps are unreachable. Exercise lazy semantics separately from
    # totality, which intentionally forgets concrete keys and indices.
    (OUT / "lazy.bfc").write_text("""!bf2 lazy
test lazy:(do
 (assert (== (get_or (list I 0) 0 (/ 1 0)) 0))
 (assert (== (get_or (list I 0) 1 9) 9))
 (assert (== (get_or (map_put (map_new S I) "k" 0) "k" (/ 1 0)) 0))
 (assert (== (case 1 (1 7) (2 (/ 1 0)) (_ (/ 1 0))) 7)))
""")
    built = run("self-build", "lazy.bfc", "lazy.bf", "--compiler", GUEST, "--cross-check")
    lazy = run("run", "lazy.bf", "--no-cache")
    require(built["compiler_sha256"] == guest and built["cross_checked"]
            and lazy["program_id"] == built["program_id"] and lazy["tests"][0]["status"] == "passed",
            "fallback or unselected case executed")
    for p in proposals:
        implemented = ledger[p["iteration"]]["status"].startswith("implemented")
        require(implemented == bool(p["tests"]) and implemented == bool(p["reject"])
                and set(p["tests"]) <= tests and set(p["reject"]) <= failures.keys(), p["feature"])
        p["state"] = "build_verified" if implemented else "proposed"
    require(set(failures) == {k for p in proposals for k in p["reject"]}, "untracked negative case")
    return dict(unsigned=True, program=result["program_id"], passed_tests=sorted(tests),
                features=proposals, rejections=failures, wire_bytes=len(wire),
                wire_sha256=hashlib.sha256(wire).hexdigest(), gzip_types=gzip,
                probe_program=grouped["program_id"])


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

    controls = proof_controls(guest)

    iterations = parse_iterations()
    code_library_feedback = validate_code_library_feedback(ROOT, iterations)
    code_library_feedback["negative_checks"] = self_test_code_library_feedback(ROOT, iterations)
    modules, results = {}, {}
    for source, has_tests in (
        ("examples/total_showcase.bfc", True),
        ("examples/ultra_total.bfc", True),
        ("evolution/features.bfc", True),
        ("evolution/recovery.bfc", True),
        ("evolution/model_scope.bfc", True),
        ("evolution/utf8.bfc", True),
        ("evolution/interval_search.bfc", True),
        ("evolution/byte_folds.bfc", True),
        ("evolution/indexed_folds.bfc", True),
        ("examples/packed.bfc", True),
        ("baifaiWbServer/server.bfc", True),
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
            results[source] = result
            if source == "evolution/recovery.bfc":
                require({t["name"] for t in result["tests"]} == {"rollback", "generations"},
                        "missing recovery feature tests")
            if source == "baifaiWbServer/server.bfc":
                check_beacon_certificates(proof, (OUT / binary).read_bytes())
                web = web_evidence(iterations, result, guest)
        modules[source] = dict(program=proof["program_id"],
                               binary_sha256=hashlib.sha256((OUT / binary).read_bytes()).hexdigest(),
                               source_sha256=hashlib.sha256((ROOT / source).read_bytes()).hexdigest(),
                               proven=len(proof["verification"]),
                               passed=passed_tests)

    code_library_feedback["implemented"] = library_evidence(iterations, results, guest)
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
        code_library_feedback=code_library_feedback,
        proof_controls=controls,
        web=web,
    )
    (OUT / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Reconciled {len(cluster['backlog'])} signed requests ({len(receipts)} receipts) "
          f"and {len(iterations)} local iteration entries on guest {guest[:12]}")
    print(f"{len(controls)} proof controls kept their verdict")
    print(json.dumps(modules))


if __name__ == "__main__":
    main()
