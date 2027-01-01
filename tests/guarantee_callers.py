"""Under a pin, a name that an approved test reached goes on meaning the code that was tested.

Run python3 -B tests/guarantee_callers.py target/cli/baifai target/baifai/rebuilt.bf.
Until 2.3.0 each of the four attacks below returned `success`, the approved policy and a passed
test although `fee` had been replaced by 0. Nothing here is enrolled from a refused edit.
"""
import concurrent.futures as cf
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from guarantees import block, calls, digest, require

# `bill` is what the approved test calls. `fee` is only reached through it.
SHOP = """!bf2 shop
fn fee(I)->I ! (& (>= $ret 0) (<= $ret 2000)):(clamp (wmul 50 $0) 0 2000)
{twin}fn bill(I)->I:(+ 100 (@fee $0))
test three_days_late:(assert (== (@bill 3) 250))
"""
TWIN = "fn fee_b(I)->I ! (& (>= $ret 0) (<= $ret 2000)):(clamp (wmul 50 $0) 0 2000)\n"
# Here the test calls the entry by its name, and `step` is only reached through the entry.
CHAIN = """!bf2 chain
fn step(I)->I:(wadd $0 1)
{twin}fn two(I)->I ! (>= $ret 0):(clamp (@step (@step $0)) 0 1000)
test four:(assert (== (@two 2) 4))
"""
STEP_TWIN = "fn step_b(I)->I:(wadd $0 1)\n"
# The contract calls `limit`, and no test does.
RULE = """!bf2 rule
fn limit()->I:10
fn cut(I)->I ! (<= $ret (@limit)):(sel (< $0 10) $0 10)
test under:(assert (== (@cut 3) 3))
"""


def body(*rows, ret):
    return {"b": [block(list(rows), ["ret", ret])]}


