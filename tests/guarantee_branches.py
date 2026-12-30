"""Guest branch proofs and witness replays on unchanged integer domains.

Run python3 -B tests/guarantee_branches.py target/cli/baifai target/baifai/rebuilt.bf.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from guarantee_trial import FROZEN, RULES, VERSIONS, edits, source
from guarantees import HIGH, LOW, calls, digest, require, scope


def rules():
    selected = {"clock_hour_after", "missing_sentinel", "choose_by_flag"}
    require(digest(RULES) == FROZEN, "changed trial rules")
    for name, expr, examples in map(json.loads, RULES.read_text().splitlines()):
        if name in selected:
            selected.remove(name)
            yield name, source(name, expr, examples[0]), examples
    require(not selected, selected)
    # Whole i64 range. The nested rule needs two independent branch facts.
    for name, expr, examples in [
        ("pair", "(if (== $0 $1) 8 9)",
         [[LOW, LOW, 8], [LOW, HIGH, 9], [HIGH, LOW, 9], [0, 0, 8], [HIGH, HIGH, 8]]),
        ("nested", "(if (== $0 23) 8 (if (== $1 $0) 9 0))",
         [[23, 23, 8], [23, LOW, 8], [0, 0, 9], [HIGH, HIGH, 9], [LOW, HIGH, 0]]),
    ]:
        yield name, f"!bf2 checks\nfn {name}(I I)->I ! (== $ret {expr}):{expr}\n", examples


def controls():
    # Each fixed input violates the stated condition or traps on the indicated path.
    for name, definition, args in [
        ("recur", "(I)->I ~ $0 ? (>= $0 0) ! (== $ret (if (== $0 0) 7 9)):(if (== $0 0) 7 (@recur 0))", [1]),
        ("join", "(I)->I ! (!= $ret 23):(if (== $0 23) 23 $0)", [23]),
        ("wrong_arg", "(I I)->I ! (== $ret (if (== $0 23) 1 0)):(if (== $1 23) 1 0)", [23, 0]),
        ("wrong_pair", "(I I I)->I ! (== $ret (if (== $0 $1) 8 9)):(if (== $2 $0) 8 9)", [1, 1, 0]),
        ("literal", "(I I)->I ! (== $ret (if (== $0 1) 8 9)):(if (== $0 $1) 8 9)", [1, 0]),
        ("register", "(I)->I ! (== $ret (if (== (w+ $0 1) 23) 8 9)):(if (== (w- $0 1) 23) 8 9)", [22]),
        ("less", "(I I)->I ! (if (== $0 $1) true (< $0 $1)):(if (== $1 $0) 0 1)", [HIGH, LOW]),
        ("greater", "(I I)->I ! (if (== $0 $1) true (> $0 $1)):(if (== $1 $0) 0 1)", [LOW, HIGH]),
    ]:
        yield name, definition, args, "E_POSTCONDITION", "post"
    # Both sel inputs are evaluated. Only one excludes 23 after the inner if.
    yield ("selected", "(I I)->I ! (!= $ret 23):(sel (== $1 0) (if (== $0 23) 7 $0) $0)",
           [23, 1], "E_POSTCONDITION", "post", [([23, 0], 7), ([22, 1], 22)])
    yield "overflow", "(I)->I:(if (!= $0 23) (+ $0 1) 0)", [HIGH], "E_OVERFLOW", "body"
    yield "zero", "(I I)->I:(if (== $0 $1) 0 (/ 1 $0))", [0, 1], "E_DIV_ZERO", "body"
    yield "eager", "(I)->I:(sel (== $0 0) 1 (/ 1 $0))", [0], "E_DIV_ZERO", "body"
    yield ("post_zero", "(I I)->I ! (if (== $1 0) true (== $ret (/ 1 $0))):(if (== $0 0) 0 (/ 1 $0))",
           [0, 1], "E_DIV_ZERO", "post")


def branches(cli, guest, root):
    hashes = digest(cli), digest(guest)
    rows = []

    def build(command, src, out, *args):
        run = subprocess.run([cli, command, src, out, *args, "--json", "--full"], timeout=30,
                             env=dict(os.environ, BAIFAI_COMPILER=str(guest)), stdout=subprocess.PIPE)
        reply = json.loads(run.stdout)
        require(run.returncode == (0 if reply["success"] else 1) and out.is_file() == reply["success"]
                and not reply.get("omitted"), (src, reply))
        return reply

    def check(alias, variant, src, examples, violation=None, region="post", passing=()):
        image, strict = src.with_suffix(".bf"), src.with_suffix(".cert.bf")
        raw = build("self-build", src, image, "--compiler", guest, "--cross-check")
        require(raw["success"] and raw["cross_checked"] and not raw["partial"] and raw["compiler_sha256"] == hashes[1]
                and raw["sha256"] == digest(image), (src, raw))
        reply = build("build-total", src, strict)
        pid = raw["program_id"]
        row = dict(alias=alias, variant=variant, source_sha256=digest(src),
                   module_sha256=digest(image), program_id=pid)
        if violation:
            require(not reply["success"] and "proof_scope" not in reply and not reply.get("total_proven")
                    and not any("overruled_proof" in (d.get("details") or {}) for d in reply["diagnostics"]),
                    (src, reply))
            err = reply["diagnostics"][0]
            details = err["details"]
            require(err["code"] == "E_COUNTEREXAMPLE" and err["alias"] == alias
                    and err["coord"]["region"] == region and details["underlying_code"] == violation
                    and details["counterexample"] == err["witness"]["entry_args"], (src, err))
            witness = details["counterexample"]
            cases = [(alias, a, violation) for a in (examples, witness)]
            cases.extend((alias, args, expected) for args, expected in passing)
            calls(cli, image, cases, pid)
            row.update(strict="refuted", reason=violation, region=region, fixed_witness=examples,
                       counterexample=witness, raw_vm_calls=len(cases))
        else:
            cases = [(alias, s[:-1], s[-1]) for s in examples]
            calls(cli, image, cases, pid)
            require(reply["success"] and reply["total_proven"] and not reply["holes"]
                    and reply["program_id"] == reply["guest"]["program_id"] == pid and reply["guest"]["cross_checked"]
                    and reply["guest"]["sha256"] == raw["sha256"] and reply["guest"]["compiler_sha256"] == hashes[1]
                    and reply["proof_scope"] == scope(strict, guest)
                    and any(v["alias"] == alias for v in reply["verification"])
                    and all(v["certificate"]["status"] == "proven" for v in reply["verification"]), (src, reply))
            calls(cli, strict, cases, pid, certified=True)
            row.update(strict="proven", proof_scope=reply["proof_scope"],
                       raw_vm_calls=len(cases), certified_vm_calls=len(cases))
        rows.append(row)
        return image

    # A contradictory premise cannot justify a proof by eliminating every input.
    empty = root / "noinput.bfc"
    empty.write_text("!bf2 checks\nfn noinput(I)->I ? (& (== $0 23) (!= 23 $0)):0\n")
    refused = build("build-total", empty, empty.with_suffix(".bf"))
    require(not refused["success"] and "proof_scope" not in refused and not refused.get("total_proven")
            and refused["diagnostics"][0]["code"] == "E_PRE_UNSAT", refused)
    # Preserve the original result obligation across scalarization. The callee
    # still requires a nonzero input even when the caller promises a result.
    per = "!bf2 division\nfn per(I)->I ? (!= $0 0):(/ 100 $0)\n"
    guarded = "fn guarded(I)->I ! (== $ret (if (== $0 0) 0 (/ 100 $0))):(if (!= $0 0) (@per $0) 0)\n"
    for alias, body, examples in [
        ("guarded", guarded, [[0, 0], [1, 100], [-2, -50], [HIGH, 0]]),
        ("direct", "fn direct(I)->I ? (!= $0 0) ! (== $ret (/ 100 $0)):(@per $0)\n",
         [[1, 100], [-4, -25], [LOW, 0]]),
    ]:
        src = root / f"{alias}.bfc"
        src.write_text(per + body)
        check(alias, "guarded_call", src, examples)
    wrong = root / "wrong_guard.bfc"
    wrong.write_text(per + guarded.replace("(!= $0 0)", "(!= $0 1)"))
    raw = wrong.with_suffix(".bf")
    built = build("self-build", wrong, raw, "--compiler", guest, "--cross-check")
    require(built["success"] and built["cross_checked"] and built["sha256"] == digest(raw), built)
    rejected = build("build-total", wrong, root / "wrong_guard.cert.bf")
    require(not rejected["success"] and "proof_scope" not in rejected and not rejected.get("total_proven"), rejected)
    error = rejected["diagnostics"][0]
    require(error["code"] == "E_COUNTEREXAMPLE" and error["alias"] == "per"
            and error["details"]["underlying_code"] == "E_PRECONDITION"
            and "overruled_proof" not in error["details"]
            and error["details"]["counterexample"] == error["witness"]["entry_args"] == [0], error)
    calls(cli, raw, [("guarded", [0], "E_PRECONDITION")], built["program_id"])
    for alias, definition, examples in rules():
        src = root / f"{alias}.bfc"
        src.write_text(definition)
        original = check(alias, "initial", src, examples)
        wire = json.loads(subprocess.check_output([cli, "inspect", original, "--source"], timeout=30))
        blocks = next(d for d in wire["declarations"] if d["bind"] == alias)["body"]["b"]
        requests = edits(alias, blocks[0], examples[0][-1])
        # Replace only the first branch. Contracts, tests and other blocks stay fixed.
        for variant in (*VERSIONS[1:], "wrong_branch"):
            blocks[0] = requests[variant][0]["replacement"]
            src = root / f"{alias}_{variant}.wire.json"
            src.write_text(json.dumps(wire))
            if variant == "wrong_branch":
                check(alias, variant, src, examples[0][:-1], "E_POSTCONDITION")
            else:
                check(alias, variant, src, examples)
    for alias, definition, *checks in controls():
        src = root / f"{alias}.bfc"
        src.write_text(f"!bf2 checks\nfn {alias}{definition}\n")
        check(alias, "control", src, *checks)
    require(len({r["program_id"] for r in rows}) == len(rows), "duplicate branch variant")
    require(hashes == (digest(cli), digest(guest)), "toolchain changed during branch checks")
    return rows


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    cli, guest = (Path(p).resolve() for p in sys.argv[1:])
    with tempfile.TemporaryDirectory() as tmp:
        results = branches(cli, guest, Path(tmp))
    print(json.dumps(dict(cli_sha256=digest(cli), guest_sha256=digest(guest),
                          harness_sha256=digest(Path(__file__)), branches=results)))
