"""Replay reviewed, fresh-context first-program attempts with a fixed boundary oracle."""
import hashlib
import itertools
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PLAN = json.loads((HERE / "first.json").read_text())
PROMPT = PLAN["task"] + "\n" + PLAN["guide"]
CLI = next((p for p in (ROOT / "target/cli/baifai",) if p.exists()), ROOT / "target/release/baifai")
GUEST = ROOT / "target/baifai/rebuilt.bf"
VALUES = (-(1 << 63), -(1 << 63)+1, -256, -255, -2, -1, 0, 1, 2, 127, 128,
          254, 255, 256, (1 << 63)-2, (1 << 63)-1)


def grade(source):
    # Only reviewed submissions. The harness owns the test name and expected values.
    if not source.startswith("fn adjust") or "\n" in source.strip() or ";" in source:
        return "shape"
    tests = " ".join(f"(assert (== (@adjust {a} {b}) {max(0, min(255, a+b))}))"
                     for a, b in itertools.product(VALUES, repeat=2))
    with tempfile.TemporaryDirectory() as folder:
        def execute(*cmd):
            p = subprocess.run([CLI, *cmd, "--no-cache", "--json"], cwd=folder,
                               env=dict(os.environ, BAIFAI_COMPILER=str(GUEST)),
                               timeout=60, capture_output=True)
            result = json.loads(p.stdout)
            if p.returncode and not result.get("diagnostics") and not result.get("tests"):
                raise RuntimeError(p.stdout)
            return result
        Path(folder, "a.bfc").write_text(f"!bf2 first\n{source}\ntest oracle:(do {tests})\n")
        build = execute("build-total", "a.bfc", "a.bf")
        if not build.get("total_proven"):
            return build["diagnostics"][0]["code"]
        if (not build["guest"]["cross_checked"] or
                build["guest"]["compiler_sha256"] != hashlib.sha256(GUEST.read_bytes()).hexdigest()):
            raise ValueError("first trial guest mismatch")
        run = execute("run", "a.bf", "--max-steps", "1000000")
        if (run.get("success") and run["program_id"] == build["program_id"]
                and [(t["name"], t["status"]) for t in run["tests"]] == [("oracle", "passed")]):
            return "verified"
        return "oracle"


def trial(row, count, judge=grade):
    if (set(row) != {"id", "fresh_context", "prompt_sha256", "answers"}
            or row["fresh_context"] is not True or not row["id"]
            or row["prompt_sha256"] != hashlib.sha256(PROMPT.encode()).hexdigest()
            or not isinstance(row["answers"], list) or not 1 <= len(row["answers"]) <= PLAN["attempts"]):
        raise ValueError("unmatched trial or protocol")
    history, total, attempts = [PROMPT], 0, []
    for text in row["answers"]:
        if attempts and (attempts[-1]["result"] == "verified" or total >= PLAN["budget"]):
            raise ValueError("attempt after terminal result")
        inp, out = sum(count(t) for t in history), count(text)
        total += inp + out
        result = judge(text) if total <= PLAN["budget"] else "over_budget"
        attempts.append(dict(input=inp, output=out, result=result))
        history.extend([text, PLAN["repair"] + result])
    return dict(id=row["id"], tokens=total, attempts=attempts, success=result == "verified")


def summary(rows):
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("duplicate trial id")
    successes = [r["tokens"] for r in rows if r["success"]]
    cost = sum(r["tokens"] for r in rows)
    return dict(trials=len(rows), successes=len(successes), total_tokens=cost,
                median=median(successes) if successes else None,
                tokens_per_success=cost / len(successes) if successes else None)


def measure(count):
    rows = [trial(json.loads(f.read_text()), count) for f in sorted((HERE / "first").glob("*.json"))]
    return {**summary(rows), "runs": rows, "cases": len(VALUES)**2}


if __name__ == "__main__":
    import tiktoken
    enc = tiktoken.get_encoding(PLAN["meter"])
    print(json.dumps(measure(lambda text: len(enc.encode_ordinary(text))), indent=2))
