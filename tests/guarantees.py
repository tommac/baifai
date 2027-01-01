"""Regression tests for guest proof scope and observable VM behavior.

Run python3 -B tests/guarantees.py target/cli/baifai target/baifai/rebuilt.bf.
Append --replay to validate the compiler, both successor candidates and the five division fixtures.
The output records this run only. Nothing reads it to decide a later build.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

# BAIFAIProver at 60f55f6aded4997ab8ac376bbc18ff678b855da9, MIT (same LICENSE).
SOURCE = Path(__file__).with_name("guarantees") / "safe_div.wire.json"
LOW, HIGH = -(2**63), 2**63 - 1
QUOTIENTS = [
    ((LOW, -1, 17), 17), ((LOW, 1, 99), LOW), ((HIGH, -1, 99), -HIGH),
    ((LOW, LOW, 99), 1), ((-7, 3, 99), -2), ((7, -3, 99), -2), ((9, 2, 99), 4)
]
ENCODINGS = {
    "bin.u8": [(0, "00"), (255, "ff"), (256, "00"), (-1, "ff")],
    "bin.uleb128": [(0, "00"), (127, "7f"), (128, "8001"), (300, "ac02"),
                    (16383, "ff7f"), (16384, "808001"), (2**28 - 1, "ffffff7f"),
                    (2**28, "8080808001"), (-1, "ffffffff0f"), (2**32, "00")],
}


def block(rows, end):
    return {"p": [], "i": rows, "t": end}


# All three require the fallback at zero. The other quotients have only tests.
ZERO = [0, "eq", "$1", 0]
FALLBACK = [1, "eq", "$ret", "$2"]
POST = {
    "none": None,
    "or": [block([[0, "ne", "$1", 0], FALLBACK, [2, "or", "%0", "%1"]], ["ret", "%2"])],
    "sel": [block([ZERO, FALLBACK, [2, "sel", "%0", "%1", True]], ["ret", "%2"])],
    "br": [block([ZERO], ["br", "%0", [1], [2]]), block([FALLBACK], ["ret", "%1"]),
           block([], ["ret", True])],
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(condition, why):
    if not condition:
        raise AssertionError(why)


def scope(image, guest, base=None, alias="keep"):
    fields = dict(artifact_sha256=digest(image), compiler_sha256=digest(guest),
                  gate="strict_total", vm_refinement="unproven", native_refinement="unproven")
    if base:
        fields.update(gate="require_proven", base_sha256=digest(base), protected_aliases=[alias])
    return fields


def calls(cli, image, cases, program_id=None, certified=False):
    requests = [{"id": 0, "method": "load", "params": {"path": str(image)}}]
    for i, (name, args, _) in enumerate(cases, 1):
        params = {"alias": name, "args": [{"i64": v} for v in args]}
        requests.append({"id": i, "method": "call_export", "params": params})
    stream = "".join(json.dumps(q) + "\n" for q in requests)
    run = subprocess.run([cli, "serve"], input=stream, text=True, stdout=subprocess.PIPE,
                         timeout=60, check=True)
    replies = [json.loads(line) for line in run.stdout.splitlines()]
    require([r["id"] for r in replies] == list(range(len(requests))), "missing or reordered VM replies")
    load = replies[0]
    require(load["ok"] and load["result"]["total_proven"] is False
            and load["result"]["total_claimed"] is certified, load)
    if program_id is not None:
        require(load["result"]["program_id"] == program_id, load)
    for (name, args, expected), reply in zip(cases, replies[1:]):
        if isinstance(expected, str):  # trap
            require(reply["ok"] is False, (name, args, expected, reply))
            error = reply["error"]["diagnostics"][0]
            require(error["code"] == expected and error["witness"]["entry_args"] == list(args), error)
        else:
            require(reply["ok"] and type(reply["result"]["value"]) is type(expected)
                    and reply["result"]["value"] == expected, (name, args, expected, reply))


def division(cli, guest, folder, variant, contract):
    stem = folder / (variant + "-" + contract)
    wire, image, strict = (stem.with_suffix(ext) for ext in (".wire.json", ".bf", ".cert.bf"))
    source = json.loads(SOURCE.read_bytes())
    fn = source["declarations"][0]
    if variant == "wrong":
        fn["body"]["b"][5]["t"][1][1] = "$0"
    elif variant == "unsafe":
        fn["body"]["b"][0]["i"][0][1] = "ge"
    if POST[contract]:
        fn["post"] = {"b": POST[contract]}
    if variant == "original" and contract == "none":
        wire.write_bytes(SOURCE.read_bytes())
    else:
        wire.write_text(json.dumps(source))

    def build(command, output, *args):
        run = subprocess.run([cli, command, wire, output, *args, "--json", "--full"],
                             env={**os.environ, "BAIFAI_COMPILER": str(guest)}, text=True,
                             timeout=30, stdout=subprocess.PIPE)
        reply = json.loads(run.stdout)
        require(run.returncode == (0 if reply["success"] else 1), (stem, reply))
        require(output.is_file() == reply["success"], (stem, reply))
        return reply

    # Recover an executable for the negative controls without using a strict build's certificate.
    raw = build("self-build", image, "--compiler", guest, "--cross-check")
    require(raw["success"] and raw["cross_checked"] and raw["compiler_sha256"] == digest(guest)
            and raw["sha256"] == digest(image), (stem, raw))
    report = dict(variant=variant, postcondition=contract, wire_sha256=digest(wire),
                  module_sha256=digest(image), program_id=raw["program_id"],
                  strict_scope="safety_and_termination" if not POST[contract]
                  else "safety_and_termination_and_fallback_at_zero")
    zero, violation = 42, None
    if variant == "unsafe":
        zero = violation = "E_DIV_ZERO"
    elif variant == "wrong":
        if POST[contract]:
            zero = violation = "E_POSTCONDITION"
        else:
            zero = 9
    cases = [("safe_div", args, result) for args, result in [((9, 0, 42), zero), *QUOTIENTS]]
    if violation:
        # A refusal must move the last successful build out of the output path.
        previous = folder / ("original-" + contract + ".cert.bf")
        strict.write_bytes(previous.read_bytes())
    checked = build("build-total", strict)
    if violation:
        require(not checked["success"] and not checked.get("total_proven")
                and "proof_scope" not in checked, (stem, checked))
        backup = Path(checked["old_output"])
        require(backup == Path(str(strict) + ".old") and backup.read_bytes() == previous.read_bytes(),
                (stem, checked))
        error = checked["diagnostics"][0]
        details = error["details"]
        require(error["code"] == "E_COUNTEREXAMPLE" and details["underlying_code"] == violation
                and not any("overruled_proof" in d.get("details", {}) for d in checked["diagnostics"]),
                (stem, error))
        witness = details["counterexample"]
        require(len(witness) == 3 and witness[1] == 0, error)
        if violation == "E_POSTCONDITION":
            require(witness[0] != witness[2] and details["result"] == witness[0], error)
        cases.append(("safe_div", witness, violation))
        report.update(strict="refuted", reason=violation, counterexample=witness)
    else:
        require(checked["success"] and checked["total_proven"] and checked["program_id"] == raw["program_id"]
                and checked["proof_scope"] == scope(strict, guest)
                and checked["guest"]["compiler_sha256"] == digest(guest)
                and checked["guest"]["sha256"] == digest(image) and checked["guest"]["cross_checked"]
                and checked["verification"][0]["certificate"]["status"] == "proven", (stem, checked))
        # Loading a saved certificate must not turn it into a fresh proof.
        calls(cli, strict, cases[:1], raw["program_id"], certified=True)
        report.update(strict="proven", certified_sha256=digest(strict), certified_vm_calls=1)
    calls(cli, image, cases, raw["program_id"])
    report.update(vm_calls=len(cases), zero_case=zero)
    return report


def edits(cli, guest, folder):
    """Every changed requirement still passes the sample. The operator's base must win."""
    source, base, patch, output = [folder / f for f in ("edit.bfc", "base.bf", "edit.json", "new.bf")]
    env = {**os.environ, "BAIFAI_COMPILER": str(guest)}
    results = {}

    def command(*args):
        run = subprocess.run([cli, *args, "--json"], env=env, text=True, stdout=subprocess.PIPE, timeout=30)
        reply = json.loads(run.stdout)
        require(run.returncode == (0 if reply["success"] else 1), reply)
        return reply

    def start(body, sample):
        source.write_text(f"!bf2 edit\n{body}\ntest sample:(assert (== {sample} 42))\n")
        built = command("assemble", source, base, "--strict-total")
        require(built["success"] and built["proof_scope"] == scope(base, guest), built)

    def attempt(name, ops, expected="E_CHANGED_GOAL"):
        tx = dict(operations=ops)
        patch.write_text(json.dumps(tx))
        old = digest(base)
        # Test refusal in place so an accidental write destroys the control.
        dest = base if expected else output
        reply = command("commit", base, patch, dest, "--require-proven", "--run-affected")
        require(digest(base) == old, (name, "base changed"))
        if expected is None:
            require(reply["success"] and reply["proof_scope"] == scope(output, guest, base)
                    and digest(output) != old and reply["tests"][0]["status"] == "passed"
                    and reply["verification"][0]["certificate"]["status"] == "proven", (name, reply))
            results[name] = reply["proof_scope"]
            return
        require(not reply["success"] and "proof_scope" not in reply
                and reply["diagnostics"][0]["code"] == expected
                and reply["diagnostics"][0]["alias"] == "keep", (name, reply))
        results[name] = expected
        if expected != "E_CHANGED_GOAL":
            return
        requests = [dict(id=0, method="load", params=dict(path=str(base)))]
        for flag in (True, False):
            requests.append(dict(id=len(requests), method="eval_candidates",
                                 params=dict(candidates=[tx], verify=flag)))
        stream = "".join(json.dumps(q) + "\n" for q in requests)
        run = subprocess.run([cli, "serve"], env=env, input=stream, text=True, stdout=subprocess.PIPE,
                             timeout=30, check=True)
        replies = [json.loads(line) for line in run.stdout.splitlines()]
        require([r["id"] for r in replies if r["ok"]] == [0, 1, 2], (name, replies))
        for r in replies[1:]:
            answer = r["result"]
            row, = answer["rankings"]
            require(answer["best_candidate_index"] is None and answer["best_transaction"] is None
                    and not row["eligible"] and "changed_goal" in row["rejected"]
                    and row["changed_goal_alias"] == "keep"
                    and row["verification_run"] is (r["id"] == 1), (name, answer))

    def replace(target, value, region="body", rows=()):
        return dict(op="patch_block", target=target, region=region, block=0,
                    replacement=block(list(rows), ["ret", value]))

    def ret(value, rows=()):
        return {"b": [block(list(rows), ["ret", value])]}

    start("fn keep(I)->I ! (== $ret $0):$0", "(@keep 42)")
    constant = replace("keep", 42)
    weaker = [replace("keep", True, "post"), constant]
    attempt("replace_post_and_body", weaker)
    # A fresh verification alone can prove the replacement. It cannot attest preservation.
    plain = command("commit", base, patch, output, "--verify", "--run-affected")
    require(plain["success"] and "proof_scope" not in plain and plain["tests"][0]["status"] == "passed", plain)
    identity = {"k": "fn", "bind": "keep", "in": ["i64"], "out": "i64", "body": ret("$0")}
    attempt("delete_post", [dict(op="upsert", declaration=identity)])
    narrow = dict(identity, pre=ret("%0", [[0, "eq", "$0", 42]]), post=ret("%0", [[0, "eq", "$ret", "$0"]]))
    attempt("narrow_inputs", [dict(op="upsert", declaration=narrow)])
    attempt("drop_alias", [dict(op="remove_alias", alias="keep")])
    attempt("bad_body", [constant], "E_COUNTEREXAMPLE")
    attempt("equivalent_body", [replace("keep", "%0", rows=[[0, "add", "$0", 0]])], None)
    rule = "fn rule(I)->B:(== $0 42)\n"
    start(rule + "fn keep()->I ! (@rule $ret):42", "(@keep)")
    attempt("change_post_helper", [replace("rule", True)])
    start(rule + "fn wrap(I)->B:(@rule $0)\nfn keep()->I ! (@wrap $ret):42", "(@keep)")
    attempt("change_nested_helper", [replace("rule", True)])
    start(rule + "fn keep(I)->I ? (@rule $0):$0", "(@keep 42)")
    attempt("change_pre_helper", [replace("rule", True)])

    # Exercise the same compiled module across strict build, edit, refusal and execution.
    original = folder / "original-or.cert.bf"
    before = digest(original)
    for name, region, index, new_block, expected in [
        ("drop_fallback", "post", 0, block([], ["ret", True]), "E_CHANGED_GOAL"),
        ("break_fallback", "body", 5, block([], ["jmp", [9, "$0"]]), "E_COUNTEREXAMPLE"),
        ("copy_fallback", "body", 5, block([[8, "copy", "$2"]], ["jmp", [9, "%8"]]), None),
    ]:
        op = dict(op="patch_block", target="safe_div", region=region, block=index, replacement=new_block)
        patch.write_text(json.dumps(dict(operations=[op])))
        reply = command("commit", original, patch, original if expected else output, "--require-proven")
        require(digest(original) == before, (name, "base changed"))
        if expected:
            error = reply["diagnostics"][0]
            require(not reply["success"] and "proof_scope" not in reply
                    and error["code"] == expected and error["alias"] == "safe_div", (name, reply))
            results[name] = expected
            if expected == "E_COUNTEREXAMPLE":
                witness = error["details"]["counterexample"]
                require(witness[1] == 0 and witness[0] != witness[2], error)
                calls(cli, folder / "wrong-or.bf", [("safe_div", witness, "E_POSTCONDITION")])
        else:
            require(reply["success"] and digest(output) != before
                    and reply["proof_scope"] == scope(output, guest, original, "safe_div"), (name, reply))
            calls(cli, output, [("safe_div", [9, 0, 42], 42)], reply["program_id"])
            results[name] = reply["proof_scope"]
    return results


