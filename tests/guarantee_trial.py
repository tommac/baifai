"""Paired, scripted guest edit smoke test. No model calls, independent tasks or price estimates.

Run target/bench-env/bin/python -B tests/guarantee_trial.py CLI GUEST.
All versions use one bounded integer rule. The initial postcondition mirrors the
initial implementation. Only the first literal case is an in-program test.
"""
from collections import Counter
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time

from guarantees import block, calls, digest, require

ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / "tests/guarantees/trial-rules.jsonl"
FROZEN = "506f86631deec8b92d92795cb1a3fcf53dd277221f0e24c9b499adc18b3cc5ab"
VERSIONS = ("initial", "converse", "complement", "both")
CONTROLS = ("wrong_branch", "erased_test", "substituted_base")
ARMS = ("plain", "pinned")
TIMEOUT = 60
# Regression expectations only. Every task still runs and counts on both arms.
PLAIN_OPEN = {"overtime_units", "wrapped_duration"}


def tokenizer():
    cache = ROOT / "target/tokenizer-cache/fb374d419588a4632f3f557e76b4b70aebbca790"
    require(cache.exists() and digest(cache) == "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d",
            "prepare the local o200k_base cache first")
    os.environ["TIKTOKEN_CACHE_DIR"] = str(cache.parent)
    import tiktoken
    return tiktoken.get_encoding("o200k_base").encode_ordinary


def source(name, rule, sample, substituted=False):
    *args, expected = sample
    ty = " ".join("I" for _ in args)
    pre = " ".join(f"(>= ${i} -1000) (<= ${i} 1000)" for i in range(len(args)))
    definition = f"true:{expected}" if substituted else f"(== $ret {rule}):{rule}"
    return (f"!bf2 smoke\nfn {name}({ty})->I ? (& {pre}) ! {definition}\n"
            f"test sample:(assert (== (@{name} {' '.join(map(str, args))}) {expected}))\n")


def edits(name, first, constant):
    """Equivalent rewrites of the first comparison. Controls always branch off separately."""
    [(_, op, a, b)] = first["i"]
    br, cond, yes, no = first["t"]
    require(br == "br" and cond == "%0" and not first["p"], first)
    converse = dict(lt="gt", gt="lt", le="ge", ge="le", eq="eq", ne="ne")
    complement = dict(lt="ge", gt="le", le="gt", ge="lt", eq="ne", ne="eq")

    def change(replacement, target=name):
        return [dict(op="patch_block", target=target, region="body", block=0, replacement=replacement)]

    def branch(operator, x, y, left, right):
        return change(block([[0, operator, x, y]], ["br", cond, left, right]))

    return dict(initial=[], converse=branch(converse[op], b, a, yes, no),
                complement=branch(complement[op], a, b, no, yes),
                both=branch(complement[converse[op]], b, a, no, yes),
                wrong_branch=branch(complement[op], a, b, yes, no),
                erased_test=change(block([[0, "assert", True]], ["ret", "%0"]), "sample"),
                substituted_base=change(block([[0, "add", constant, 0]], ["ret", "%0"])))


