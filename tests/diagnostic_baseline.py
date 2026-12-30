"""New guest fixtures for the six-fault and 14-field goals in evolution/ITERATIONS.md.

Run target/bench-env/bin/python -B tests/diagnostic_baseline.py CLI GUEST.
Uses the same local tokenizer cache as guarantee_trial. A passing baseline
reports observations, including unmet goals. These are independent fixtures,
not a replay of the historical host inputs.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from guarantee_trial import tokenizer
from guarantees import digest, require, scope

SIX = """!bf2 errors
fn parse(I)->I:(step $0)
fn typed(I)->I:true
fn same(I)->I ! (== $ret $0):0
fn hundred(I)->I:(/ 100 $0)
fn left()->I:1
fn right()->I:2
fn parse_again(I)->I:(@same (@parse $0))
fn typed_again(I)->I:(@same (@typed $0))
test answers:(do (assert (== (@left) 4)) (assert (== (@right) 7)))
"""
# The two callers have no independent fault. Both asserts and the result
# requirement remain byte-identical while only implementation bodies change.
FIXES = [
    {"syntax": ("(step $0)", "(copy $0)")},
    {"type": ("->I:true", "->I:$0")},
    {"result": ("(== $ret $0):0", "(== $ret $0):$0"),
     "zero": ("(/ 100 $0)", "(sdiv_or 100 $0 0)")},
    {"left": ("left()->I:1", "left()->I:4")},
    {"right": ("right()->I:2", "right()->I:7")},
]
FIELDS = "id qty price tax fee total paid day month year src dst row line".split()


def record(skip=None):
    fields = " ".join(name + (":B" if name == "paid" else ":I") for name in FIELDS)
    lines = ["!bf2p fields", f"!rec Order({fields})"]
    for n in range(6):
        values = [str(i + 1) for i in range(14)]
        values[6], values[13] = "true", str(14 + n)
        if skip is not None:
            values.pop(skip)
        lines += [f"!fn build{n}()->Order", f" ret (tup {' '.join(values)})"]
    return "\n".join(lines) + "\n"


def findings(errors):
    seen = set()
    for err in errors:
        code, alias = err["code"], err.get("alias")
        require(alias not in ("parse_again", "typed_again"), err)
        if code == "E_COMPACT_SYNTAX" and "step" in err["message"]:
            seen.add("syntax")
        elif (code, alias) == ("E_RETURN", "typed"):
            seen.add("type")
        elif code == "E_COUNTEREXAMPLE":
            detail = err["details"]
            if alias == "hundred" and detail["underlying_code"] == "E_DIV_ZERO" and detail["counterexample"] == [0]:
                seen.add("zero")
            if alias == "same" and detail["underlying_code"] == "E_POSTCONDITION":
                require(detail["counterexample"] != [detail["result"]], err)
                seen.add("result")
        elif (code, alias) == ("E_TEST_ASSERT", "answers"):
            pair = tuple(op["value"] for op in err["witness"]["operands"])
            seen.add({(1, 4): "left", (2, 7): "right"}[pair])
    return seen


def measure(cli, guest, folder):
    encode = tokenizer()
    hashes = digest(cli), digest(guest)
    require(len(encode(SIX)) == 115 and len(FIELDS) == 14, "fixture changed")
    env = dict(os.environ, BAIFAI_COMPILER=str(guest))

    def run(*args):
        return subprocess.run([cli, *args], env=env, cwd=folder, text=True, capture_output=True, timeout=30)

    def build(text, kind, success=False):
        src = folder / ("trial." + kind)
        out = folder / "trial.bf"
        src.write_text(text)
        out.unlink(missing_ok=True)
        args = ("build-total", src.name, out.name)
        default = run(*args, "--json")
        reply = json.loads(default.stdout)
        require(default.returncode == int(not success) and reply["success"] is success
                and out.exists() is success, reply)
        row = dict(source_sha256=digest(src), source_tokens=len(encode(text)),
                   json_tokens=len(encode(default.stdout)))
        if success:
            require(reply["total_proven"] and reply["proof_scope"] == scope(out, guest)
                    and reply["guest"]["cross_checked"] and not reply["holes"], reply)
            row.update(program_id=reply["program_id"], artifact_sha256=digest(out))
            return row
        require(not reply.get("total_proven") and "proof_scope" not in reply, reply)
        if any(e["code"] == "E_TEST_ASSERT" for e in reply["diagnostics"]):
            require(not any(t["name"] == "answers" and t["status"] == "passed"
                            for t in reply.get("tests", [])), reply)
        plain = run(*args)
        require(plain.returncode == 1 and not out.exists(), plain)
        message = plain.stdout + plain.stderr
        row["text_tokens"] = len(encode(message))
        if reply.get("omitted"):
            full = run(*args, "--json", "--full")
            require(full.returncode == 1 and not out.exists(), full)
            details = json.loads(full.stdout)
            require(not details["success"] and not details.get("omitted")
                    and "proof_scope" not in details, details)
            row["full_json_tokens"] = len(encode(full.stdout))
        return row, reply["diagnostics"], message

    rounds = []
    source = SIX
    for fixes in FIXES:
        row, errors, _ = build(source, "bfc")
        found = findings(errors)
        require(set(fixes) <= found, errors)
        row.update(faults=sorted(found))
        rounds.append(row)
        for old, new in fixes.values():
            require(source.count(old) == 1, old)
            source = source.replace(old, new)
    repaired = build(source, "bfc", True)
    tests = json.loads(run("run", "trial.bf", "--json").stdout)
    require(tests["success"] and tests["program_id"] == repaired["program_id"]
            and [(t["name"], t["status"]) for t in tests["tests"]] == [("answers", "passed")], tests)

    records = {}
    for name, missing, possible in [("unique", 6, ["paid"]), ("ambiguous", 2, FIELDS[:6])]:
        row, errors, plain = build(record(missing), "bfp")
        require(len(errors) == 6 and {e["alias"] for e in errors} == {f"build{i}" for i in range(6)}, errors)
        for error in errors:
            require(error["code"] == "E_RETURN", error)
            types = error["details"]
            before, after = (types[key]["tuple"] for key in ("expected", "found"))
            candidates = [FIELDS[i] for i in range(14) if before[:i] + before[i+1:] == after]
            require(len(before) == 14 and len(after) == 13 and candidates == possible, error)
        named = [field for field in possible if "Order." + field in plain]
        require(name != "ambiguous" or len(named) != 1, "spurious unique field")
        row.update(possible_missing_fields=possible, explicit_order_paths=named,
                   within_300_text_tokens=row["text_tokens"] <= 300)
        records[name] = row
    records["complete"] = build(record(), "bfp", True)
    require(hashes == (digest(cli), digest(guest)), "toolchain changed during diagnostics")
    return dict(cli_sha256=hashes[0], compiler_sha256=hashes[1], encoding="o200k_base",
                first_reply_faults=len(rounds[0]["faults"]), failures=rounds, repaired=repaired, records=records)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(measure(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp))))
