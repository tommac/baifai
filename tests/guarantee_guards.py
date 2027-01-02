"""Guard facts at call sites in the guest verifier.

Run python3 -B tests/guarantee_guards.py target/cli/baifai target/baifai/rebuilt.bf.
Strict builds check all inputs. VM replays only check the listed witnesses.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from guarantees import HIGH, LOW, calls, digest, require, scope

PER = "fn per(I)->I ? (!= $0 0):(/ 100 $0)"
PAIR = "fn pair(I I)->I ? (!= $0 $1):$0"
BOTH = "(& (!= $1 0) (!= $0 -1))"
GATE = f"fn gate(I I)->I ? {BOTH}:$0"
QUOTIENT = "! (== $ret (if (== $1 0) 0 (/ 100 $1)))"
FALLBACK = "! (if (== $1 0) (== $ret 0) true)"
EXACT = f"! (== $ret (if {BOTH} $0 0))"
DIVISIONS = [([HIGH, 0], 0), ([1, -2], -50), ([0, 1], 100), ([LOW, LOW], 0)]
GATES = [([LOW, 0], 0), ([-1, 1], 0), ([HIGH, -1], HIGH), ([LOW, 1], LOW)]


def specimens():
    # Each caller takes two unrestricted integers. Pair safety-only and result checks.
    for suffix, result in [("", ""), ("_result", QUOTIENT)]:
        for name, body in [
            ("reversed", "(if (!= 0 $1) (@per $1) 0)"),
            ("else", "(if (== 0 $1) 0 (@per $1))"),
            ("negated", "(if (! (== 0 $1)) (@per $1) 0)"),
        ]:
            yield name + suffix, PER, result, body, DIVISIONS, "proven"
        for name, guard in [
            ("wrong_arg", "(!= 0 $0)"),
            ("disjunction", "(| (!= $1 0) (== $0 1))"),
            ("offset", "(!= (w+ $1 1) 0)"),
        ]:
            yield name + suffix, PER, result, f"(if {guard} (@per $1) 0)", [1, 0], "E_PRECONDITION"
        # The second call can run after *either* arm of the first if.
        join = "(let ((v (if (!= $1 0) (@per $1) 0))) (if (== $0 0) (@per $1) v))"
        yield "join" + suffix, PER, result, join, [0, 0], "E_PRECONDITION"

    # Same guard, different proof obligations. Report conservative refusals separately.
    guarded = f"(if {BOTH} (@gate $0 $1) 0)"
    yield "compound", GATE, "", guarded, GATES, "precondition"
    yield "compound_fallback", GATE, FALLBACK, guarded, GATES, "proven"
    yield "compound_exact", GATE, EXACT, guarded, GATES, "postcondition"
    for suffix, result in [("", ""), ("_fallback", FALLBACK)]:
        for name, guard in [("missing", "(!= $1 0)"), ("wrong", "(& (!= $1 0) (!= $0 1))")]:
            yield name + suffix, GATE, result, f"(if {guard} (@gate $0 $1) 0)", [-1, 1], "E_PRECONDITION"
    yield "missing_nonzero", GATE, "", "(if (!= $0 -1) (@gate $0 $1) 0)", [1, 0], "E_PRECONDITION"
    # Parameter index 1 and literal 1 must never share an equality fact.
    yield ("swap", PAIR, "", "(if (!= $1 $0) (@pair $0 $1) 7)",
           [([LOW, LOW], 7), ([HIGH, LOW], HIGH), ([0, 0], 7)], "proven")
    yield "literal", PAIR, "", "(if (!= $0 1) (@pair $0 $1) 7)", [0, 0], "E_PRECONDITION"
    yield "wrong_arm", PAIR, "", "(if (== $1 $0) (@pair $0 $1) 7)", [1, 1], "E_PRECONDITION"
    yield "bad_result", PER, QUOTIENT, "(if (!= $1 0) (@per $1) 5)", [1, 0], "E_POSTCONDITION"
    yield "overflow", "", "", "(if (!= $1 0) (/ $0 $1) 0)", [LOW, -1], "E_OVERFLOW"


def replay(cli, image, pid, args, alias, reason):
    # A callee can have fewer arguments than its caller. Replay the *outer* input.
    req = [{"id": 0, "method": "load", "params": {"path": str(image)}},
           {"id": 1, "method": "call_export",
            "params": {"alias": "check", "args": [{"i64": n} for n in args]}}]
    run = subprocess.run([cli, "serve"], input="".join(json.dumps(q) + "\n" for q in req),
                         text=True, capture_output=True, timeout=30, check=True)
    load, reply = map(json.loads, run.stdout.splitlines())
    require(load["id"] == 0 and load["ok"] and load["result"]["program_id"] == pid
            and not load["result"]["total_claimed"] and not load["result"]["total_proven"], load)
    require(reply["id"] == 1 and reply["ok"] is False, (image, args, reply))
    error = reply["error"]["diagnostics"][0]
    stack = error["witness"]["call_stack"]
    require(error["code"] == reason and error["alias"] == alias and stack[0]["alias"] == "check"
            and stack[0]["args"] == args and stack[-1]["alias"] == alias
            and stack[-1]["args"] == error["witness"]["entry_args"], (image, args, error))


def guards(cli, guest, folder):
    hashes = digest(cli), digest(guest)

    def build(command, src, output, *args):
        run = subprocess.run([cli, command, src, output, *args, "--json", "--full"],
                             env=dict(os.environ, BAIFAI_COMPILER=str(guest)),
                             stdout=subprocess.PIPE, timeout=30)
        reply = json.loads(run.stdout)
        require(run.returncode == (0 if reply["success"] else 1) and output.is_file() == reply["success"]
                and not reply.get("omitted"), (src, reply))
        return reply

    def verify_one(specimen):
        name, callee, result, body, inputs, expected = specimen
        src = folder / f"{name}.bfc"
        src.write_text(f"!bf2 trial\n{callee}\nfn check(I I)->I {result}:{body}\n")
        image, strict = src.with_suffix(".bf"), src.with_suffix(".cert.bf")
        raw = build("self-build", src, image, "--compiler", guest, "--cross-check")
        require(raw["success"] and raw["cross_checked"] and not raw["partial"]
                and raw["compiler_sha256"] == hashes[1] and raw["sha256"] == digest(image), (src, raw))
        pid = raw["program_id"]
        row = dict(name=name, source_sha256=digest(src), program_id=pid, module_sha256=digest(image))
        invalid = expected.startswith("E_")
        if invalid:
            alias = {PER: "per", PAIR: "pair", GATE: "gate"}[callee] if expected == "E_PRECONDITION" else "check"
            replay(cli, image, pid, inputs, alias, expected)
            row.update(fixed_witness=inputs, reason=expected, raw_vm_calls=1)
        else:
            cases = [("check", args, value) for args, value in inputs]
            calls(cli, image, cases, pid)
            row.update(raw_vm_calls=len(cases))
        reply = build("build-total", src, strict, "--no-cache")
        if reply["success"]:
            require(expected == "proven" and reply["total_proven"] and not reply["holes"]
                    and reply["guest"]["cross_checked"] and reply["guest"]["sha256"] == raw["sha256"]
                    and reply["program_id"] == reply["guest"]["program_id"] == pid
                    and reply["guest"]["compiler_sha256"] == hashes[1]
                    and reply["proof_scope"] == scope(strict, guest)
                    and len(reply["verification"]) == raw["nodes"]
                    and all(v["certificate"]["status"] == "proven" for v in reply["verification"]), (name, reply))
            calls(cli, strict, cases, pid, certified=True)
            row.update(strict="proven", proof_scope=reply["proof_scope"], certified_vm_calls=len(cases))
        else:
            require(expected != "proven" and not reply.get("total_proven") and "proof_scope" not in reply
                    and not any("overruled_proof" in (d.get("details") or {}) for d in reply["diagnostics"]),
                    (name, reply))
            error = reply["diagnostics"][0]
            details = error["details"]
            if error["code"] == "E_TOTAL_UNPROVEN":
                # The join may stay unproven even though the fixed input demonstrably traps.
                obligation = "precondition" if name == "join" else expected
                require(obligation in ("precondition", "postcondition")
                        and details["obligation"] == obligation, (name, error))
                row.update(strict="unproven", obligation=obligation)
            else:
                require(invalid and error["code"] == "E_COUNTEREXAMPLE" and error["alias"] == alias
                        and details["underlying_code"] == expected
                        and details["counterexample"] == error["witness"]["call_stack"][0]["args"], (name, error))
                replay(cli, image, pid, details["counterexample"], alias, expected)
                row.update(strict="refuted", counterexample=details["counterexample"], raw_vm_calls=2)
        return row

    # Each chain owns its source, raw module and proof artifact. Keep builds,
    # witnesses and certified replays ordered within a chain. Consume every
    # result in declaration order, propagating worker failures to the gate.
    jobs = list(specimens())
    require(len({job[0] for job in jobs}) == len(jobs) == 27, "duplicate or missing guard input")
    with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        rows = list(pool.map(verify_one, jobs))
    require(len(rows) == len({row["program_id"] for row in rows}) == 27, "missing or duplicate guard variant")
    require(hashes == (digest(cli), digest(guest)), "toolchain changed during guard checks")
    return dict(cli_sha256=hashes[0], guest_sha256=hashes[1], results=rows)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(guards(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp))))
