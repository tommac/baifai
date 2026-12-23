"""Check both replayed arms of the OS study before recording its scope review."""
import json
import subprocess

from check_build import CLI, GUEST, ROOT, env, require
from metrics import HERE, TOKENIZER, read_os, sha

BENCH = ROOT / "bench/os"
OUT = ROOT / "target/bench/os"
PAIRS = OUT / "signature-trial"
STUDY = HERE / "studies/short-signatures.json"


def review():
    # followup.py pairs fresh replays with stored baseline values. Check the
    # independently replayed originals too, excluding machine-dependent timing.
    frozen = json.loads((BENCH / "results.json").read_text())
    original = json.loads((OUT / "results.json").read_text())
    short = read_os(json.loads((PAIRS / "results.json").read_text()))
    # The rewrites are diagnostic evidence only. Never count them as new trials.
    breakdown = json.loads((OUT / "signature-breakdown.json").read_text())
    require(breakdown == json.loads((BENCH / "signature-breakdown.json").read_text())
            and breakdown["models"].keys() == short.keys()
            and breakdown["compiler_sha256"] == original["compiler_sha256"],
            "changed signature breakdown")
    require(original["controls_sha256"] == frozen["controls_sha256"]
            and original["compiler_sha256"] == sha(GUEST.read_bytes())
            and sum(original["cases"].values()) == 896
            and original["models"].keys() == frozen["models"].keys() == short.keys(),
            "baseline controls, guest or roster changed")
    result = json.loads(subprocess.check_output(
        [CLI, "evolve", "assess", STUDY, PAIRS, "--json"], cwd=ROOT, env=env()))
    require(result["models"].keys() == short.keys()
            and result["classification"] == "inconclusive"
            and set(result["missing_requirements"]) == {
                "provider_usage", "held_out_tasks", "multiple_tasks", "multiple_seeds"}
            and result["matrix"]["meter"] == "visible_text"
            and not result["population_written"] and not result["usage_authenticated"],
            "pilot cannot support a scope decision")
    for model, recorded in frozen["models"].items():
        trial = original["models"][model]["baifai"]
        require(trial["outcome"] == "passed" and all(trial["primitives"].values())
                and all(trial[k] == recorded["baifai"][k] for k in (
                    "primitives", "prompt_sha256", "answer_sha256", "repairs", TOKENIZER, "cl100k_base")),
                f"unmatched original for {model}")
        arms = result["models"][model]["arms"]
        require(breakdown["models"][model][TOKENIZER]["observed"]
                == trial[TOKENIZER]["visible_total"] - short[model],
                f"breakdown disagrees with paired costs for {model}")
        for arm, tokens in (("baseline", trial[TOKENIZER]["visible_total"]), ("short", short[model])):
            require(arms[arm]["total_tokens"] == tokens and arms[arm]["passed_without_repair"] == 1,
                    f"review drift for {model}/{arm}")
    return result


if __name__ == "__main__":
    output = PAIRS / "scope.json"
    output.unlink(missing_ok=True)
    report = review()
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(f"Short signatures — {report['classification']} ({output.relative_to(ROOT)})")
