"""Replay reviewed fixtures after a successful two-generation BAIFAI rebuild."""
import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import first
from scorecard import COSTS, compare, controls, reviewed

ROOT = first.ROOT
OUT = ROOT / "target/bench"
HISTORY = OUT / "builds"
sys.path.insert(0, str(ROOT / "bench/os"))
import replay as os_trial
sys.path.insert(0, str(ROOT / "evolution"))
from metrics import measure_core, read_os
import without_rust

PURE = not without_rust.RUST.exists()
if PURE:
    without_rust.replace((first, os_trial))


def load(path):
    return json.loads(path.read_bytes())


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL).decode()


def release():
    reports = ROOT / "evolution/reports"
    path = max(reports.glob("*.json"), key=lambda p: p.stem, default=None)
    if not path:
        return None
    data = load(path)
    try:
        def read(name):
            return git("show", data["revision"] + ":" + name)
        card = reviewed(data, read)
        answers = json.loads(read("bench/pilot-results.json"))["answers"]
        proof = json.loads(read("bench/verified/results.json"))
        card["metrics"].update(edit=answers["baifai-brief"]["o200k_base"]["retained_total"],
                               repair_edit=answers["baifai-none"]["o200k_base"]["retained_total"],
                               proof_cost=proof["scores"]["o200k_base"]["baifai"]["tokens_per_success"])
        return card
    except (FileNotFoundError, subprocess.CalledProcessError):
        # A source archive or shallow checkout may not contain the release.
        return None


def guest_workload():
    """Run the same reviewed short answers even on a minimal bootstrap host."""
    steps = size = 0
    for name in ("astra", "sol"):
        source = (os_trial.HERE / name / "short.bfc").read_text().removesuffix("\n")
        with tempfile.TemporaryDirectory(dir=OUT) as folder:
            work = Path(folder)
            row = os_trial.evaluate(work, "baifai", source, check_only=True)
            if row["outcome"] != "passed":
                raise ValueError(f"OS replay failed for {name}: {row}")
            steps += sum(t["steps"] for t in load(work / "stdout")["tests"])
            size += (work / "output.bf").stat().st_size
    return dict(os_steps=steps, os_bytes=size, compiler_bytes=first.GUEST.stat().st_size)


def encodings_ready(fetch):
    if importlib.util.find_spec("tiktoken") is None:
        return False
    import tiktoken
    if tiktoken.__version__ != "0.12.0":
        return False
    cache = Path(os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(ROOT / "target/tokenizer-cache")))
    # Same pins as the frozen OS harness. Never download during an ordinary build.
    for name, digest in {
        "o200k_base": "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d",
        "cl100k_base": "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7",
    }.items():
        if fetch:
            tiktoken.get_encoding(name)
        url = f"https://openaipublic.blob.core.windows.net/encodings/{name}.tiktoken"
        path = cache / hashlib.sha1(url.encode()).hexdigest()
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            return False
    return True


def has_lean():
    if not shutil.which("lean") or not shutil.which("elan"):
        return False
    result = subprocess.run(["elan", "toolchain", "list"], capture_output=True, text=True)
    return result.returncode == 0 and "leanprover/lean4:v4.37.1" in result.stdout.split()


def measure(report, log, goals):
    def run(script, *args):
        print("Replaying", script, *args, flush=True)
        print(script, *args, file=log, flush=True)
        command = ["bench/without_rust.py", script] if PURE and script.startswith("bench/") else [script]
        subprocess.run([sys.executable, "-B", *command, *args], cwd=ROOT,
                       check=True, stdout=log, stderr=subprocess.STDOUT)
        report["passed"].append(script)

    metrics = report["metrics"]
    metrics.update(guest_workload())
    report["passed"].append("guest OS")
    native = all(shutil.which(tool) for tool in ("cc", "go", "rustc"))
    lean = has_lean()
    pinned = report["guest_sha256"] == load(os_trial.HERE / "results.json")["compiler_sha256"]
    scored = goals & {"bench-all", "bench", "verified-bench", "os-bench", "targets"}
    tokens = (bool(scored) or not goals) and encodings_ready(bool(scored))
    if tokens:
        report["tokenizer_version"] = "0.12.0"
    elif goals and not scored:
        report["skipped"].append("token scores (check-only run)")
    else:
        report["skipped"].append("token scores (install bench/requirements.txt and run make bench-all)")
    if not native:
        report["skipped"].append("five-language pilots (need cc, go and rustc)")
    if not lean:
        report["skipped"].append("proof pilot (need elan and Lean 4.37.1)")
    if not pinned:
        report["skipped"].append("historical signature pairing (different compiler)")
    flags = [] if tokens else ["--check-only"]
    if native:
        run("bench/pilot.py", *flags)
        run("bench/os/replay.py", *flags)
        if tokens:
            pilot = load(OUT / "pilot.json")
            answers = pilot["answers"]
            metrics.update(edit=answers["baifai-brief"]["o200k_base"]["retained_total"],
                           repair_edit=answers["baifai-none"]["o200k_base"]["retained_total"])
            report["initial_failures"] = [k for k, v in answers.items() if not v["passed"]]
    if lean:
        run("bench/verified/replay.py", *flags)
        if tokens:
            proof = load(OUT / "verified/shared.json")
            report["proof_attempts"] = proof["proof_attempts"]
            metrics["proof_cost"] = proof["scores"]["o200k_base"]["baifai"]["tokens_per_success"]
    run("bench/os/packed.py", *flags)
    if pinned:
        if tokens:
            run("bench/os/shorten.py")
        run("bench/os/followup.py", *flags)
        if tokens:
            totals = read_os(load(OUT / "os/signature-trial/results.json"))
            metrics["os"] = sum(totals.values()) / len(totals)
            if native and (ROOT / "evolution/review_signatures.py").is_file():
                run("evolution/review_signatures.py")
    if tokens:
        core, cold = measure_core()
        metrics.update(core, first_cost=cold["tokens_per_success"])
        report.update(cold=cold, successes=cold["successes"])
        report["passed"].append("first program and schema")
        run("evolution/test_forms.py")
        costs = load(OUT / "forms.json")["followup"]
        metrics.update(shared=costs["shared"], standalone=costs["standalone"])
    if ((scored and not tokens) or ("bench-all" in goals and report["skipped"])
            or (not lean and goals & {"bench", "bench-check", "verified-bench", "verified-bench-check"})
            or (not native and goals & {"bench", "bench-check", "os-bench", "os-bench-check"})
            or (not pinned and goals & {"os-bench", "os-bench-check"})):
        raise ValueError("incomplete required replay: " + ", ".join(report["skipped"]))