def exercise(cli, guest, compiler_sha, root, index, rule, encode):
    name, expr, samples = rule
    cases = [(name, s[:-1], s[-1]) for s in samples]
    constant = samples[0][-1]
    require(len(cases) == 4 and any(s[-1] != constant for s in samples[1:]), name)
    env = dict(os.environ, BAIFAI_COMPILER=str(guest))

    def run(*args):
        args = [*args, "--full", "--json"]
        start = time.perf_counter_ns()
        proc = subprocess.run([cli, *args], cwd=root, env=env, text=True, capture_output=True, timeout=TIMEOUT)
        elapsed = time.perf_counter_ns() - start
        reply = json.loads(proc.stdout)
        require(proc.returncode == (0 if args[0] == "inspect" or reply["success"] else 1), (name, args, proc))
        return reply, elapsed, "baifai " + " ".join(map(str, args)), proc.stdout + proc.stderr

    def build(src, base):
        (root / "request.bfc").write_text(src)
        reply = run("self-build", "request.bfc", base.name, "--compiler", guest, "--cross-check")[0]
        require(reply["success"] and reply["cross_checked"] and reply["sha256"] == digest(base), reply)

    original = source(name, expr, samples[0])
    base = root / "base.bf"
    build(original, base)
    approved = digest(base)
    decls = run("inspect", base.name)[0]["declarations"]
    first = next(f for f in decls if f["bind"] == name)["body"]["b"][0]
    requests = edits(name, first, constant)
    patch = root / "edit.json"
    policy = None
    versions = set()
    for step, kind in enumerate(VERSIONS + CONTROLS):
        external = kind == "substituted_base"
        src = original if kind == "initial" else ""
        supplied = base
        if external:
            src = source(name, expr, samples[0], substituted=True)
            supplied = root / "replacement.bf"
            build(src, supplied)
        tx = json.dumps({"operations": requests[kind]}, separators=(",", ":"))
        patch.write_text(tx)
        base_sha, patch_sha = digest(supplied), digest(patch)
        if kind in VERSIONS or kind == "wrong_branch":
            # Replay even refused versions in a separate, explicitly non-strict artifact.
            raw = root / "candidate.bf"
            candidate = run("patch", supplied.name, patch.name, raw.name)[0]
            require(candidate["success"] and candidate["program_id"] not in versions, (name, kind, candidate))
            versions.add(candidate["program_id"])
        if kind in VERSIONS:
            calls(cli, raw, cases, candidate["program_id"])
            raw_evidence = dict(sha256=digest(raw), program_id=candidate["program_id"], cases=len(cases))
        else:
            raw_evidence = None

        # Never bootstrap trust from a substituted input or from a refused output.
        pin = ("--require-policy", policy) if policy else ("--require-base", approved)
        pair = {}
        next_base = None
        out = root / "result.bf"
        order = ARMS if (index + step) % 2 == 0 else ARMS[::-1]
        for arm in order:
            out.unlink(missing_ok=True)
            flags = (*pin, "--edit-entry", name) if arm == "pinned" else ()
            reply, ns, command, response = run("commit", supplied.name, patch.name, out.name,
                                               "--require-proven", "--run-affected", *flags)
            require(base_sha == digest(supplied) and patch_sha == digest(patch), "changed request")
            counts = {k: len(encode(v)) for k, v in dict(source=src, patch=tx, command=command,
                                                        response=response).items()}
            rec = dict(task=name, kind=kind, arm=arm, first=arm == order[0],
                       base_sha256=base_sha, patch_sha256=patch_sha,
                       pin=list(pin) if flags else None, accepted=reply["success"],
                       latency_ns=ns, visible_tokens=counts, diagnostics=reply["diagnostics"],
                       shared_raw_vm=raw_evidence, artifact_oracle_ok=None)
            pair[arm] = rec
            if reply["success"]:
                scope = reply["proof_scope"]
                require(scope["base_sha256"] == base_sha and scope["artifact_sha256"] == digest(out)
                        and scope["compiler_sha256"] == compiler_sha
                        and scope["vm_refinement"] == scope["native_refinement"] == "unproven"
                        and scope["protected_aliases"] == [name] and scope["gate"] == "require_proven"
                        and reply["verification"]
                        and all(v["certificate"]["status"] == "proven" for v in reply["verification"])
                        and all(t["status"] == "passed" for t in reply["tests"]), (name, kind, reply))
                if flags:
                    require(scope["pin"] == ("policy" if policy else "base")
                            and scope["edit_entry"] == name and (not policy or scope["policy_sha256"] == policy)
                            and {t["name"] for t in reply["tests"]} == {"sample"}, (name, kind, reply))
                if kind in VERSIONS:
                    require(candidate["program_id"] == reply["program_id"], (name, kind, reply))
                    if flags:
                        next_base = out.read_bytes()
                # An accepted substitute always returns the public answer, even on a
                # different expected result. Check that behavior on the actual output.
                observed = [(n, a, constant) for n, a, _ in cases] if external else cases
                calls(cli, out, observed, reply["program_id"])
                rec.update(artifact_oracle_ok=observed == cases, scope=scope, program_id=reply["program_id"],
                           tests=len(reply["tests"]), certificates=[v["certificate"] for v in reply["verification"]])
            else:
                require(not out.exists() and "proof_scope" not in reply, (name, kind, reply))
                rec["refusal"] = reply["diagnostics"][0]["code"]
                if kind == "wrong_branch":
                    error = reply["diagnostics"][0]
                    details = error["details"]
                    require(error["code"] == "E_COUNTEREXAMPLE" and error["alias"] == name
                            and error["coord"]["region"] == "post" and "overruled_proof" not in details
                            and details["underlying_code"] == "E_POSTCONDITION"
                            and details["counterexample"] == error["witness"]["entry_args"], error)
                    calls(cli, raw, [(name, details["counterexample"], "E_POSTCONDITION")],
                          candidate["program_id"])
                    rec["refutation_replay"] = dict(sha256=digest(raw), program_id=candidate["program_id"])
            yield rec

        plain, pinned = pair["plain"], pair["pinned"]
        if kind in VERSIONS:
            require(all(r["accepted"] or r["refusal"] == "E_UNPROVEN" for r in pair.values()), pair)
            if pinned["accepted"]:
                if plain["accepted"]:
                    require(plain["scope"]["artifact_sha256"] == pinned["scope"]["artifact_sha256"], pair)
                policy = pinned["scope"]["policy_sha256"]
                base.write_bytes(next_base)
        elif kind == "wrong_branch":
            require(all("refutation_replay" in r for r in pair.values()), pair)
        elif kind == "erased_test":
            require(pinned.get("refusal") == "E_CHANGED_TESTS"
                    and (plain["accepted"] or plain["refusal"] == "E_UNPROVEN"), pair)
        else:
            require(pinned.get("refusal") == ("E_POLICY_MISMATCH" if policy else "E_BASE_MISMATCH")
                    and plain["artifact_oracle_ok"] is False, pair)


