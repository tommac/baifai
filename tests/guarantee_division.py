"""Exercise the exact safe_div contract with the guest checker and VM.

Run python3 -B tests/guarantee_division.py target/cli/baifai target/baifai/rebuilt.bf.
"""
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from guarantees import HIGH, LOW, SOURCE, calls, digest, require, scope

EXACT = SOURCE.with_name("division.bfc")


def quotient(a, b, fallback):
    # Python floors signed division. Divide magnitudes so the oracle truncates toward zero.
    if b == 0 or (a == LOW and b == -1):
        return fallback
    magnitude = abs(a) // abs(b)
    return -magnitude if (a < 0) != (b < 0) else magnitude


def mutations():
    # Each mutation comes with a deterministic witness, in addition to the checker's own.
    for name, args in [
        ("positive_remainder", (-7, 3, 17)), ("negative_remainder", (7, -3, 17)),
        ("zero_return", (7, 0, 17)), ("overflow_return", (LOW, -1, 17)),
        ("reversed_sub", (7, -1, 17)), ("argument_for_literal", (7, -1, 17)),
        ("local_register", (7, 3, 17)), ("wrong_post", (7, 3, 17)),
    ]:
        yield name, args, "E_POSTCONDITION"
    yield "unchecked_zero", (7, 0, 17), "E_DIV_ZERO"
    yield "unchecked_min", (LOW, -1, 17), "E_OVERFLOW"
    yield "unchecked_post", (7, 0, 17), "E_DIV_ZERO"


def mutate(fn, name):
    body, post = fn["body"]["b"], fn["post"]["b"]
    if name == "positive_remainder":
        body[1]["i"][0][1] = "mod"
    elif name == "negative_remainder":
        body[3]["i"][0][1] = "mod"
    elif name == "zero_return":
        body[5]["t"][1][1] = "$0"
    elif name == "overflow_return":
        body[8]["t"][1][1] = "$1"
    elif name == "reversed_sub":
        body[7]["i"][0][2:] = ["$0", 0]
    elif name == "argument_for_literal":
        body[7]["i"][0][2] = "$0"
    elif name == "local_register":
        # Register 9 has different meanings in the two regions.
        body[1]["i"] = [[9, "copy", "$2"], [1, "div", "%9", "$1"]]
        post[4]["i"] = [[9, "copy", "$0"], [3, "div", "%9", "$1"]]
    elif name == "wrong_post":
        post[4]["i"][0][1] = "mod"
    elif name == "unchecked_zero":
        body[0]["i"][0][1] = "ge"
    elif name == "unchecked_min":
        body[6]["i"][0][1] = "ge"
    elif name == "unchecked_post":
        post[1]["i"] = [[9, "div", "$0", "$1"]]
        post[1]["t"][1][1] = "%9"
    else:
        raise AssertionError(name)


def full_division(cli, guest, folder):
    hashes = digest(cli), digest(guest)
    require(digest(SOURCE) == "7ba3be211f63b944b36b8b8adb9c2932e0db712f489a080d0c835f30a6041977"
            and digest(EXACT) == "d1ade1494f0eafed4c939fa929d5ed610bc4e7b95a150b89cee7d70d101e46fe",
            "review changes to the pinned body or contract")
    env = dict(os.environ, BAIFAI_COMPILER=str(guest))

    def build(command, source, output, *args):
        run = subprocess.run([cli, command, source, output, *args, "--json", "--full"],
                             env=env, text=True, timeout=30, stdout=subprocess.PIPE)
        reply = json.loads(run.stdout)
        require(run.returncode == (0 if reply["success"] else 1)
                and output.is_file() == reply["success"], (source, reply))
        return reply

    values = (LOW, LOW + 1, -7, -3, -2, -1, 0, 1, 2, 3, 7, HIGH - 1, HIGH)
    cases = [("safe_div", args, quotient(*args))
             for args in itertools.product(values, values, (LOW, 17, HIGH))]
    results = []
    original = folder / "original-full.wire.json"
    for name, args, violation in [("original", None, None), *mutations()]:
        stem = folder / (name + "-full")
        wire, image, strict = (stem.with_suffix(ext) for ext in (".wire.json", ".bf", ".cert.bf"))
        if violation:
            program = json.loads(original.read_bytes())
            mutate(program["declarations"][0], name)
            wire.write_text(json.dumps(program))
        source = wire if violation else EXACT
        raw = build("self-build", source, image, "--compiler", guest, "--cross-check")
        require(raw["success"] and raw["cross_checked"] and raw["compiler_sha256"] == hashes[1]
                and raw["sha256"] == digest(image), (name, raw))
        if not violation:
            wire.write_bytes(subprocess.check_output([cli, "inspect", image, "--source"], timeout=30))
            program = json.loads(wire.read_bytes())
            program["declarations"][0].pop("post")
            require(program == json.loads(SOURCE.read_bytes()), "body or input domain changed")
        checked = build("build-total", source, strict)
        row = dict(variant=name, postcondition="full", wire_sha256=digest(wire),
                   module_sha256=digest(image), program_id=raw["program_id"])
        if not violation:
            cert, = checked["verification"]
            require(checked["success"] and checked["total_proven"] and not checked["holes"]
                    and checked["program_id"] == raw["program_id"]
                    and checked["guest"]["compiler_sha256"] == hashes[1]
                    and checked["guest"]["sha256"] == digest(image) and checked["guest"]["cross_checked"]
                    and checked["proof_scope"] == scope(strict, guest)
                    and cert["alias"] == "safe_div" and cert["certificate"]["status"] == "proven", checked)
            calls(cli, strict, cases, raw["program_id"], certified=True)
            row.update(strict="proven", strict_scope="safety_termination_and_exact_signed_division",
                       certified_sha256=digest(strict), certified_vm_calls=len(cases),
                       contract_source_sha256=digest(EXACT), proof_scope=checked["proof_scope"])
        else:
            require(not checked["success"] and not checked.get("total_proven")
                    and "proof_scope" not in checked, (name, checked))
            error = checked["diagnostics"][0]
            details = error["details"]
            require(error["code"] == "E_COUNTEREXAMPLE" and details["underlying_code"] == violation
                    and not any("overruled_proof" in d.get("details", {}) for d in checked["diagnostics"]),
                    (name, error))
            witness = details["counterexample"]
            if violation == "E_POSTCONDITION":
                require((details["result"] == quotient(*witness)) == (name == "wrong_post"), (name, error))
            calls(cli, image, [("safe_div", a, violation) for a in (args, witness)], raw["program_id"])
            row.update(strict="refuted", reason=violation, counterexample=witness,
                       fixed_witness=args, vm_calls=2)
        results.append(row)
    require(len({r["program_id"] for r in results}) == len(results), "lost mutation")
    require(hashes == (digest(cli), digest(guest)), "toolchain changed during division checks")
    return results


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    cli, guest = (Path(p).resolve() for p in sys.argv[1:])
    with tempfile.TemporaryDirectory() as tmp:
        rows = full_division(cli, guest, Path(tmp))
    print(json.dumps(dict(cli_sha256=digest(cli), guest_sha256=digest(guest),
                          harness_sha256=digest(Path(__file__)), safe_div=rows)))
