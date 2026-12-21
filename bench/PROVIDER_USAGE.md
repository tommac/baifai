# Reconciling provider usage

Use this offline importer for a study with actual per-request counts. It joins
three private JSON arrays to a [frozen benchmark plan](README.md#run-a-paired-comparison).
It runs the existing `evolve compare` scorer, including its complete matrix,
population pin, budget and unsuccessful-attempt checks. It makes no network
requests and grants no voting authority.

Keep the captured calls, export and grading records outside Git. Use a private
directory and retain the source files for audit. Do not include API credentials,
authorization headers or unrelated requests. The plan, arm names, tasks and model
revision appear in the report and must be safe to disclose.

```sh
python3 -B bench/provider_usage.py "$private/plan.json" "$private/calls.json" \
  "$private/export.json" "$private/grades.json" --results "$private/redacted.json"
```

The optional `--results` path must be new. It receives the redacted rows used
by the scorer. The report goes to stdout. Use `--population PATH` for a pinned
population and `--baifai PATH` for a different trusted scorer binary.

## Private inputs

Set the plan meter to `provider_usage`. Freeze its exact bytes and controls
before running any trials. Record one model revision per study. The fragments
below illustrate a single **synthetic** request, with `PLAN_HASH` standing for
the SHA-256 of the exact file bytes. A real comparison requires all planned
arms, tasks and seeds.

### Calls

Append one object per request in issue order, including retries, failed builds,
tool continuations and delegated calls. Store the response object with its
original usage. Both OpenAI Responses and Chat Completions usage formats are
supported. Carry the request ID separately from the response ID. If the SDK
preserves `_request_id`, the importer also checks that value.

```json
[{"plan_sha256":"PLAN_HASH","arm":"A","task":"build","seed":3,
  "phase":"generation","guide_tokens":3,"request_id":"req-synthetic",
  "response":{"id":"resp-synthetic","model":"synthetic-fixture",
    "usage":{"input_tokens":28,"output_tokens":12,"total_tokens":40,
      "input_tokens_details":{"cached_tokens":5},
      "output_tokens_details":{"reasoning_tokens":4}}}}]
```

Use `learning`, `generation`, `repair` or `modification` for the phase. A guide
embedded in a prompt may be attributed to learning using `guide_tokens`, which
is already included in the input. Missing per-request usage leaves the study
incomplete, including for an interrupted request. Never guess zero.

### Independent usage export

Use an independently obtained, study-scoped request log normalized to the
following fields. Preserve exact request IDs and model revision. A daily bill
or an aggregate token total cannot supply this reconciliation. Do not generate
the export by copying the calls file.

```json
[{"request_id":"req-synthetic","model":"synthetic-fixture",
  "input_tokens":28,"output_tokens":12,"total_tokens":40,
  "cached_input_tokens":5,"reasoning_tokens":4,"phase":"generation"}]
```

Input and output counts are required and inclusive. Optional totals, breakdowns
and phases are checked when supplied. A missing breakdown stays unknown if
neither side records it. Duplicate, missing and extra requests fail the join.

### Grader records

Save one independent grader result per trial with the complete ordered request
list and the evaluator's evidence. Retain the failure log or timeout evidence on
unsolved trials. A repair belongs to the same trial as the failed request.

```json
[{"plan_sha256":"PLAN_HASH","arm":"A","task":"build","seed":3,
  "request_ids":["req-synthetic"],"outcome":"failed",
  "evidence":{"synthetic_oracle":"case 10 failed"}}]
```

Allowed outcomes are `passed`, `failed`, `timeout` and `budget_exhausted`.
All requests count toward the trial cost. The numerator includes tokens spent
on unsuccessful trials. The denominator counts only in-budget successes.

## Audit boundary

Each trial's evidence hash covers its full captured requests and matched export
rows in request order, plus the private grade. The scorer receives the hash,
trial identifiers, usage and outcome. It never receives request IDs, responses
or grader logs. Reconciliation checks agreement among supplied files. It cannot
authenticate their provenance, detect requests absent from every source, or
establish that an evaluator graded honestly. The report retains
`usage_authenticated: false`.

Run `python3 -B bench/test_provider_usage.py -v` after building the scorer.
All tests use synthetic records. They establish no real model cost.