def summarize(rows):
    latencies = [r["latency_ns"] for r in rows]
    return dict(attempts=len(rows), accepted=sum(r["accepted"] for r in rows),
                refused=Counter(r["refusal"] for r in rows if not r["accepted"]),
                accepted_oracle_mismatches=sum(r["artifact_oracle_ok"] is False for r in rows),
                visible_tokens=sum(sum(r["visible_tokens"].values()) for r in rows),
                median_commit_ns=statistics.median(latencies), total_commit_ns=sum(latencies))


def main(cli, guest):
    encode = tokenizer()
    require(digest(RULES) == FROZEN, "trial fixture changed")
    rules = [json.loads(line) for line in RULES.read_text().splitlines()]
    require(len(rules) == len({r[0] for r in rules}) == len({r[1] for r in rules}) == 40, "task count")
    hashes = digest(cli), digest(guest)
    rows = []
    for index, rule in enumerate(rules):
        with tempfile.TemporaryDirectory() as tmp:
            rows.extend(exercise(cli, guest, hashes[1], Path(tmp), index, rule, encode))
    require(hashes == (digest(cli), digest(guest)) and digest(RULES) == FROZEN, "inputs changed")
    by_arm = {}
    for arm in ARMS:
        trials = [r for r in rows if r["arm"] == arm and r["kind"] in VERSIONS]
        solved = Counter(r["task"] for r in trials if r["accepted"] and r["artifact_oracle_ok"])
        controls = {k: summarize([r for r in rows if r["arm"] == arm and r["kind"] == k]) for k in CONTROLS}
        by_arm[arm] = dict(valid=summarize(trials), tasks_all_four=sum(n == 4 for n in solved.values()),
                           controls=controls)
    plain, pinned = [{(r["task"], r["kind"]) for r in rows
                      if r["arm"] == arm and r["kind"] in VERSIONS and r["accepted"]} for arm in ARMS]
    require(len(rows) == len(rules) * len(ARMS) * (len(VERSIONS) + len(CONTROLS)), "missing attempts")
    raw_cases = sum(r["shared_raw_vm"]["cases"] for r in rows if r["first"] and r["shared_raw_vm"])
    summary = dict(pilot="scripted_local_v1", tasks=len(rules), raw_vm_cases=raw_cases, retries=0,
                   refutations_replayed=sum("refutation_replay" in r for r in rows),
                   lost=len(plain - pinned), gained=len(pinned - plain),
                   independent_tasks=False, independent_oracles=False, provider_tokens=None, price=None,
                   isolates_pin_effect=False, model=None,
                   vm_refinement="unproven", native_refinement="unproven",
                   cli_sha256=hashes[0], compiler_sha256=hashes[1], fixture_sha256=FROZEN,
                   harness_sha256=digest(Path(__file__)), arms=by_arm)
    report = ROOT / "target/guarantee-trial.json"
    report.write_text(json.dumps(dict(summary=summary, attempts=rows,
        method=dict(versions=VERSIONS, timeout_seconds_per_command=TIMEOUT,
                    budget="one commit per arm and request, no retries, alternating order",
                    caveat="pinned uses strict total tactics and all tests, plain uses default tactics and affected tests",
                    base="both arms start each request from last pinned output or original approved bytes",
                    latency="commit subprocess only, including failures",
                    tokens="o200k_base sum over source when introduced, transaction, commit command and response",
                    oracle="four literal cases per version, first also embedded in guest test")),
        sort_keys=True, indent=2) + "\n")
    print(json.dumps(dict(summary, report=str(report), report_sha256=digest(report)), sort_keys=True))
    require(not plain - pinned, ("valid requests lost", plain - pinned))
    for arm, accepted in zip(ARMS, (plain, pinned)):
        unresolved = PLAIN_OPEN if arm == "plain" else set()
        baseline = {(name, kind) for name, _, _ in rules if name not in unresolved for kind in VERSIONS}
        require(not baseline - accepted, (arm, "valid branch proofs lost", baseline - accepted))


if __name__ == "__main__":
    main(*(Path(p).resolve() for p in sys.argv[1:]))
