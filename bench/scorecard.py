"""Comparable costs shared by the build log and the reviewed website."""
import hashlib
import json
from pathlib import Path
import subprocess

# Changes to sources under test are expected. Changes to the measurements,
# frozen answers or oracles invalidate comparisons of the affected workloads.
WORKLOADS = {
    "first": ("bench/first.json", "bench/first.py"),
    "os": ("bench/os/signature-results.json", "bench/os/oracle.py", "bench/os/followup.py",
           "bench/os/replay.py", "bench/os/astra/short.bfc", "bench/os/sol/short.bfc"),
    "dictionary": ("bench/os/astra/answer.bfc", "bench/os/sol/answer.bfc",
                   "bench/os/astra/short.bfc", "bench/os/sol/short.bfc", "bench/os/oracle.py"),
    "editing": ("bench/pilot.py", "bench/prompts.json", "bench/edits.json",
                "bench/answers/baifai.bfc", "bench/answers/no-guide.txt"),
    "proof": ("bench/verified/messages.json", "bench/verified/replay.py",
              "bench/verified/selectors_ir.py"),
}
# A smaller instruction set is not necessarily better. Report its size separately.
COSTS = {
    "compiler_bytes": ("Compiler bytecode", "bytes", None),
    "discovery": ("Compact index", "tokens", None),
    "manifest": ("Full language schema", "tokens", None),
    "guide": ("First-task guide", "tokens", None),
    "first_cost": ("Cost per first verified program", "tokens", "first"),
    "os": ("Mean cost per OS submission", "tokens", "os"),
    "shared": ("Two answers with one shared dictionary", "tokens", "dictionary"),
    "standalone": ("Two answers with separate dictionaries", "tokens", "dictionary"),
    "os_steps": ("Two OS test suites", "VM steps", "os"),
    "os_bytes": ("Two OS test binaries", "bytes", "os"),
    "edit": ("Build and edit with brief guide", "tokens", "editing"),
    "repair_edit": ("Build, repair and edit without initial guide", "tokens", "editing"),
    "proof_cost": ("Shared Lean pilot per verified task", "tokens", "proof"),
}


def controls(read, cold, trials):
    values = {key: [read(p) for p in paths] for key, paths in WORKLOADS.items()}
    values["first"].extend(read(name) for name in sorted(trials))
    values["first"].append(sorted((row["id"], row["success"]) for row in cold["runs"]))
    return {key: hashlib.sha256(json.dumps(inputs).encode()).hexdigest()
            for key, inputs in values.items()}


def reviewed(data, read):
    trials = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", data["revision"], "bench/first/"],
        cwd=Path(__file__).resolve().parents[1], text=True).splitlines()
    trials = [p for p in trials if p.endswith(".json")]
    values = dict(data["metrics"], first_cost=data["cold"]["tokens_per_success"],
                  shared=data["dictionary"]["shared"], standalone=data["dictionary"]["standalone"])
    return dict(revision=data["revision"], metrics=values, controls=controls(read, data["cold"], trials),
                tokenizer=data["tokenizer"], tokenizer_version=data["tokenizer_version"],
                meter=data["meter"], successes=data["cold"]["successes"])


def compare(old, new):
    rows = {}
    for key, (_, unit, workload) in COSTS.items():
        if key not in new["metrics"]:
            continue
        current = new["metrics"][key]
        prior = old["metrics"].get(key)
        matched = prior is not None and current is not None
        if workload:
            matched &= bool(old["controls"].get(workload)) and (
                old["controls"].get(workload) == new["controls"].get(workload))
        if unit == "tokens":
            matched &= all(old[k] == new[k] for k in ("meter", "tokenizer", "tokenizer_version"))
        if workload == "first":
            matched &= old["successes"] == new["successes"]
        delta = current - prior if matched else None
        verdict = ("unpaired" if delta is None else "improved" if delta < 0 else
                   "regressed" if delta > 0 else "unchanged")
        rows[key] = dict(previous=prior if matched else None, current=current, unit=unit,
                         delta=delta, status=verdict)
    return rows