def replay(cli, guest, folder, results):
    """Use a fresh build of the locked companion. Compare only to guest-produced bytes."""
    from guarantee_compiler import compiler_replay, unique
    from self_proof_successor import edition, SOURCE, IMAGE
    import self_proof_guarded as guard

    root = Path(__file__).resolve().parents[1]
    require(cli == (root / "target/cli/baifai").resolve()
            and guest == (root / "target/baifai/rebuilt.bf").resolve(), "use the rebuilt tools")
    pin = (root / "evolution/prover.lock").read_text().strip()
    require(len(pin) == 40 and all(c in "0123456789abcdef" for c in pin), "invalid Prover revision")
    repo = Path(os.environ.get("BAIFAI_PROVER", root.parent / "BAIFAIProver")).resolve()
    git = ["git", "--no-replace-objects", "-C", repo]
    tree = subprocess.check_output([*git, "rev-parse", "--verify", pin + "^{tree}"], text=True).strip()
    require(tree == "f28d344a9043b2065dbf770e1c952e4b5a1267cc", "review the Prover tree with evolution/gate.py")
    src = folder / "prover"
    src.mkdir()
    subprocess.run(["tar", "-x", "-C", src], input=subprocess.check_output([*git, "archive", pin]), check=True)
    env = dict(os.environ, BAIFAI_PROVER=str(src), BAIFAI_PROVER_TARGET=str(folder / "prover-target"),
               BAIFAI_COMPILER=str(guest))
    cases = [r for r in results if r["variant"] == "original"]
    wires = [folder / ("original-" + r["postcondition"] + ".wire.json") for r in cases]
    require(len(wires) == 5 and {r["postcondition"] for r in cases} == {*POST, "full"}, "missing division replay")
    # The recorder may re-audit a trace. A skipped case must never inherit a previous success.
    out = root / "target/semantics"
    proposal = folder / "type-arena.bf2.json"
    proposal.write_text(edition())
    require(digest(proposal) == SOURCE, "different parser proposal")
    guarded = folder / "guarded.bf2.json"
    guarded.write_text(guard.edition())
    require(digest(guarded) == guard.SOURCE, "different progress proposal")
    for case in ["compiler", "extra-" + SOURCE, "extra-" + guard.SOURCE, *("extra-" + r["wire_sha256"] for r in cases)]:
        (out / case / "verified.json").unlink(missing_ok=True)
    subprocess.run([sys.executable, "-B", "verification/run.py", "compiler", *wires, proposal, guarded], cwd=root, env=env,
                   check=True, stdout=sys.stderr)
    for r in cases:
        record = out / ("extra-" + r["wire_sha256"])
        receipt = json.loads((record / "verified.json").read_bytes(), object_pairs_hook=unique)
        require(receipt["source_sha256"] == receipt["wire_sha256"] == r["wire_sha256"]
                and receipt["program_id"] == r["program_id"] and receipt["compiler_sha256"] == digest(guest)
                and receipt["output_sha256"] == digest(record / "verified.bf") == r["module_sha256"]
                and receipt["library_theorem"] == "program" and receipt["replay_rows"] > 0
                and receipt["witness_sha256"] == digest(record / "Witness.lean")
                and receipt["labels_sha256"] == digest(record / "labels.json")
                and receipt["lean_regions"] == receipt["regions"] > 0, (r, receipt))
        r["translation"] = dict(prover=pin, receipt_sha256=digest(record / "verified.json"),
                                lean=receipt["lean_toolchain"], regions=receipt["regions"], rows=receipt["replay_rows"])
    report = compiler_replay(root, guest, src, pin)
    for key, path, src_hash, image_hash, regions in (
            ("candidate_translation", proposal, SOURCE, IMAGE, 196),
            ("guarded_translation", guarded, guard.SOURCE, guard.IMAGE, 196)):
        record = out / ("extra-" + src_hash)
        receipt = json.loads((record / "verified.json").read_bytes(), object_pairs_hook=unique)
        require(receipt["source_sha256"] == receipt["wire_sha256"] == digest(path) == src_hash
                and receipt["compiler_sha256"] == digest(guest)
                and receipt["output_sha256"] == digest(record / "verified.bf") == image_hash
                and receipt["library_theorem"] == "program" and receipt["replay_rows"] > 0
                and receipt["witness_sha256"] == digest(record / "Witness.lean")
                and receipt["labels_sha256"] == digest(record / "labels.json")
                and receipt["lean_regions"] == receipt["regions"] == regions, ("missing translation proof", key))
        report[key] = dict(prover=pin, receipt_sha256=digest(record / "verified.json"),
                           source_sha256=src_hash, image_sha256=image_hash, released=False,
                           regions=receipt["regions"], rows=receipt["replay_rows"])
    return report


