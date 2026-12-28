"""Recompute visible costs and enforce release budgets on guest-built programs."""
import hashlib
import json
import os
from pathlib import Path
import re
from statistics import mean
import subprocess
import sys

from check_build import CLI, GUEST, ROOT, require

sys.path.insert(0, str(ROOT / "bench"))
import first
import without_rust

without_rust.replace((first,))  # the recorded script names the former Rust command

HERE = ROOT / "evolution"
LIMITS = json.loads((HERE / "targets.json").read_text())
OUTPUT = ROOT / "target/baifai/metrics.json"
TOKENIZER = "o200k_base"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def budget(metrics):
    # The full reference and old pilots are comparators. Only measured release
    # properties and regressions on the identical frozen workload can block.
    for name in ("manifest", "onboarding", "compiler_bytes"):
        key = {"manifest": "discovery", "onboarding": "guide"}.get(name, name)
        require(0 < metrics[key] < LIMITS[name], f"{key} exceeds budget")
    require(0 < metrics["instructions"] <= LIMITS["instructions"],
            "core growth needs measured benefit and a reviewed budget revision")
    met = {key: metrics[key] < cap if key != "instructions" else metrics[key] <= cap
           for key, cap in LIMITS.items()}
    return dict(met, discovery=metrics["discovery"] < LIMITS["manifest"],
                guide=metrics["guide"] < LIMITS["onboarding"])


def read_os(checks):
    baseline = json.loads((ROOT / "bench/os/signature-results.json").read_text())
    require(checks["controls_sha256"] == baseline["controls_sha256"]
            and checks["models"].keys() == baseline["models"].keys()
            and len(checks["models"]) >= 2, "OS benchmark cohort or controls changed")
    totals = {}
    for name, row in checks["models"].items():
        ref = baseline["models"][name]
        require(row["outcome"] == "passed" and len(row["primitives"]) == 6
                and all(row["primitives"].values())
                and all(row[k] == ref[k] for k in ("prompt_sha256", "answer_sha256", "repairs",
                                                   TOKENIZER, "cl100k_base")),
                f"unmatched OS replay for {name}")
        totals[name] = row[TOKENIZER]["visible_total"]
    return totals


def measure_core():
    import tiktoken
    require(tiktoken.__version__ == "0.12.0", "install bench/requirements.txt")
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(ROOT / "target/tokenizer-cache"))
    tokenizer = tiktoken.get_encoding(TOKENIZER)
    count = lambda text: len(tokenizer.encode_ordinary(text))

    def schema(*args):
        return subprocess.check_output([CLI, "schema", *args], text=True).rstrip("\n")

    full, index, guide = schema(), schema("--compact"), schema("--guide", "first")
    require(json.loads(full) == json.loads((ROOT / "docs/language.json").read_text()), "stale manifest")
    require(guide == first.PLAN["guide"], "freeze a new first trial before changing the guide")
    require(index + "\n" == (ROOT / "docs/discovery.json").read_text(), "discovery index drift")
    descriptor = json.loads(index)
    ops = json.loads(full)["opcodes"]
    compiler_doc = json.loads((ROOT / "compiler/compiler.bf2.json").read_text())
    op_decl = next(d for d in compiler_doc["declarations"] if d.get("bind") == "wire.opcode_table")
    actual = [ins[2] for blk in op_decl["body"]["b"] for ins in blk.get("i", [])
              if len(ins) >= 3 and ins[1] == "const_str"]
    require(sorted(ops) == sorted(actual) and descriptor["ops"] == ops
            and descriptor["compact"] == json.loads(full)["compact_wire_intrinsics"],
            "opcode or compact vocabulary mismatch")
    cold = first.measure(count)
    baseline = {row["id"] for row in cold["runs"] if row["success"] and len(row["attempts"]) == 1}
    require({"fresh-a", "fresh-b"} <= baseline, "lost a verified first-try program")
    pilot = json.loads((ROOT / "bench/pilot-results.json").read_text())
    brief = json.loads((ROOT / "bench/prompts.json").read_text())["guides"]["baifai-brief"]
    require(count(brief) == pilot["answers"]["baifai-brief"][TOKENIZER]["guide_delta"], "guide drift")
    metrics = dict(manifest=count(full), discovery=count(index), onboarding=count(brief), guide=count(guide),
                   compiler_bytes=GUEST.stat().st_size, instructions=len(ops),
                   first_verified=cold["median"])
    return metrics, cold


def measure():
    import tiktoken
    metrics, cold = measure_core()
    # Recompile both unedited signature submissions, invoke the independent OS
    # oracle and reproduce both tokenizer reports and evolve compare scoring.
    subprocess.run([sys.executable, "-B", "bench/without_rust.py", "bench/os/followup.py"], cwd=ROOT,
                   check=True, stdout=sys.stderr)
    totals = read_os(json.loads((ROOT / "target/bench/os/signature-trial/results.json").read_text()))
    metrics["os"] = mean(totals.values())
    return dict(metrics=metrics, cold=cold, targets=LIMITS, met=budget(metrics), os_totals=totals,
                guest_sha256=sha(GUEST.read_bytes()), tokenizer=TOKENIZER, tokenizer_version=tiktoken.__version__,
                meter="visible_text", provider_tokens=None)


if __name__ == "__main__":
    OUTPUT.unlink(missing_ok=True)
    report = measure()
    OUTPUT.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["metrics"]))
