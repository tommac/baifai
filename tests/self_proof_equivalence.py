"""Independent guest controls for equivalence of acyclic results.

Compile the same contracts with correct and faulty implementations. Require
the exact solver on fresh results. A sampled refutation overruling a proof
is a verifier bug even when the strict build ultimately refuses the file.
"""
import json
import os
from pathlib import Path
import subprocess

from guarantees import digest, require, scope


# A contract and body for each function. Keep the callee pair distinct even
# though both read the same list and agree on every present element.
CASES = {
    "exactList": ("([I])->B ! (== $ret (== $0 (list I 3 4)))",
                  "(& (== (list_len $0) 2) (== (get_or $0 0 -1) 3) (== (get_or $0 1 -1) 4))"),
    "get": ("([I] I)->I ! (== $ret (get_or $0 $1 91))", "(match (list_get $0 $1) ((_) 91) ((x) x))"),
    "viaMap": ("({I I} I)->I ! (== $ret (get_or $0 $1 92))", "(match (map_get $0 $1) ((_) 92) ((x) x))"),
    "path": ("([I] I)->I ! (== $ret (if (<= $1 36) (get_or $0 0 5) $1))", "(if (> $1 36) $1 (get_or $0 0 5))"),
    "alt": ("([I] I)->I ! (== $ret (get_or $0 $1 92))", "(match (list_get $0 $1) ((_) 92) ((x) x))"),
    "flip": ("((+ I I))->I ! (== $ret (match $0 ((x) x) ((y) (w- y 1))))",
             "(match $0 ((x) x) ((y) (w- y 1)))"),
    "fields": ("((* [I] [I]))->I ! (== $ret (get_or (.1 $0) 0 51))", "(get_or (.1 $0) 0 51)"),
    "aliasRead": ("([I] I)->I ! (== $ret (get_or $0 $1 91))", "(@get $0 $1)"),
    "nested": ("([I] I)->I ! (== $ret (if (< $1 10) (@get $0 $1) (get_or $0 1 71)))",
               "(if (>= $1 10) (get_or $0 1 71) (@get $0 $1))"),
    "guarded": ("([I] I)->I ! (== $ret (if (== $1 0) (get_or $0 0 91) $1))",
                "(if (!= $1 0) $1 (get_or $0 $1 91))"),
}
FAULTS = {
    "prefix": ("exactList", "(& (>= (list_len $0) 2) (== (get_or $0 0 -1) 3) (== (get_or $0 1 -1) 4))"),
    "wrongCell": ("exactList", "(& (== (list_len $0) 2) (== (get_or $0 0 -1) 3) (== (get_or $0 0 -1) 4))"),
    "missing": ("get", "(match (list_get $0 $1) ((_) 97) ((x) x))"),
    "wrongKey": ("viaMap", "(match (map_get $0 1) ((_) 92) ((x) x))"),
    "branch": ("path", "(if (> $1 36) 42 (get_or $0 0 5))"),
    "callee": ("nested", "(if (>= $1 10) (get_or $0 1 71) (@alt $0 $1))"),
    "argument": ("nested", "(if (>= $1 10) (get_or $0 1 71) (@get $0 0))"),
    "arms": ("flip", "(match $0 ((x) (w- x 1)) ((y) y))"),
    "slot": ("fields", "(get_or (.0 $0) 0 51)"),
    "assumption": ("guarded", "(if (!= $1 0) $1 (get_or $0 1 91))"),
    # Equal arms cannot justify discarding an operation which may trap.
    "trap": ("get", "(if (== (/ 1 $1) 1) (get_or $0 $1 91) (get_or $0 $1 91))"),
}
SOLVER = "native-result-equivalence"