def main(cli, guest, independent=False):
    from guarantee_branches import branches
    from guarantee_division import full_division
    from guarantee_policy import exercise

    require(digest(SOURCE) == "7ba3be211f63b944b36b8b8adb9c2932e0db712f489a080d0c835f30a6041977",
            "safe_div fixture changed")
    hashes = digest(cli), digest(guest)
    with tempfile.TemporaryDirectory() as tmp:
        results = [division(cli, guest, Path(tmp), variant, post)
                   for variant in ("original", "wrong", "unsafe") for post in POST]
        results.extend(full_division(cli, guest, Path(tmp)))
        branch_rows = branches(cli, guest, Path(tmp))
        changes = edits(cli, guest, Path(tmp))
        policy = exercise(cli, guest, Path(tmp))
        compiler = replay(cli, guest, Path(tmp), results) if independent else None
    require(len({r["program_id"] for r in results}) == len(results), "a mutation or contract was lost")
    encoders = [(name, [x], {"bytes": bs}) for name, tests in ENCODINGS.items() for x, bs in tests]
    calls(cli, guest, encoders)
    require(hashes == (digest(cli), digest(guest)), "toolchain changed during replay")
    print(json.dumps(dict(cli_sha256=hashes[0], guest_sha256=hashes[1], harness_sha256=digest(Path(__file__)),
                          fixture_sha256=digest(SOURCE), vm_refinement="unproven", vm_evidence="tests",
                          compiler_translation=compiler,
                          edits=changes, operator=policy, branches=branch_rows,
                          branch_harness_sha256=digest(Path(__file__).with_name("guarantee_branches.py")),
                          trial_harness_sha256=digest(Path(__file__).with_name("guarantee_trial.py")),
                          policy_harness_sha256=digest(Path(__file__).with_name("guarantee_policy.py")),
                          division_harness_sha256=digest(Path(__file__).with_name("guarantee_division.py")),
                          encoding_calls={k: len(v) for k, v in ENCODINGS.items()}, safe_div=results)))


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[3:] not in ([], ["--replay"]):
        sys.exit(__doc__)
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), len(sys.argv) == 4)
