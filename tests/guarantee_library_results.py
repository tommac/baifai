"""Replay three proposed result obligations without changing the frozen edition.

Run python3 -B tests/guarantee_library_results.py target/cli/baifai target/baifai/rebuilt.bf.
The report is evidence of this test run only. No approval, enrollment or production edit.
"""
import hashlib
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from guarantee_coverage import MANIFEST, PIN, frozen, unpack
from guarantees import HIGH, LOW, calls, digest, require, scope

POSTS = Path(__file__).with_name("guarantees") / "library-postconditions.json"
POSTS_SHA = "8a997a31320c775d97617f886126bd6563479e3783881bed88acafb1f3c0504b"
# Expected IDs include the postcondition and all tests. A changed lowering requires review.
PROGRAMS = {
    "safe_division": "ac352f7c4113816b7b7fa51d322b29f87976194fae1699fd1d5f7af533562a3b",
    "minimum_of_two": "ca44f17f515a41caa1f11268005d5adc1d23441f0af98cc18a25006d445ee7b1",
    "clamp_percentage": "e6151cad71b80182d66b078f7361b0f668670669c036d390d0f8a87a45968ae0",
}
# Each wrong implementation still passes all its source tests.
WRONG = {
    "safe_division": "(sdiv_or $0 $1 -1)",
    "minimum_of_two": "(if (== $0 $1) 0 (if (< $0 $1) $0 $1))",
    "clamp_percentage": "(if (> $0 50) 100 (clamp $0 0 100))",
}


def quotient(x, y, fallback):
    if y == 0 or (x == LOW and y == -1):
        return fallback
    magnitude = abs(x) // abs(y)
    return -magnitude if (x < 0) != (y < 0) else magnitude


EDGES = [LOW, LOW + 1, -7, -3, -1, 0, 1, 2, 3, 7, HIGH - 1, HIGH]
CASES = {
    "safe_division": (quotient, [EDGES, EDGES, [LOW, -1, 0, 42, HIGH]]),
    "minimum_of_two": (min, [EDGES, EDGES]),
    "clamp_percentage": (lambda x: min(100, max(0, x)), [EDGES + [50, 51, 99, 100, 101]]),
}


