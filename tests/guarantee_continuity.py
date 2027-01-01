"""A pinned edit must leave the next edit under the very same operator policy.

Run python3 -B tests/guarantee_continuity.py target/cli/baifai target/baifai/rebuilt.bf.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from guarantees import LOW, block, calls, digest, require

# Fixed test fixture only. The 2.2.0 guest cd204e521761 built this base.
# Guest 654a7b22dba0 enrolled the approved bytes with an empty transaction.
# The digest of policy version 2 was worked out from what the released 2.3.0 shows of these bytes, by a script
# that gives 2.3.0's own digest for version 1. Never derive these expectations from the candidate, its output or a refusal.
APPROVED = "c8471954d6b7bce6d591820e27e33be45c71ead9c29fedb83945a437aa610f7f"
POLICY = "9e2d8600090e75255ac7aa18dfdcfd30ddb376a91f184aeefdf2e1560d04493c"
OLD = "d410859853545e8d56bcb147cab451c280617e108dd76f0f05320930112650e2"  # version 1, which bound no names
SOURCE = """!bf2 guarded
fn safe(I I I)->I ! (| (!= $1 0) (== $ret $2)):(sdiv_or $0 $1 $2)
test zero:(assert (== (@safe 9 0 42) 42))
fn keep(I)->I ! (== $ret $0):$0
test independent:(assert (== (@keep 7) 7))
"""


def exercise(cli, guest, root):
    hashes = digest(cli), digest(guest)
    source, base, patch = (root / n for n in ("approved.bfc", "approved.bf", "transaction.json"))
    source.write_text(SOURCE)
    outcomes, failures = {}, {}

    def run(*args):
        return subprocess.run([cli, *args, "--json"], capture_output=True, timeout=30,
                              env=dict(os.environ, BAIFAI_COMPILER=str(guest)))

    built = run("self-build", source, base, "--compiler", guest, "--cross-check")
    raw = json.loads(built.stdout)
    require(built.returncode == 0 and raw["success"] and raw["cross_checked"]
            and raw["compiler_sha256"] == hashes[1] and raw["sha256"] == digest(base) == APPROVED, raw)

    def commit(name, before, *ops, entry="safe", expected=None, flags=(), policy=POLICY):
        original, out = digest(before), root / (name + ".bf")
        pin = ("--require-base", APPROVED) if before == base else ("--require-policy", policy)
        patch.write_text(json.dumps(dict(operations=ops)))
        proc = run("commit", before, patch, out, "--require-proven", "--edit-entry", entry, *pin, *flags)
        require(digest(before) == original, (name, "input changed"))
        if expected == "usage":
            require(proc.returncode == 2 and b"Usage:" in proc.stderr and not out.exists(), (name, proc))
            outcomes[name] = expected
            return
        reply = json.loads(proc.stdout)
        if expected:
            if (proc.returncode != 1 or reply["success"] or "proof_scope" in reply or out.exists()
                    or reply["diagnostics"][0]["code"] != expected):
                failures[name] = reply
            outcomes[name] = expected
            return
        require(proc.returncode == 0 and reply["success"], (name, reply))
        scope = reply["proof_scope"]
        require(scope["base_sha256"] == original and scope["artifact_sha256"] == digest(out)
                and scope["compiler_sha256"] == hashes[1] and scope["policy_sha256"] == POLICY
                and scope["gate"] == "require_proven" and scope["edit_entry"] == "safe"
                and scope["protected_aliases"] == ["keep", "safe"]
                and scope["pin"] == ("base" if before == base else "policy")
                and scope["policy"] == dict(version=2, effects=[], tests="all", max_depth=1000, max_steps=100000)
                and scope["vm_refinement"] == scope["native_refinement"] == "unproven"
                and {r["name"] for r in reply["tests"] if r["status"] == "passed"} == {"zero", "independent"}
                and all(r["certificate"]["status"] == "proven" for r in reply["verification"]), (name, reply))
        calls(cli, out, [("safe", [9, 0, -7], -7), ("safe", [LOW, -1, 42], 42),
                         ("safe", [-7, 3, 42], -2), ("keep", [LOW], LOW)], reply["program_id"])
        outcomes[name] = digest(out)
        return out

    def region(row):
        return {"b": [block([row], ["ret", "%0"])]}

    def add(declaration):
        return dict(op="upsert", declaration=declaration)

    enrolled = commit("enroll", base)
    # Even --run-affected must execute the unaffected test under a pin.
    copy = dict(op="patch_block", target="safe", region="body", block=5,
                replacement=block([[8, "copy", "$2"]], ["jmp", [9, "%8"]]))
    edited = commit("edit", enrolled, copy, flags=("--run-affected",))
    helper = {"k": "fn", "bind": "constant", "in": [], "out": "i64", "body": region([0, "copy", 6])}
    extended = commit("helper", edited, add(helper))
    require(len(set(outcomes.values())) == 3, outcomes)
    commit("resume", extended)
    # An approval under version 1 said nothing about names, so it doesn't count as one of version 2.
    commit("old_version", extended, policy=OLD, expected="E_POLICY_MISMATCH")
    commit("other_valid_entry", edited, entry="keep", expected="E_POLICY_MISMATCH")
    test = {"k": "test", "in": [], "out": "unit", "body": region([0, "assert", True])}
    commit("named", edited, add(dict(test, bind="added")), expected="E_CHANGED_TESTS")
    commit("anonymous", edited, add(test), expected="E_CHANGED_TESTS")
    effect = {"k": "fn", "bind": "show", "in": ["str"], "out": "unit", "eff": ["io.out"],
              "body": region([0, "emit", "$0"])}
    commit("effect", edited, add(effect), expected="E_POLICY_EFFECT")
    for name, flags in [("steps", ("--max-steps", "100001")), ("depth", ("--max-depth", "1001")),
                        ("duplicate_entry", ("--edit-entry", "keep"))]:
        commit(name, edited, expected="usage", flags=flags)

    # Each additional requirement is true. Only a new operator decision can add it.
    for name, op in [
        ("post", add(dict(helper, post=region([0, "eq", "$ret", 6])))),
        ("pre", add(dict(helper, pre=region([0, "eq", 6, 6])))),
        ("alias", dict(op="set_alias", alias="mirror", target="keep")),
    ]:
        for mode, before in [("base", base), ("policy", edited)]:
            commit(mode + "_" + name, before, op, expected="E_POLICY_MISMATCH")

    require(hashes == (digest(cli), digest(guest)), "toolchain changed during pinned edits")
    require(not failures, failures)
    return dict(cli_sha256=hashes[0], compiler_sha256=hashes[1], policy_sha256=POLICY, outcomes=outcomes)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(exercise(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp))))