def save(path, data):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.write("\n")
    Path(f.name).replace(path)


def summarize(report, baseline, label):
    rows = compare(baseline, report)
    print(f'\nAgainst {label} {baseline["revision"][:10]}')
    for key, row in rows.items():
        value, delta = row["current"], row["delta"]
        if delta is None:
            change = "no matching baseline"
        else:
            change = f'{row["status"]} ({delta:+,})' if delta else "unchanged"
        print(f"  {COSTS[key][0]}: {value} {row['unit']} — {change}")
    return dict(revision=baseline["revision"], run=baseline.get("run"), changes=rows)


def markdown(report):
    title = report["revision"][:10] + (" with local edits" if report["dirty"] else "")
    lines = [f'## BAIFAI benchmarks · {title} · {report["status"]}', "",
             "Saved submissions only. Counts include visible retries and exclude provider overhead.",
             "", "| Measure | Current | Change from previous run | Change from reviewed build |",
             "|---|---:|---:|---:|"]
    comparisons = report["comparisons"]
    for key, (name, unit, _) in COSTS.items():
        if key not in report["metrics"]:
            continue
        value = report["metrics"][key]
        cells = [name, f"{value:,} {unit}" if value is not None else "Unavailable"]
        for label in ("previous", "reviewed"):
            row = comparisons.get(label, {}).get("changes", {}).get(key)
            if not row or row["delta"] is None:
                cells.append("No match")
            elif row["delta"] == 0:
                cells.append("Unchanged")
            else:
                cells.append(f'{row["delta"]:+,} ({row["status"]})')
        lines.append("| " + " | ".join(cells) + " |")
    lines.append("")
    for label, baseline in comparisons.items():
        ref = baseline["run"] or baseline["revision"][:10]
        lines.append(f'- {label.title()} baseline `{ref}`')
    for reason in report["skipped"]:
        lines.append(f"- Skipped {reason}")
    return "\n".join(lines) + "\n"


def main(goals):
    HISTORY.mkdir(exist_ok=True, parents=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    folder = HISTORY / stamp
    folder.mkdir()
    try:
        revision = git("rev-parse", "HEAD").strip()
        dirty = bool(git("status", "--porcelain"))
    except (FileNotFoundError, subprocess.CalledProcessError):
        revision, dirty = "unknown", None
    digest = hashlib.sha256(first.GUEST.read_bytes()).hexdigest()
    report = dict(run=stamp, revision=revision, dirty=dirty, guest_sha256=digest, status="failed",
                  tokenizer="o200k_base", tokenizer_version=None, meter="visible_text",
                  provider_tokens=None, new_model_turns=0, passed=[], skipped=[], metrics={},
                  successes=None, comparisons={})
    latest = HISTORY / "latest.json"
    complete = HISTORY / "latest-complete.json"
    try:
        with (folder / "replay.log").open("x") as log:
            measure(report, log, goals)
        if hashlib.sha256(first.GUEST.read_bytes()).hexdigest() != digest:
            raise ValueError("guest changed during replay")
        report["controls"] = controls(lambda p: (ROOT / p).read_text(), report.get("cold", {"runs": []}),
                                      [str(p.relative_to(ROOT)) for p in (ROOT / "bench/first").glob("*.json")])
        prior = complete if complete.exists() and not report["skipped"] else latest
        previous = load(prior) if prior.exists() else None
        for label, base in (("previous", previous), ("reviewed", release())):
            if base:
                report["comparisons"][label] = summarize(report, base, label)
        if not report["comparisons"]:
            print("First baseline", report["metrics"])
        report["status"] = "partial" if report["skipped"] else "passed"
    except Exception as exc:
        report["error"] = str(exc)
        print("Replay log:", folder / "replay.log", file=sys.stderr)
        raise
    finally:
        save(folder / "report.json", report)
        print(f'Benchmarks {report["status"]}: {folder.relative_to(ROOT)}/report.json')
        for reason in report["skipped"]:
            print("  Skipped", reason)
    summary = markdown(report)
    (folder / "summary.md").write_text(summary)
    (HISTORY / "latest.md").write_text(summary)
    save(latest, report)
    if not report["skipped"]:
        save(complete, report)


if __name__ == "__main__":
    main(set(sys.argv[1:]))
