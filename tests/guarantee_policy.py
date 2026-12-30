"""An external caller keeps one rule across multiple revisions. No signing authority here."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from guarantees import block, calls, digest, require

BASE = """!bf2 controlled
fn keep(I)->I ! (== $ret $0):$0
fn answer(I)->B:(== $0 42)
fn oracle(I)->B:(@answer $0)
test sample:(assert (@oracle (@keep 42)))
test independent:(assert (== (+ 2 3) 5))
"""


def exercise(cli, guest, root):
    env = dict(os.environ, BAIFAI_COMPILER=str(guest))
    hashes = digest(cli), digest(guest)
    observed = {}
    patch = root / "transaction.json"

    def command(*args):
        run = subprocess.run([cli, *args, "--full", "--json"], env=env, stdout=subprocess.PIPE,
                             text=True, timeout=60)
        reply = json.loads(run.stdout)
        require(run.returncode == (0 if reply["success"] else 1), reply)
        return reply

    def build(name, text):
        src, out = root / (name + ".bfc"), root / (name + ".bf")
        src.write_text(text)
        reply = command("self-build", src, out, "--compiler", guest, "--cross-check")
        require(reply["success"] and reply["cross_checked"] and reply["sha256"] == digest(out), reply)
        return out

    def commit(name, base, pin, expected, *ops, entry="keep"):
        original = digest(base)
        dest = base if expected else root / (name + ".bf")
        patch.write_text(json.dumps(dict(operations=ops)))
        reply = command("commit", base, patch, dest, "--require-proven", "--edit-entry", entry, *pin)
        require(digest(base) == original, (name, "changed base after refusal or separate output"))
        if expected:
            require(not reply["success"] and "proof_scope" not in reply
                    and reply["diagnostics"][0]["code"] == expected, (name, reply))
            observed[name] = expected
            return
        require(reply["success"], (name, reply))
        scope = reply["proof_scope"]
        require(scope["base_sha256"] == original and scope["artifact_sha256"] == digest(dest)
                and scope["compiler_sha256"] == hashes[1] and scope["edit_entry"] == entry
                and scope["pin"] == pin[0].split("-")[-1] and scope["protected_aliases"] == [entry]
                and scope["vm_refinement"] == scope["native_refinement"] == "unproven"
                and scope["policy"] == dict(version=1, effects=[], tests="all", max_steps=100000, max_depth=1000)
                and len(bytes.fromhex(scope["policy_sha256"])) == 32
                and all(r["certificate"]["status"] == "proven" for r in reply["verification"])
                and {r["name"] for r in reply["tests"] if r["status"] == "passed"} == {"sample", "independent"},
                (name, reply))
        if pin[0] == "--require-policy":
            require(pin[1] == scope["policy_sha256"], (name, scope))
        calls(cli, dest, [(entry, [v], v) for v in (-2**63, 0, 42, 2**63-1)], reply["program_id"])
        observed[name] = scope["artifact_sha256"]
        return dest, scope["policy_sha256"]

    base = build("approved", BASE)
    first = ("--require-base", digest(base))

    def replace(target, result, rows=(), region="body"):
        return dict(op="patch_block", target=target, region=region, block=0,
                    replacement=block(list(rows), ["ret", result]))

    v1, policy = commit("first", base, first, None, replace("keep", "%0", [[0, "add", "$0", 0]]))
    again = ("--require-policy", policy)
    v2, _ = commit("second", v1, again, None, replace("keep", "%0", [[0, "sub", "$0", 0]]))
    commit("third", v2, again, None, replace("keep", "$0"))
    require(len({observed[k] for k in ("first", "second", "third")}) == 3, observed)
    commit("stale_base", v1, first, "E_BASE_MISMATCH")
    commit("wrong_policy", base, ("--require-policy", "0" * 64), "E_POLICY_MISMATCH")
    commit("no_post", base, first, "E_POLICY_ENTRY", entry="oracle")
    commit("bad_body", v1, again, "E_COUNTEREXAMPLE", replace("keep", 42))
    commit("change_rule", v1, again, "E_CHANGED_GOAL", replace("keep", True, region="post"))
    commit("change_oracle", v1, again, "E_CHANGED_TESTS", replace("oracle", True))
    commit("nested_oracle", v1, again, "E_CHANGED_TESTS", replace("answer", True))
    commit("rename_test", v1, again, "E_CHANGED_TESTS", dict(op="set_alias", alias="new", target="sample"))
    for key, text in [
        ("replacement_base", BASE.replace("(== $ret $0):$0", "true:42")),
        ("replacement_oracle", BASE.replace("(== $0 42)", "true")),
        ("replacement_test", BASE.replace("test independent", "test other")),
        ("narrower", BASE.replace(" ! ", " ? (== $0 42) ! ")),
    ]:
        forged = build(key, text)
        commit(key, forged, again, "E_POLICY_MISMATCH")
    failing = build("fails", BASE.replace("(+ 2 3) 5", "(+ 2 3) 6"))
    commit("unaffected_failure", failing, ("--require-base", digest(failing)), "E_TEST_ASSERT")
    effect = build("effects", BASE + "fn output(S)->U eff(io.out):(emit $0)\n")
    commit("unexpected_effect", effect, ("--require-base", digest(effect)), "E_POLICY_EFFECT")
    for extra in [first, ("--edit-entry", "keep"), (*first, *again, "--edit-entry", "keep"),
                  (*first, "--edit-entry", "keep", "--allow-io", "--run-affected"),
                  (*first, "--edit-entry", "keep", "--allow-partial")]:
        dest = root / "invalid.bf"
        proc = subprocess.run([cli, "commit", base, patch, dest, "--require-proven", *extra],
                              env=env, capture_output=True, timeout=30)
        require(proc.returncode != 0 and not dest.exists() and b"Usage:" in proc.stderr, (extra, proc))
    require(hashes == (digest(cli), digest(guest)), "command changed")
    return dict(policy_sha256=policy, cli_sha256=hashes[0], compiler_sha256=hashes[1],
                invalid_option_sets=5, decisions=observed)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        print(json.dumps(exercise(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(temp))))