def exercise(cli, guest, root):
    env = dict(os.environ, BAIFAI_COMPILER=str(guest))
    hashes = digest(cli), digest(guest)

    def command(*args):
        run = subprocess.run([cli, *args, "--full", "--json"], env=env, stdout=subprocess.PIPE, text=True, timeout=120)
        reply = json.loads(run.stdout)
        require(run.returncode == (0 if reply["success"] else 1), reply)
        return reply

    def build(name, text):
        source, image = root / (name + ".bfc"), root / (name + ".bf")
        source.write_text(text)
        reply = command("self-build", source, image, "--compiler", guest, "--cross-check")
        require(reply["success"] and reply["cross_checked"], reply)
        return image

    def transaction(name, ops):
        path = root / (name + ".json")
        path.write_text(json.dumps(dict(operations=ops)))
        return path

    def commit(name, base, entry, pin, ops, expected=None, alias=None):
        """The policy of an accepted edit; a refused one must name `expected` and leave nothing behind."""
        out, before = root / (name + ".out.bf"), digest(base)
        reply = command("commit", base, transaction(name, ops), out, "--require-proven", "--edit-entry", entry, *pin)
        require(digest(base) == before, (name, "changed base"))
        if expected:
            first = (reply.get("diagnostics") or [{}])[0]
            require(not reply["success"] and "proof_scope" not in reply and not out.exists()
                    and first["code"] == expected and (alias is None or first["alias"] == alias), (name, expected, reply))
            return expected
        require(reply["success"] and reply["proof_scope"]["policy"]["version"] == 2
                and all(t["status"] == "passed" for t in reply["tests"]), (name, reply))
        if pin[0] == "--require-policy":
            require(reply["proof_scope"]["policy_sha256"] == pin[1], (name, reply))
        return out, reply

    def pinned(image):
        return "--require-base", digest(image)

    def unpinned(name, base, ops):
        """The same edit without a pin: it has to be a valid one, so that the pin alone is what refuses it."""
        out = root / (name + ".loose.bf")
        for reply in (command("patch", base, transaction(name + "-loose", ops), out), command("run", out)):
            require(reply["success"], (name, reply))
        return out

    def clamped(value, top, at):
        """The rows that hold `value` between 0 and `top`, numbered from `at`."""
        r = [f"%{at + i}" for i in range(4)]
        return [[at, "lt", value, 0], [at + 1, "sel", r[0], 0, value], [at + 2, "gt", r[1], top], [at + 3, "sel", r[2], top, r[1]]]

    fee = dict(k="fn", bind="fee", eff=[], out="i64", **{"in": ["i64"]},
               post=body([0, "ge", "$ret", 0], [1, "le", "$ret", 2000], [2, "and", "%0", "%1"], ret="%2"))
    free = dict(fee, body=body(ret=0))                      # the change that no test agreed to
    same = dict(fee, body=body([0, "wmul", "$0", 50], *clamped("%0", 2000, 1), ret="%4"))
    bill_b = dict(k="fn", bind="bill", eff=[], out="i64", **{"in": ["i64"]},
                  body=body([0, "call", "@fee_b", "$0"], [1, "add", 100, "%0"], ret="%1"))
    keep = dict(op="upsert", declaration=free, preserve_old_callers=True)
    alias = [dict(op="upsert", declaration=dict(free, bind="fee_new")),
             dict(op="set_alias", alias="fee", target="fee_new"), dict(op="remove_alias", alias="fee_new")]

    def shop():
        base, got = build("shop", SHOP.format(twin="")), {}
        _, enrolled = commit("shop-none", base, "fee", pinned(base), [])
        policy = ("--require-policy", enrolled["proof_scope"]["policy_sha256"])
        for mode, pin in [("base", pinned(base)), ("policy", policy)]:
            for name, ops, code, who in [
                ("preserved", [keep], "E_POLICY_CALLERS", None),
                ("preserved_batch", [dict(op="upsert_batch", declarations=[free], preserve_old_callers=True)], "E_POLICY_CALLERS", None),
                ("moved_alias", alias, "E_CHANGED_NAMES", "fee"),
                ("lost_name", [dict(op="remove_alias", alias="bill")], "E_CHANGED_NAMES", "bill"),
                ("plain", [dict(op="upsert", declaration=free)], "E_CHANGED_TESTS", None),
            ]:
                got[mode + "_" + name] = commit(f"shop-{mode}-{name}", base, "fee", pin, ops, code, who)
        # Without the pin both attacks are valid edits whose affected tests pass: the old code runs in them.
        for name, ops in [("preserved", [keep]), ("moved_alias", alias)]:
            forged = unpinned("shop-" + name, base, ops)
            calls(cli, forged, [("fee", [3], 0), ("bill", [3], 250)])
            # The empty edit afterwards must not pass the result off as what the policy approved.
            got["laundered_" + name] = commit("shop-after-" + name, forged, "fee", policy, [], "E_POLICY_MISMATCH")
        return got

    def twins():
        base, got = build("twin", SHOP.format(twin=TWIN)), {}
        ops = [dict(op="upsert_batch", declarations=[free, bill_b])]
        calls(cli, unpinned("twin", base, ops), [("fee", [3], 0), ("bill", [3], 250)])
        got["twin"] = commit("twin-base", base, "fee", pinned(base), ops, "E_CHANGED_NAMES", "fee")
        return got

    def chain():
        got = {}
        step = dict(k="fn", bind="step", eff=[], out="i64", **{"in": ["i64"]})
        two = dict(k="fn", bind="two", eff=[], out="i64", **{"in": ["i64"]},
                   post=body([0, "ge", "$ret", 0], ret="%0"))
        honest = dict(step, body=body([0, "wadd", 1, "$0"], ret="%0"))
        base = build("chain", CHAIN.format(twin=""))
        # A helper that only the entry uses may change with it: the test runs the new one.
        done, reply = commit("chain-helper", base, "two", pinned(base), [dict(op="upsert", declaration=honest)])
        calls(cli, done, [("step", [6], 7), ("two", [6], 8)], reply["program_id"])
        policy = ("--require-policy", reply["proof_scope"]["policy_sha256"])
        inline = dict(two, body=body([0, "wadd", "$0", 2], *clamped("%0", 1000, 1), ret="%4"))
        # An entry that no longer needs the helper leaves it as it was, and a later edit may take it away.
        after, _ = commit("chain-inline", done, "two", policy, [dict(op="upsert", declaration=inline)])
        commit("chain-tidy", after, "two", policy, [dict(op="remove_alias", alias="step")])
        # But the helper can't change in the very edit in which the tests stop running it.
        broken = dict(step, body=body(ret=0))
        got["unreached_helper"] = commit("chain-unreached", base, "two", pinned(base),
                                         [dict(op="upsert_batch", declarations=[broken, inline])], "E_CHANGED_NAMES", "step")
        # Two names for one code: `step` changes and the entry goes on with the other name.
        base = build("chain2", CHAIN.format(twin=STEP_TWIN))
        other = dict(two, body=body([0, "call", "@step_b", "$0"], [1, "call", "@step_b", "%0"],
                                    *clamped("%1", 1000, 2), ret="%5"))
        got["twin_helper"] = commit("chain-twin", base, "two", pinned(base),
                                    [dict(op="upsert_batch", declarations=[broken, other])], "E_CHANGED_NAMES", "step")
        return got

    def rule():
        base = build("rule", RULE)
        loose = [dict(op="upsert", declaration=dict(k="fn", bind="limit_new", eff=[], out="i64", **{"in": []}, body=body(ret=99))),
                 dict(op="set_alias", alias="limit", target="limit_new"), dict(op="remove_alias", alias="limit_new")]
        return dict(contract_name=commit("rule-limit", base, "cut", pinned(base), loose, "E_CHANGED_NAMES", "limit"))

    def wrapper():
        """An honest edit of what a test reaches through another function: select that function as the entry."""
        base = build("wrapper", SHOP.format(twin="").replace("fn bill(I)->I:", "fn bill(I)->I ! (>= $ret 100):"))
        done, reply = commit("wrapper", base, "bill", pinned(base), [dict(op="upsert", declaration=same)])
        calls(cli, done, [("fee", [3], 150), ("bill", [3], 250)], reply["program_id"])
        commit("wrapper-again", done, "bill", ("--require-policy", reply["proof_scope"]["policy_sha256"]), [])
        return dict(unreached=commit("wrapper-wrong", base, "bill", pinned(base), [dict(op="upsert", declaration=free)], "E_TEST_ASSERT"))

    outcomes = {}
    with cf.ThreadPoolExecutor(5) as pool:
        for job in [pool.submit(f) for f in (shop, twins, chain, rule, wrapper)]:
            outcomes.update(job.result())
    require(hashes == (digest(cli), digest(guest)), "toolchain changed during pinned edits")
    return dict(cli_sha256=hashes[0], compiler_sha256=hashes[1], refusals=outcomes)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(exercise(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp))))