def exercise(cli, guest, root, row, post):
    path, baseline, source_sha, aliases = row
    [(name, base_node, eligibility)] = aliases
    original = root / path
    require(eligibility == "eligible" and digest(original) == source_sha, path)
    prefix, rest = original.read_bytes().split(b"->I:")
    body, tests = rest.split(b"\n", 1)
    oracle, domains = CASES[name]
    require(prefix.endswith(("fn " + name + "(" + " ".join(["I"] * len(domains)) + ")").encode()), path)

    def command(*args, refused=False):
        proc = subprocess.run([cli, *args, "--json", "--full"], cwd=root, timeout=120,
                              env={**os.environ, "BAIFAI_COMPILER": str(guest)}, text=True, stdout=subprocess.PIPE)
        reply = json.loads(proc.stdout)
        require(proc.returncode == int(refused) and not reply.get("omitted")
                and not any("overruled_proof" in (d.get("details") or {}) for d in reply.get("diagnostics", [])),
                (path, args, reply))
        return reply

    def replay(image, program):
        run = command("run", image)
        require(run["success"] and run["program_id"] == program
                and [(t["name"], t["status"]) for t in run["tests"]] == [("check", "passed")], run)

    def strict(src, program, contracted):
        image = src.with_suffix(".bf")
        reply = command("build-total", src, image)
        require(reply["success"] and reply["total_proven"] and reply["proof_scope"] == scope(image, guest)
                and reply["guest"]["cross_checked"] and reply["guest"]["compiler_sha256"] == digest(guest)
                and reply["guest"]["program_id"] == reply["program_id"] == program, reply)
        module = command("inspect", image)
        [fn] = [d for d in module["declarations"] if d["k"] == "fn"]
        [proof] = reply["verification"]
        require(not module["partial"] and module["program_id"] == program
                and module["aliases"][name] == "#" + fn["node_id"]
                and fn["node_id"] == proof["node_id"] and proof["alias"] == name
                and proof["certificate"]["status"] == "proven" and ("post" in fn) == contracted
                and not fn["eff"] and "pre" not in fn, reply)
        replay(image, program)
        return image, fn, reply

    # Pin the source and its loaded identity. Add only the result clause in a private copy.
    base, old, _ = strict(original, baseline, False)
    require(old["node_id"] == base_node, path)
    candidate = root / (name + ".bfc")
    head = prefix + b"->I ! " + post.encode() + b":"
    candidate.write_bytes(head + body + b"\n" + tests)
    image, fn, build = strict(candidate, PROGRAMS[name], True)
    require(old["body"] == fn["body"] and old["node_id"] != fn["node_id"], name)
    cases = [(name, args, oracle(*args)) for args in itertools.product(*domains)]
    calls(cli, image, cases, PROGRAMS[name], certified=True)

    # Replay a counterexample on the raw guest build, without using a certificate.
    bad = root / (name + "-wrong.bfc")
    bad.write_bytes(head + WRONG[name].encode() + b"\n" + tests)
    raw = bad.with_suffix(".raw.bf")
    plain = command("self-build", bad, raw, "--compiler", guest, "--cross-check")
    require(plain["success"] and plain["cross_checked"] and plain["compiler_sha256"] == digest(guest)
            and plain["sha256"] == digest(raw) and plain["source_sha256"] == digest(bad), plain)
    loaded = command("inspect", raw)
    [wrong] = [d for d in loaded["declarations"] if d["k"] == "fn"]
    require(not loaded["partial"] and loaded["program_id"] == plain["program_id"]
            and loaded["aliases"][name] == "#" + wrong["node_id"] and wrong["post"] == fn["post"]
            and wrong["body"] != fn["body"] and not wrong["eff"] and "pre" not in wrong, name)
    replay(raw, plain["program_id"])
    refused = bad.with_suffix(".bf")
    result = command("build-total", bad, refused, refused=True)
    require(result["success"] is False and "proof_scope" not in result and not result.get("total_proven")
            and not refused.exists(), result)
    fault = result["diagnostics"][0]
    details = fault["details"]
    args = details["counterexample"]
    require(fault["code"] == "E_COUNTEREXAMPLE" and fault["alias"] == name
            and fault["node_id"] == wrong["node_id"] and args == fault["witness"]["entry_args"]
            and details["underlying_code"] == "E_POSTCONDITION" and details["result"] != oracle(*args), fault)
    calls(cli, raw, [(name, args, "E_POSTCONDITION")], plain["program_id"])
    calls(cli, image, [(name, args, oracle(*args))], PROGRAMS[name], certified=True)
    survey = command("faults", image, "--proof")
    require(survey["success"] and survey["tried"] == survey["possible"] and not survey["untested"], survey)
    return {
        "path": path, "alias": name, "post": post,
        "baseline": dict(source_sha256=source_sha, program_id=baseline, node_id=base_node,
                         artifact_sha256=digest(base)),
        "source_sha256": digest(candidate), "program_id": PROGRAMS[name], "node_id": fn["node_id"],
        "certificate": build["verification"][0]["certificate"], "scope": build["proof_scope"],
        "edge_calls": len(cases), "fault_survey": survey,
        "control": dict(source_sha256=digest(bad), raw_sha256=digest(raw), node_id=wrong["node_id"],
                        program_id=plain["program_id"], original_tests="passed", strict="refuted",
                        witness=args, expected=oracle(*args), observed=details["result"], vm="E_POSTCONDITION"),
    }


def trial(cli, guest, root):
    paths = [cli, guest, POSTS, Path(__file__)]
    before = [digest(p) for p in paths]
    raw = POSTS.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == before[2] == POSTS_SHA, "changed result obligations")
    proposals = json.loads(raw)
    rows, _ = frozen()
    unpack(rows, root)
    results = [exercise(cli, guest, root, row, proposals[row[0]]) for row in rows if row[0] in proposals]
    require(len(results) == len(proposals) == 3 and {r["alias"] for r in results} == set(PROGRAMS), results)
    require(before == [digest(p) for p in paths], "changed inputs")
    return dict(status="proposed", library=PIN, baseline_manifest_sha256=MANIFEST, cli_sha256=before[0],
                compiler_sha256=before[1], obligations_sha256=before[2], harness_sha256=before[3], entries=results)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(trial(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp))))