def check_equivalence(cli, guest, root):
    inputs = [cli, guest, Path(__file__)]
    before = list(map(digest, inputs))

    def run(*args, refuse=False):
        p = subprocess.run([cli, *args, "--json", "--full"], env=dict(os.environ, BAIFAI_COMPILER=str(guest)),
                           text=True, stdout=subprocess.PIPE, timeout=60)
        row = json.loads(p.stdout)
        require(p.returncode == int(refuse) and not row.get("omitted"), (args, p.stdout[:650]))
        return row

    def assemble(name, cases, expected):
        src, raw = (root / (name + ext) for ext in (".bfc", ".raw.bf"))
        src.write_text(f"!bf2 {name}\n" + "".join(
            f"fn {key}{contract}:\n {body}\n" for key, (contract, body) in cases.items()))
        built = run("assemble", src, raw)
        inspected = run("inspect", raw)
        require(built["success"] and not built["diagnostics"] and built["guest"]["cross_checked"]
                and built["guest"]["sha256"] == digest(raw) and built["guest"]["compiler_sha256"] == before[1]
                and not inspected["partial"] and inspected["program_id"] == built["program_id"] == expected,
                ("review equivalence contracts and tests", name, inspected["program_id"]))
        nodes = {n["bind"]: n for n in inspected["declarations"] if n.get("bind") in cases}
        require(nodes.keys() == cases.keys() and all(n["k"] == "fn" and n["eff"] == [] and "post" in n
                and "pre" not in n and "cert" not in n for n in nodes.values()), "missing equivalence input")
        return src, nodes, built["guest"]

    src, good, compiled = assemble("equivalence", CASES,
                                   "9430a6ee7344d0a98502ada51570efd82eba4b046c6b1a57dced7b8bac55e5e5")
    out = root / "equivalence.bf"
    result = run("build-total", src, out)
    certified = run("inspect", out)
    require(result["success"] and not result["diagnostics"] and result["total_proven"]
            and result["proof_scope"] == scope(out, guest) and result["guest"] == compiled
            and not certified["partial"] and compiled["program_id"] == certified["program_id"] == result["program_id"],
            "lost equivalence proof")
    reports = {r["alias"]: r for r in result["verification"]}
    saved = {n["bind"]: n for n in certified["declarations"] if n.get("bind") in good}
    require(len(reports) == len(result["verification"]) and saved.keys() == good.keys(), "incomplete proof set")
    for alias, node in good.items():
        cert = {"solver": SOLVER, "status": "proven", "tier": 1}
        require(reports[alias]["node_id"] == node["node_id"] and reports[alias]["certificate"] == cert
                and saved[alias] == dict(node, cert=dict(cert, status="claimed", verdict="proven")),
                ("changed equivalence proof", alias))

    broken = {name: CASES[name] for name in ("get", "alt")}
    broken.update({name: (CASES[original][0], body) for name, (original, body) in FAULTS.items()})
    # A true result using a primitive outside this tactic still needs evidence.
    broken["unsupported"] = ("(Bytes B)->Bytes ! (== $ret (if $1 (bytes_concat $0 $0) $0))",
                             "(if (! $1) $0 (bytes_concat $0 $0))")
    src, bad, _ = assemble("inequivalence", broken,
                         "d23ff9adfcfe61338e46c36e2474b252c01e121e48ea98178cc8f3354a89a636")
    for name, (original, _) in FAULTS.items():
        require(all(bad[name][k] == good[original][k] for k in ("in", "out", "post"))
                and bad[name]["body"] != good[original]["body"], ("altered contract or missing fault", name))
    out = root / "inequivalence.bf"
    result = run("build-total", src, out, refuse=True)
    failures = {r["alias"]: r for r in result["diagnostics"]}
    require(not result["success"] and not result.get("total_proven") and "proof_scope" not in result
            and not out.exists() and len(failures) == len(result["diagnostics"])
            and failures.keys() == FAULTS.keys() | {"unsupported"}, failures)
    for name, error in failures.items():
        details = error["details"]
        require("overruled_proof" not in details, error)
        if name in {"prefix", "unsupported"}:
            require(error["code"] == "E_TOTAL_UNPROVEN"
                    and details["obligation"] == ("form" if name == "prefix" else "postcondition"), error)
        else:
            require(error["code"] == "E_COUNTEREXAMPLE" and details["verification"] == "refuted"
                    and error["node_id"] == bad[name]["node_id"]
                    and details["underlying_code"] == ("E_DIV_ZERO" if name == "trap" else "E_POSTCONDITION"), error)
    # The strict search does not sample the distinguishing prefix. Execute
    # both actual functions on it with contracts enabled in the guest VM.
    witness, image = (root / ("prefix-test" + ext) for ext in (".bfc", ".bf"))
    witness.write_text("""!bf2 witness
!use "inequivalence.raw.bf" (@prefix)
!use "equivalence.raw.bf" (@exactList)
test exactLength:(assert (! (@exactList (list I 3 4 5))))
test differentLength:(assert (! (@prefix (list I 3 4 5))))
""")
    build = run("assemble", witness, image, "--link", root / "inequivalence.raw.bf",
                "--link", root / "equivalence.raw.bf")
    observed = run("run", image, "--no-cache", refuse=True)
    tests = {t["name"]: t for t in observed["tests"]}
    fault = tests["differentLength"]["diagnostic"]
    require(build["success"] and build["guest"]["cross_checked"] and build["guest"]["sha256"] == digest(image)
            and build["guest"]["compiler_sha256"] == before[1] and build["program_id"] == observed["program_id"]
            == "fab6c10ed11e17f51ed700ab0336689bdb18be6db8eb90151b8805b6fcd05059"
            and not observed["success"] and observed["status"] == "complete" and not observed["diagnostics"]
            and len(observed["tests"]) == 2 and all(t["contract_steps"] > 0 for t in tests.values())
            and tests["exactLength"]["status"] == "passed" and tests["differentLength"]["status"] == "failed"
            and fault["code"] == "E_POSTCONDITION" and fault["node_id"] == bad["prefix"]["node_id"]
            and fault["witness"]["entry_args"] == [[3, 4, 5]], "prefix accepted as whole list")
    require(before == list(map(digest, inputs)), "changed equivalence inputs")
    return dict(solver=SOLVER, scope=scope(root / "equivalence.bf", guest), controls=sorted(failures),
                witness=observed["program_id"], proved={n: node["node_id"] for n, node in good.items()},
                harness_sha256=before[2])
