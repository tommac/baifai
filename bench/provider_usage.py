"""Join private provider data locally and send only redacted trials to evolve compare."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import subprocess
import sys

DEFAULT_BINARY = Path(__file__).resolve().parents[1] / "target/release/baifai"
IDENTITY = {"plan_sha256", "arm", "task", "seed"}
PHASES = {"learning", "generation", "repair", "modification"}
COUNTS = {"input_tokens", "output_tokens"}
BREAKDOWN = {"cached_input_tokens", "reasoning_tokens"}


class Invalid(ValueError):
    """Messages in this class must never include private data."""


def require(condition, message):
    if not condition:
        raise Invalid(message)


def fields(row, required, optional=()):
    require(isinstance(row, dict) and required <= row.keys() <= required.union(optional),
            "missing or unexpected record fields")


def unique_keys(items):
    result = {}
    for key, value in items:
        require(key not in result, "duplicate JSON field")
        result[key] = value
    return result


def parse(data):
    return json.loads(data, object_pairs_hook=unique_keys)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def count(value):
    require(type(value) is int and 0 <= value <= 2**32 - 1, "invalid token count")
    return value


def identifier(value):
    require(isinstance(value, str) and value and value == value.strip(), "invalid ID")
    return value


def response_usage(response):
    """Read inclusive usage and optional breakdowns from OpenAI response objects."""
    usage = response["usage"]
    require(isinstance(usage, dict), "missing response usage")
    responses = "input_tokens" in usage or "output_tokens" in usage
    chat = "prompt_tokens" in usage or "completion_tokens" in usage
    require(responses != chat, "unknown or ambiguous usage encoding")
    left, right = ("input", "output") if responses else ("prompt", "completion")
    result = {"input_tokens": count(usage[left + "_tokens"]),
              "output_tokens": count(usage[right + "_tokens"])}
    for side, name, key in ((left, "cached_tokens", "cached_input_tokens"),
                            (right, "reasoning_tokens", "reasoning_tokens")):
        details = usage.get(side + "_tokens_details")
        if details is not None:
            require(isinstance(details, dict), "invalid usage breakdown")
            if details.get(name) is not None:
                result[key] = count(details[name])
    return result


def reconcile_counts(response, exported):
    usage = response_usage(response)
    require(all(count(exported[k]) == usage[k] for k in COUNTS), "token counts disagree")
    total = usage["input_tokens"] + usage["output_tokens"]
    require(total > 0, "missing measured usage")
    for row in (exported, response["usage"]):
        if "total_tokens" in row:
            require(type(row["total_tokens"]) is int and row["total_tokens"] == total,
                    "inclusive total disagrees")
    for name in BREAKDOWN:
        if exported.get(name) is not None:
            actual = count(exported[name])
            require(usage.setdefault(name, actual) == actual, "usage breakdowns disagree")
    require(usage.get("cached_input_tokens", 0) <= usage["input_tokens"]
            and usage.get("reasoning_tokens", 0) <= usage["output_tokens"],
            "usage breakdown exceeds inclusive count")
    return usage


def reconcile(plan_bytes, calls, export, grades):
    plan = parse(plan_bytes)
    require(plan["meter"] == "provider_usage", "requires a provider_usage plan")
    plan_hash = digest(plan_bytes)
    for rows in (calls, export, grades):
        require(isinstance(rows, list) and rows, "expected nonempty record arrays")

    def key(row):
        require(row["plan_sha256"] == plan_hash, "record for a different plan")
        require(type(row["seed"]) is int, "invalid seed")
        return identifier(row["arm"]), identifier(row["task"]), row["seed"]

    by_request = {}
    for row in export:
        fields(row, COUNTS | {"request_id", "model"}, BREAKDOWN | {"total_tokens", "phase"})
        rid = identifier(row["request_id"])
        require(row["model"] == plan["model"], "export model differs from plan")
        require(rid not in by_request, "duplicate export request")
        by_request[rid] = row

    # Keep capture order inside a trial even if the independent export is unordered.
    grouped = defaultdict(list)
    response_ids = set()
    for row in calls:
        fields(row, IDENTITY | {"request_id", "phase", "response"}, {"guide_tokens"})
        rid = identifier(row["request_id"])
        exported = by_request.pop(rid, None)
        require(exported is not None, "duplicate or unexported request")
        if "phase" in exported:
            require(row["phase"] == exported["phase"], "export phase differs from capture")
        response = row["response"]
        if "_request_id" in response:
            require(response["_request_id"] == rid, "SDK request ID differs from capture")
        require(response["model"] == plan["model"], "response model differs from plan")
        if response.get("id") is not None:
            response_id = identifier(response["id"])
            require(response_id not in response_ids, "duplicate response ID")
            response_ids.add(response_id)
        usage = reconcile_counts(response, exported)
        guide = count(row.get("guide_tokens", 0))
        require(guide <= usage["input_tokens"] and row["phase"] in PHASES,
                "invalid guide charge or phase")
        turn = dict(usage, phase=row["phase"], guide_tokens=guide)
        grouped[key(row)].append((row, exported, turn))
    require(not by_request, "unaccounted requests in export")

    results = []
    for grade in grades:
        fields(grade, IDENTITY | {"request_ids", "outcome", "evidence"})
        group = grouped.pop(key(grade), None)
        require(group, "duplicate grade or unmetered trial")
        require(grade["request_ids"] == [call["request_id"] for call, _, _ in group],
                "grade request list does not match capture order")
        require(isinstance(grade["evidence"], dict) and grade["evidence"],
                "missing grader evidence")
        require(grade["outcome"] in ("passed", "failed", "timeout", "budget_exhausted"),
                "invalid grader outcome")
        # Hash the underlying records, including responses and the private oracle
        # log. Never include those records or any request IDs in the scorer input.
        evidence = {"grade": grade, "requests": [[c, e] for c, e, _ in group]}
        results.append({**{k: grade[k] for k in IDENTITY}, "outcome": grade["outcome"],
                        "evidence_sha256": digest(canonical(evidence)),
                        "turns": [turn for _, _, turn in group]})
    require(not grouped, "ungraded requests")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("plan", "calls", "export", "grades"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--baifai", type=Path, default=DEFAULT_BINARY)
    parser.add_argument("--population", type=Path)
    parser.add_argument("--results", type=Path, help="new file for redacted trial rows")
    args = parser.parse_args()
    try:
        plan_bytes = args.plan.read_bytes()
        calls, export, grades = (parse(p.read_bytes()) for p in
                                 (args.calls, args.export, args.grades))
        rows = canonical(reconcile(plan_bytes, calls, export, grades)) + b"\n"
        command = [args.baifai, "evolve", "compare", args.plan, "-", "--json"]
        if args.population:
            command.extend(["--population", args.population])
        run = subprocess.run(command, input=rows, capture_output=True, timeout=90)
        require(run.returncode == 0, "evolve compare rejected the plan or trial matrix")
        report = parse(run.stdout)
        require(report["plan_sha256"] == digest(plan_bytes), "plan changed during scoring")
        report["usage_reconciliation"] = {
            "requests": len(calls), "trials": len(grades),
            "source": "offline_request_join", "provider_authenticated": False,
        }
        if args.results:
            with args.results.open("xb") as output:
                output.write(rows)
        print(canonical(report).decode())
        return 0
    except Invalid as error:
        print(f"reconciliation failed: {error}", file=sys.stderr)
    except (OSError, ValueError, TypeError, KeyError, RecursionError, subprocess.SubprocessError):
        # Provider errors and JSON parse context can contain private identifiers.
        print("unable to read or score records, or create a new results file", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
